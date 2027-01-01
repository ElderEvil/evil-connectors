import re
import ssl
from time import perf_counter

import pymysql
import pymysql.cursors

from app.modules.connectors.adapters.base import AdapterError
from app.modules.connectors.adapters.relationships import relationships
from app.modules.connectors.adapters.server import ServerAdapter
from app.modules.connectors.adapters.sql import first_keyword, insert_sql, json_value
from app.modules.connectors.schemas import ForeignKey, QueryResult, StatementResult


class MySQLAdapter(ServerAdapter):
    schemas_sql = """SELECT schema_name FROM information_schema.schemata
      WHERE schema_name NOT IN ('information_schema','mysql','sys','performance_schema')
      ORDER BY schema_name = database() DESC, schema_name"""
    tables_sql = """SELECT table_name, IF(table_type LIKE '%%VIEW','view','table')
      FROM information_schema.tables WHERE table_schema=%(db)s ORDER BY table_name"""
    columns_sql = """SELECT c.column_name,c.column_type,c.is_nullable='YES',c.column_default,
        k.ordinal_position IS NOT NULL,c.ordinal_position,k.ordinal_position
      FROM information_schema.columns c
      LEFT JOIN information_schema.key_column_usage k
        ON k.table_schema=c.table_schema AND k.table_name=c.table_name
        AND k.column_name=c.column_name AND k.constraint_name='PRIMARY'
      WHERE c.table_schema=%(db)s AND c.table_name=%(tbl)s ORDER BY c.ordinal_position"""

    def run(
        self,
        statement: str,
        limit: int,
        params: dict[str, str | int] | None = None,
        *,
        write: bool = False,
    ) -> StatementResult:
        if not write and re.search(r"/\*M?!|\b(?:OUTFILE|DUMPFILE)\b", statement, re.I):
            raise AdapterError(
                "File output and executable comments are disabled in read-only mode"
            )
        start = perf_counter()
        try:
            with self._connect() as conn:
                cursor = conn.cursor()
                if "mariadb" in conn.get_server_info().lower():
                    cursor.execute("SET SESSION max_statement_time=15")
                else:
                    cursor.execute("SET SESSION max_execution_time=15000")
                if not write:
                    cursor.execute("START TRANSACTION READ ONLY")
                cursor.execute(statement, params or None)
                columns = [field[0] for field in cursor.description or ()]
                raw = cursor.fetchmany(limit + 1) if columns else []
                affected = None if columns else cursor.rowcount
                cursor.close()
                if write:
                    conn.commit()
        except (pymysql.MySQLError, OSError, ValueError) as exc:
            code = (
                exc.args[0]
                if exc.args and isinstance(exc.args[0], int)
                else "connection"
            )
            raise AdapterError(
                f"MySQL protocol error ({code}). Check server settings, permissions and SQL."
            ) from exc
        rows = [[json_value(x) for x in row] for row in raw[:limit]]
        return StatementResult(
            command=first_keyword(statement).upper(),
            affected_rows=affected,
            columns=columns,
            rows=rows,
            row_count=len(rows),
            truncated=len(raw) > limit,
            duration_ms=(perf_counter() - start) * 1000,
        )

    def _connect(self):
        c = self.config
        tls = c.sslmode == "verify-full"
        return pymysql.connect(
            host=c.host or "",
            port=c.port or 3306,
            user=c.username,
            password=c.password or "",
            database=c.database,
            ssl=ssl.create_default_context() if tls else None,
            ssl_disabled=not tls,
            connect_timeout=5,
            read_timeout=15,
            write_timeout=15,
            local_infile=False,
            cursorclass=pymysql.cursors.SSCursor,
        )

    def append_rows(
        self, target: str, data: QueryResult, *, upsert_key: str | None = None
    ) -> None:
        if upsert_key is not None:
            raise AdapterError("This destination does not support targeted upserts")
        with self._connect() as conn:
            conn.cursor().executemany(
                insert_sql(target, data.columns, "%s", mysql=True), data.rows
            )
            conn.commit()

    def foreign_keys(self, schema: str) -> list[ForeignKey]:
        return relationships(
            self.catalog(
                """
        SELECT constraint_name,table_name,column_name,referenced_table_schema,
               referenced_table_name,referenced_column_name
        FROM information_schema.key_column_usage
        WHERE table_schema=%(db)s AND referenced_table_name IS NOT NULL
        ORDER BY table_name,constraint_name,ordinal_position
        """,
                db=schema,
            )
        )
