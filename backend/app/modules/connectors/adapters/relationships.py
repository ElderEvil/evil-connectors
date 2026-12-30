"""Group ordered column pairs without merging constraints from different tables."""

from collections.abc import Iterable, Sequence
from typing import Any

from app.modules.connectors.schemas import ForeignKey


def relationships(rows: Iterable[Sequence[Any]]) -> list[ForeignKey]:
    keys: dict[tuple[str, str], ForeignKey] = {}
    for name, table, column, schema, parent, target in rows:
        key = (table, str(name))
        if key not in keys:
            keys[key] = ForeignKey(
                name=str(name),
                table=table,
                columns=[],
                referenced_schema=schema,
                referenced_table=parent,
                referenced_columns=[],
            )
        keys[key].columns.append(column)
        keys[key].referenced_columns.append(target)
    return list(keys.values())
