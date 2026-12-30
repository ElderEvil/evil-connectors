"""Read a partition snapshot without joining or advancing a consumer group."""

import json
from base64 import b64encode
from collections.abc import Generator
from contextlib import closing, contextmanager
from time import monotonic
from typing import Any
from uuid import UUID, uuid4

from confluent_kafka import (
    Consumer,
    ConsumerGroupTopicPartitions,
    KafkaError,
    KafkaException,
    Message,
    TopicPartition,
)
from confluent_kafka.admin import AdminClient
from evillab_kit import InvalidInput

from app.modules.connectors.adapters.base import AdapterError, ConnectionConfig
from app.modules.connectors.schemas import ConnectionTestResult, QueryResult
from app.modules.events.schemas import (
    Batch,
    Browse,
    Event,
    Follow,
    GroupPartition,
    Lag,
    Messages,
    Partition,
    Topic,
)

TIMEOUT = 5
ERROR = "Kafka request failed. Check advertised brokers, TLS, credentials and read permissions."


@contextmanager
def _request() -> Generator[None]:
    try:
        yield
    except (
        KafkaException,
        TimeoutError,
        ValueError,
        RuntimeError,
        UnicodeError,
    ) as exc:
        raise AdapterError(ERROR) from exc


def _preview(message: Message) -> Event:
    truncated = False

    def text(raw: bytes | None, size: int) -> str | None:
        nonlocal truncated
        if raw is None:
            return None
        truncated |= len(raw) > size
        try:
            return raw[:size].decode()
        except UnicodeDecodeError:
            return "base64:" + b64encode(raw[:size]).decode()

    raw_headers = message.headers() or []
    headers = (
        list(raw_headers.items()) if isinstance(raw_headers, dict) else raw_headers
    )
    _, timestamp = message.timestamp()
    key = text(message.key(), 1024)
    value = text(message.value(), 16384)
    pairs = []
    for name, item in headers[:20]:
        truncated |= len(name) > 128
        pairs.append(
            (name[:128], text(item.encode() if isinstance(item, str) else item, 512))
        )
    return Event(
        offset=str(message.offset()),
        timestamp_ms=timestamp if timestamp >= 0 else None,
        key=key,
        value=value,
        headers=pairs,
        truncated=truncated or len(headers) > 20,
    )


class OffsetExpired(InvalidInput):
    """The saved cursor is outside the retained partition."""


class InvalidRecord(InvalidInput):
    """A complete record cannot be represented in the destination."""


def _records(
    consumer: Consumer, tp: TopicPartition, start: int, high: int, limit: int
) -> Generator[Message]:
    if start == high:
        return
    consumer.assign([TopicPartition(tp.topic, tp.partition, start)])
    deadline = monotonic() + TIMEOUT
    for _ in range(limit):
        remaining = deadline - monotonic()
        if remaining <= 0 or (msg := consumer.poll(remaining)) is None:
            raise AdapterError("Kafka read timed out. Refresh to try again.")
        if error := msg.error():
            if error.code() == KafkaError._PARTITION_EOF:
                return
            raise AdapterError(ERROR)
        offset = msg.offset()
        if offset is None or offset < start:
            raise AdapterError(ERROR)
        if offset >= high:
            return
        yield msg
        if offset + 1 >= high:
            return


def _text(value: bytes | str | None) -> str | None:
    try:
        text = value.decode() if isinstance(value, bytes) else value
    except UnicodeDecodeError as exc:
        raise InvalidRecord(
            "Kafka pipelines require UTF-8 keys, headers and values."
        ) from exc
    if text and "\0" in text:
        raise InvalidRecord("Kafka records cannot contain NUL characters.")
    return text


class KafkaAdapter:
    def __init__(self, config: ConnectionConfig):
        self.options: dict[str, Any] = {
            "bootstrap.servers": config.endpoint,
            "security.protocol": "plaintext" if config.sslmode == "disable" else "ssl",
            "socket.timeout.ms": 5000,
            "socket.connection.setup.timeout.ms": 5000,
            "allow.auto.create.topics": False,
            "log_level": 0,
        }
        if config.username:
            self.options.update(
                {
                    "security.protocol": "sasl_ssl",
                    "sasl.mechanism": config.sslmode,
                    "sasl.username": config.username,
                    "sasl.password": config.password,
                }
            )

    def test_connection(self) -> ConnectionTestResult:
        start = monotonic()
        try:
            self.topics()
        except AdapterError:
            return ConnectionTestResult(ok=False, message=ERROR)
        return ConnectionTestResult(
            ok=True,
            message="Connection successful",
            latency_ms=(monotonic() - start) * 1000,
        )

    def topics(self) -> list[Topic]:
        with _request():
            metadata = AdminClient(self.options).list_topics(timeout=TIMEOUT)
            return [
                Topic(name=name, partitions=sorted(topic.partitions))
                for name, topic in sorted(metadata.topics.items())
                if not name.startswith("__") and not topic.error
            ][:500]

    @contextmanager
    def _partition(
        self, query: Partition
    ) -> Generator[tuple[Consumer, TopicPartition, int, int]]:
        if not any(
            t.name == query.topic and query.partition in t.partitions
            for t in self.topics()
        ):
            raise InvalidInput("Select an available topic and partition")
        tp = TopicPartition(query.topic, query.partition)
        with closing(
            Consumer(
                {
                    **self.options,
                    "group.id": f"preview-{uuid4()}",
                    "enable.auto.commit": False,
                    "enable.auto.offset.store": False,
                    "auto.offset.reset": "error",
                    "enable.partition.eof": True,
                    "queued.max.messages.kbytes": 2048,
                    "fetch.max.bytes": 2097152,
                }
            )
        ) as consumer:
            low, high = consumer.get_watermark_offsets(tp, timeout=TIMEOUT)
            yield consumer, tp, low, high

    def bounds(self, query: Partition) -> tuple[int, int]:
        with _request(), self._partition(query) as (_, _, low, high):
            return low, high

    def messages(self, query: Browse) -> Messages:
        with _request(), self._partition(query) as (consumer, tp, low, high):
            if query.start == "latest":
                start = max(low, high - query.limit)
            elif query.start == "earliest":
                start = low
            else:
                start = int(query.start)
                if not low <= start <= high:
                    raise InvalidInput(f"Offset must be between {low} and {high}")
            result = Messages(earliest=str(low), end=str(high), messages=[])
            result.messages = [
                _preview(msg)
                for msg in _records(consumer, tp, start, high, query.limit)
            ]
            if len(result.messages) == query.limit:
                following = int(result.messages[-1].offset) + 1
                if following < high:
                    result.next_offset = str(following)
            return result

    def read_batch(
        self, source: UUID, query: Partition, start: str, limit: int
    ) -> tuple[QueryResult, str]:
        """Read original records, never the truncated browser previews."""
        result = QueryResult(
            columns=[
                "event_id",
                "topic",
                "partition_id",
                "message_offset",
                "timestamp_ms",
                "message_key",
                "headers",
                "payload",
            ],
            rows=[],
            row_count=0,
            duration_ms=0,
        )
        with _request(), self._partition(query) as (consumer, tp, low, high):
            cursor = (
                low
                if start == "earliest"
                else high
                if start == "latest"
                else int(start)
            )
            if not low <= cursor <= high:
                raise OffsetExpired(
                    "Saved offset is outside the retained partition. Review the source before resetting."
                )
            size = 0
            for msg in _records(consumer, tp, cursor, high, limit):
                offset = msg.offset()
                if offset is None:
                    raise AdapterError(ERROR)
                _, timestamp = msg.timestamp()
                raw = msg.headers() or []
                headers = raw.items() if isinstance(raw, dict) else raw
                row = [
                    f"{source}:{query.topic}:{query.partition}:{offset}",
                    query.topic,
                    query.partition,
                    offset,
                    timestamp if timestamp >= 0 else None,
                    _text(msg.key()),
                    json.dumps([(name, _text(value)) for name, value in headers]),
                    _text(msg.value()),
                ]
                size += len(json.dumps(row, ensure_ascii=False).encode())
                if size > 8 * 1024**2 - 1024:
                    if result.rows:
                        break
                    raise InvalidRecord(
                        "Kafka record exceeds the 8 MiB transfer limit."
                    )
                result.rows.append(row)
                cursor = offset + 1
            result.row_count = len(result.rows)
            return result, str(cursor)

    def follow(self, query: Follow) -> Generator[Batch]:
        """Keep one assigned consumer until disconnect. Each pull is nonblocking."""
        with _request(), self._partition(query) as (consumer, tp, low, high):
            cursor = high if query.offset is None else int(query.offset)
            if not low <= cursor <= high:
                raise OffsetExpired("Offset no longer available")
            consumer.assign([TopicPartition(tp.topic, tp.partition, cursor)])
            # Confirm the exact starting position even when the partition is idle.
            yield Batch(next_offset=str(cursor), messages=[])
            while True:
                records = []
                for _ in range(20):
                    msg = consumer.poll(0)
                    if msg is None:
                        break
                    if error := msg.error():
                        if error.code() == KafkaError._PARTITION_EOF:
                            break
                        if error.code() == KafkaError._AUTO_OFFSET_RESET:
                            raise OffsetExpired("Offset no longer available")
                        raise AdapterError(ERROR)
                    offset = msg.offset()
                    if offset is None or offset < cursor:
                        raise AdapterError(ERROR)
                    records.append(_preview(msg))
                    cursor = offset + 1
                yield Batch(next_offset=str(cursor), messages=records)

    def groups(self) -> list[str]:
        with _request():
            admin = AdminClient(self.options)
            result = admin.list_consumer_groups(request_timeout=TIMEOUT).result(
                TIMEOUT + 1
            )
            if result.errors:
                raise AdapterError(ERROR)
            return sorted(group.group_id for group in result.valid)[:500]

    def lag(self, query: GroupPartition) -> Lag:
        with _request(), self._partition(query) as (_, tp, _, high):
            request = ConsumerGroupTopicPartitions(query.group, [tp])
            admin = AdminClient(self.options)
            future = admin.list_consumer_group_offsets(
                [request], request_timeout=TIMEOUT
            )[query.group]
            offsets = future.result(TIMEOUT + 1).topic_partitions
            if not offsets or offsets[0].error:
                raise AdapterError(ERROR)
            offset = offsets[0].offset
            return Lag(
                committed=str(offset) if offset >= 0 else None,
                end=str(high),
                lag=str(max(0, high - offset)) if offset >= 0 else None,
            )
