"""Read-only MongoDB operations on the configured database."""

import json
import math
import re
from collections.abc import Generator
from contextlib import contextmanager
from time import monotonic
from typing import Any, cast

from bson import ObjectId, json_util
from bson.codec_options import CodecOptions, DatetimeConversion
from bson.errors import BSONError
from bson.raw_bson import RawBSONDocument
from evillab_kit import InvalidInput
from pymongo import MongoClient
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app.modules.connectors.adapters.base import AdapterError, ConnectionConfig
from app.modules.connectors.schemas import ConnectionTestResult
from app.modules.documents.schemas import DocumentPage, DocumentPreview, FindDocuments

MAX_COLLECTIONS = 500
MAX_PREVIEW = 64 * 1024


def _scalar(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool)):
        return value
    if isinstance(value, int) and -(2**63) <= value < 2**63:
        return value
    if isinstance(value, float) and math.isfinite(value):
        return value
    if (
        isinstance(value, dict)
        and set(value) == {"$oid"}
        and isinstance(value["$oid"], str)
        and ObjectId.is_valid(value["$oid"])
    ):
        return ObjectId(value["$oid"])
    raise InvalidInput("Use scalar filter values or a valid $oid")


def parse_filter(raw: str) -> dict[str, Any]:
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise InvalidInput("Enter a valid JSON filter") from exc
    if not isinstance(data, dict):
        raise InvalidInput("The filter must be a JSON object")
    result: dict[str, Any] = {}
    for path, condition in data.items():
        if any(
            not part or part.startswith("$") or "\0" in part for part in path.split(".")
        ):
            raise InvalidInput("Use field names or dotted paths in the filter")
        if not isinstance(condition, dict) or "$oid" in condition:
            result[path] = _scalar(condition)
            continue
        if not condition:
            raise InvalidInput("Use a comparison operator or dotted field path")
        comparisons = {}
        for op, value in condition.items():
            if op in {"$eq", "$ne", "$lt", "$lte", "$gt", "$gte"}:
                comparisons[op] = _scalar(value)
            elif op == "$in" and isinstance(value, list) and len(value) <= 100:
                comparisons[op] = [_scalar(item) for item in value]
            elif op == "$exists" and isinstance(value, bool):
                comparisons[op] = value
            else:
                raise InvalidInput(
                    "Unsupported filter. Use comparisons, $in (up to 100 values) or $exists."
                )
        result[path] = comparisons
    return result


def _visible(name: str) -> bool:
    return (
        bool(name)
        and not name.startswith("system.")
        and not re.search(r"[$\x00]", name)
    )


def preview(document: RawBSONDocument) -> DocumentPreview:
    if len(document.raw) > MAX_PREVIEW:
        return DocumentPreview(
            content="Document exceeds the 64 KiB preview limit.", truncated=True
        )
    text = json_util.dumps(document, indent=2, ensure_ascii=False)
    encoded = text.encode()
    return DocumentPreview(
        content=encoded[:MAX_PREVIEW].decode(errors="ignore"),
        truncated=len(encoded) > MAX_PREVIEW,
    )


class MongoAdapter:
    def __init__(self, config: ConnectionConfig):
        self.config = config

    @contextmanager
    def _database(self) -> Generator[Database[dict[str, Any]]]:
        try:
            with MongoClient[dict[str, Any]](
                self.config.endpoint,
                username=self.config.username,
                password=self.config.password,
                serverSelectionTimeoutMS=5000,
                connectTimeoutMS=5000,
                timeoutMS=10000,
                retryReads=False,
            ) as client:
                yield client.get_default_database()
        except (
            PyMongoError,
            BSONError,
            ValueError,
            TypeError,
            OverflowError,
            OSError,
        ) as exc:
            raise AdapterError(
                "MongoDB request failed. Check the URI, credentials, read permissions and filter."
            ) from exc

    def test_connection(self) -> ConnectionTestResult:
        start = monotonic()
        try:
            with self._database() as db:
                with db.list_collections(
                    nameOnly=True, cursor={"batchSize": 1}
                ) as cursor:
                    next(cursor, None)
            return ConnectionTestResult(
                ok=True,
                message="Connected",
                latency_ms=round((monotonic() - start) * 1000, 2),
            )
        except AdapterError as exc:
            return ConnectionTestResult(ok=False, message=str(exc))

    def collections(self) -> list[str]:
        names = []
        with (
            self._database() as db,
            db.list_collections(nameOnly=True, cursor={"batchSize": 100}) as cursor,
        ):
            for item in cursor:
                name = item["name"]
                if _visible(name):
                    names.append(name)
                if len(names) > MAX_COLLECTIONS:
                    raise AdapterError("Browse a database with at most 500 collections")
        return sorted(names)

    def find_documents(self, body: FindDocuments) -> DocumentPage:
        if not _visible(body.collection):
            raise InvalidInput("Choose a non-system collection")
        filters = parse_filter(body.filter_json)
        codec = CodecOptions(
            document_class=RawBSONDocument,
            datetime_conversion=DatetimeConversion.DATETIME_AUTO,
        )
        documents = []
        with self._database() as db:
            collection = db.get_collection(body.collection, codec_options=codec)
            with collection.find(
                filters,
                sort=[("_id", 1)],
                skip=body.offset,
                limit=body.limit + 1,
                max_time_ms=5000,
            ) as cursor:
                for doc in cursor:
                    if len(documents) == body.limit:
                        return DocumentPage(documents=documents, has_more=True)
                    documents.append(preview(cast(RawBSONDocument, doc)))
        return DocumentPage(documents=documents, has_more=False)
