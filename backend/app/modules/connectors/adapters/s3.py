"""S3-compatible object storage with explicit credentials and path-style requests."""

import time
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from evillab_kit import Conflict, DomainError, NotFound

from app.modules.connectors.adapters.base import AdapterError, ConnectionConfig
from app.modules.connectors.schemas import ConnectionTestResult
from app.modules.storage.schemas import ObjectDetails, ObjectInfo, ObjectPage


@contextmanager
def storage_errors() -> Generator[None]:
    try:
        yield
    except ClientError as exc:
        status = exc.response["ResponseMetadata"]["HTTPStatusCode"]
        if status == 404:
            raise NotFound("Bucket or object not found") from exc
        if status in (409, 412):
            raise Conflict(
                "Object changed or destination already exists. Refresh and try again."
            ) from exc
        raise AdapterError(
            f"Storage rejected the request (HTTP {status}). Check permissions and region."
        ) from exc
    except (BotoCoreError, OSError, ValueError) as exc:
        raise AdapterError(
            "Storage request failed. Check the endpoint and credentials."
        ) from exc


class S3Adapter:
    def __init__(self, config: ConnectionConfig):
        if not config.endpoint or not config.access_key_id or not config.password:
            raise AdapterError("S3 requires an endpoint, access key and secret key")
        with storage_errors():
            self.client = boto3.session.Session().client(
                "s3",
                endpoint_url=config.endpoint,
                region_name=config.region,
                aws_access_key_id=config.access_key_id,
                aws_secret_access_key=config.password,
                config=Config(
                    signature_version="s3v4",
                    s3={"addressing_style": "path"},
                    connect_timeout=5,
                    read_timeout=30,
                    retries={"total_max_attempts": 1},
                ),
            )

    def _call(self, method: str, **kwargs: Any) -> Any:
        with storage_errors():
            return getattr(self.client, method)(**kwargs)

    def test_connection(self) -> ConnectionTestResult:
        start = time.monotonic()
        try:
            self.buckets()
        except DomainError as exc:
            return ConnectionTestResult(ok=False, message=str(exc))
        return ConnectionTestResult(
            ok=True,
            message="Connected to S3 storage",
            latency_ms=(time.monotonic() - start) * 1000,
        )

    def buckets(self) -> list[str]:
        with storage_errors():
            return sorted(
                b["Name"]
                for page in self.client.get_paginator("list_buckets").paginate()
                for b in page.get("Buckets", [])
            )

    def objects(
        self, bucket: str, prefix: str, token: str | None, limit: int
    ) -> ObjectPage:
        args = {"ContinuationToken": token} if token else {}
        result = self._call(
            "list_objects_v2",
            Bucket=bucket,
            Prefix=prefix,
            Delimiter="/",
            MaxKeys=limit,
            **args,
        )
        return ObjectPage(
            folders=[item["Prefix"] for item in result.get("CommonPrefixes", [])],
            objects=[
                ObjectInfo(
                    key=o["Key"],
                    size=o["Size"],
                    modified=o["LastModified"],
                    etag=o["ETag"],
                )
                for o in result.get("Contents", [])
            ],
            next_token=result.get("NextContinuationToken"),
        )

    def details(self, bucket: str, key: str) -> ObjectDetails:
        obj = self._call("head_object", Bucket=bucket, Key=key)
        return ObjectDetails(
            key=key,
            size=obj["ContentLength"],
            modified=obj["LastModified"],
            etag=obj["ETag"],
            content_type=obj.get("ContentType", "application/octet-stream"),
            metadata=obj.get("Metadata", {}),
        )

    def download(self, bucket: str, key: str, etag: str) -> Iterator[bytes]:
        body = self._call("get_object", Bucket=bucket, Key=key, IfMatch=etag)["Body"]

        def stream() -> Iterator[bytes]:
            try:
                with storage_errors():
                    yield from body.iter_chunks(chunk_size=65536)
            finally:
                body.close()

        return stream()

    def upload(self, bucket: str, key: str, data: bytes) -> None:
        self._call("put_object", Bucket=bucket, Key=key, Body=data, IfNoneMatch="*")

    def rename(self, bucket: str, key: str, destination: str, etag: str) -> None:
        self._call(
            "copy_object",
            Bucket=bucket,
            Key=destination,
            CopySource={"Bucket": bucket, "Key": key},
            CopySourceIfMatch=etag,
            IfNoneMatch="*",
        )
        try:
            self.delete(bucket, key, etag)
        except DomainError as exc:
            raise Conflict(
                "Copy succeeded but source deletion was not confirmed. Refresh and check both keys."
            ) from exc

    def delete(self, bucket: str, key: str, etag: str) -> None:
        self._call("delete_object", Bucket=bucket, Key=key, IfMatch=etag)
