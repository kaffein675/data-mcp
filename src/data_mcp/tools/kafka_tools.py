"""
Инструменты Kafka: список топиков, описание, чтение и запись сообщений.
Чтение доступно в обоих режимах, запись — только в readwrite.
"""
import json
import logging
from typing import Any, Dict, List, Optional

from data_mcp.core.app import mcp
from data_mcp.core.config import (
    register_write_tool,
    KAFKA_CONSUME_LIMIT,
)
from data_mcp.core.security import (
    audit_action,
    query_timeout,
    dry_run_result,
)

logger = logging.getLogger(__name__)


def _decode(raw: Optional[bytes]) -> Any:
    """
    Декодирует значение/ключ сообщения.
    Пробует JSON, иначе — utf-8, иначе — repr байтов.
    """
    if raw is None:
        return None
    if isinstance(raw, (bytes, bytearray)):
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return repr(raw)
        try:
            return json.loads(text)
        except (json.JSONDecodeError, ValueError):
            return text
    return raw


def _msg_to_dict(msg) -> Dict[str, Any]:
    """Преобразует kafka-сообщение в плоский словарь для вывода."""
    return {
        "topic": msg.topic,
        "partition": msg.partition,
        "offset": msg.offset,
        "key": _decode(getattr(msg, "key", None)),
        "value": _decode(getattr(msg, "value", None)),
        "timestamp": getattr(msg, "timestamp", None),
    }


def _format_messages(msgs: List[Dict[str, Any]]) -> str:
    """Формирует Markdown-таблицу сообщений."""
    if not msgs:
        return "*Новых сообщений нет*"

    lines = ["| Partition | Offset | Key | Value | Timestamp |",
             "| --- | --- | --- | --- | --- |"]
    for m in msgs:
        key = json.dumps(m["key"], ensure_ascii=False) if m["key"] is not None else "—"
        value = json.dumps(m["value"], ensure_ascii=False) if m["value"] is not None else "—"
        # Обрезаем слишком длинные значения
        if len(value) > 300:
            value = value[:300] + "…"
        ts = m["timestamp"] or "—"
        lines.append(f"| {m['partition']} | {m['offset']} | {key} | {value} | {ts} |")
    return "\n".join(lines)


# ==================== ЧТЕНИЕ ====================

@mcp.tool()
def kafka_list_topics(source: Optional[str] = None) -> str:
    """
    Возвращает список топиков Kafka и количество партиций в каждом.
    Вызывай этот инструмент в начале работы с Kafka, чтобы понять структуру.

    Args:
        source: Имя Kafka-кластера (см. list_sources). По умолчанию — единственный настроенный.
    """
    try:
        from data_mcp.core.kafka_client import get_consumer, consumer_lock
        with consumer_lock:
            consumer = get_consumer(source)
            metadata = consumer.list_topics(timeout=10)
            topics = metadata.topics
    except Exception as e:
        logger.error(f"kafka_list_topics error: {e}")
        return f"Ошибка: {e}"

    if not topics:
        return "Топики не найдены."

    result = f"# Топики Kafka ({len(topics)})\n\n"
    result += "| Топик | Партиций |\n| --- | --- |\n"
    for name in sorted(topics)[:200]:
        partitions = topics[name].partitions if hasattr(topics[name], "partitions") else "?"
        result += f"| {name} | {partitions} |\n"

    if len(topics) > 200:
        result += f"\n*...и ещё {len(topics) - 200} топиков*"

    return result


@mcp.tool()
def kafka_describe_topic(topic: str, source: Optional[str] = None) -> str:
    """
    Возвращает описание топика Kafka: партиции, реплики, лидеры.

    Args:
        topic: Имя топика
        source: Имя Kafka-кластера (см. list_sources). По умолчанию — единственный настроенный.
    """
    try:
        from data_mcp.core.kafka_client import get_consumer, consumer_lock
        with consumer_lock:
            consumer = get_consumer(source)
            metadata = consumer.list_topics(topic, timeout=10)
    except Exception as e:
        logger.error(f"kafka_describe_topic error: {e}")
        return f"Ошибка: {e}"

    if topic not in metadata.topics:
        return f"Топик '{topic}' не найден."

    topic_meta = metadata.topics[topic]
    if topic_meta.error is not None:
        return f"Ошибка при чтении топика '{topic}': {topic_meta.error}"

    result = f"# Топик {topic}\n\n"
    result += f"Партиций: {len(topic_meta.partitions)}\n\n"
    result += "| Партиция | Лидер | Реплики | ISR |\n| --- | --- | --- | --- |\n"
    for pid in sorted(topic_meta.partitions):
        p = topic_meta.partitions[pid]
        replicas = ", ".join(str(r) for r in (p.replicas or []))
        isrs = ", ".join(str(r) for r in (p.isr or []))
        result += f"| {pid} | {p.leader} | {replicas} | {isrs} |\n"

    return result


@mcp.tool()
@query_timeout
def kafka_consume(
    topic: str,
    limit: Optional[int] = None,
    partition: Optional[int] = None,
    from_offset: Optional[int] = None,
    source: Optional[str] = None,
) -> str:
    """
    Читает сообщения из топика Kafka (без консьюмер-группы, ручной assign).

    По умолчанию читает последние сообщения через seek к концу партиции.
    Для чтения с конкретного офсета передай from_offset.

    Args:
        topic: Имя топика
        limit: Максимум сообщений (по умолчанию KAFKA_CONSUME_LIMIT=100)
        partition: Номер партиции. Если не указан — читается первая партиция
        from_offset: Начать с этого офсета. Если не указан — последние сообщения
        source: Имя Kafka-кластера (см. list_sources). По умолчанию — единственный настроенный.
    """
    try:
        from data_mcp.core import kafka_client
        from kafka import TopicPartition

        limit = limit or KAFKA_CONSUME_LIMIT

        # KafkaConsumer не потокобезопасен — весь assign/seek/consume под локом.
        with kafka_client.consumer_lock:
            consumer = kafka_client.get_consumer(source)

            # Определяем партиции
            if partition is not None:
                tps = [TopicPartition(topic, partition)]
            else:
                metadata = consumer.list_topics(topic, timeout=10)
                if topic not in metadata.topics:
                    return f"Топик '{topic}' не найден."
                first_partition = min(metadata.topics[topic].partitions.keys())
                tps = [TopicPartition(topic, first_partition)]

            consumer.assign(tps)

            if from_offset is not None:
                for tp in tps:
                    consumer.seek(tp, from_offset)
            else:
                # Читаем хвост: seek к концу, вычисляем начало от него
                end_offsets = consumer.end_offsets(tps)
                for tp in tps:
                    end = end_offsets.get(tp, 0)
                    consumer.seek(tp, max(0, end - limit))

            messages = []
            for tp in tps:
                batch = consumer.consume(num_messages=limit, timeout=5)
                for msg in batch:
                    messages.append(_msg_to_dict(msg))
                    if len(messages) >= limit:
                        break
                if len(messages) >= limit:
                    break

        logger.info(f"kafka_consume: {len(messages)} message(s) from {topic}")
        result = f"Прочитано **{len(messages)}** сообщение(й) из `{topic}`:\n\n"
        result += _format_messages(messages)
        return result
    except Exception as e:
        logger.error(f"kafka_consume error: {e}")
        return f"Ошибка: {e}"


# ==================== ЗАПИСЬ (readwrite) ====================

@register_write_tool(mcp)
@audit_action
@query_timeout
def kafka_produce(
    topic: str,
    messages: List[Dict[str, Any]],
    dry_run: bool = False,
    source: Optional[str] = None,
) -> str:
    """
    Отправляет сообщения в топик Kafka.

    Ключ и значение сериализуются в JSON (dict/list/скаляры).
    Только в readwrite-режиме.

    Args:
        topic: Имя топика
        messages: Массив объектов {"key": ..., "value": ...}.
                  Пример: [{"key": "user1", "value": {"id": 1}}]
        dry_run: Если True — показывает, что будет отправлено, без отправки
        source: Имя Kafka-кластера (см. list_sources). По умолчанию — единственный настроенный.
    """
    if not messages:
        return "Нет сообщений для отправки."

    prepared = []
    for i, msg in enumerate(messages):
        if not isinstance(msg, dict):
            return f"Сообщение №{i + 1} должно быть объектом с ключами key/value."
        key = msg.get("key")
        value = msg.get("value")
        prepared.append({
            "key": json.dumps(key, ensure_ascii=False).encode("utf-8") if key is not None else None,
            "value": json.dumps(value, ensure_ascii=False).encode("utf-8"),
        })

    if dry_run:
        preview = [
            {"key": p["key"].decode("utf-8") if p["key"] else None,
             "value": p["value"].decode("utf-8")}
            for p in prepared
        ]
        return dry_run_result(f"PRODUCE -> {topic}", str(preview), len(prepared))

    try:
        from data_mcp.core.kafka_client import get_producer
        producer = get_producer(source)
        futures = [
            producer.send(topic, key=p["key"], value=p["value"])
            for p in prepared
        ]
        # Ждём подтверждения отправки
        for fut in futures:
            fut.get(timeout=30)
    except Exception as e:
        logger.error(f"kafka_produce error: {e}")
        raise RuntimeError(f"Ошибка отправки в Kafka: {e}")

    logger.info(f"kafka_produce: {len(prepared)} message(s) to {topic}")
    return f"Отправлено {len(prepared)} сообщение(й) в топик `{topic}`."