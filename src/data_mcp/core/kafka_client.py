"""
Ленивый клиент Kafka (kafka-python-ng).
Клиент создаётся при первом обращении, импорт библиотеки — ленивый,
чтобы тесты работали без установленной библиотеки и брокера.
"""
import logging
import threading
from typing import Optional

from data_mcp.core.config import KAFKA_BOOTSTRAP_SERVERS

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_consumer = None  # kafka.KafkaConsumer
_producer = None  # kafka.KafkaProducer


def _import_kafka():
    """Ленивый импорт kafka-python-ng."""
    try:
        import kafka
        return kafka
    except ImportError as e:
        raise RuntimeError(
            "Для работы с Kafka установите зависимость: pip install kafka-python-ng"
        ) from e


def get_consumer():
    """
    Возвращает синглтон KafkaConsumer.
    Создаётся с group_id=None (ручной assign партиций в tools),
    value_deserializer=None — сырые байты, декодирование в tools.
    """
    global _consumer
    if _consumer is not None:
        return _consumer
    with _lock:
        if _consumer is None:
            kafka = _import_kafka()
            _consumer = kafka.KafkaConsumer(
                bootstrap_servers=KAFKA_BOOTSTRAP_SERVERS,
                group_id=None,
                auto_offset_reset="earliest",
                enable_auto_commit=False,
            )
            logger.info(f"Kafka consumer created: {KAFKA_BOOTSTRAP_SERVERS}")
    return _consumer


def get_producer():
    """Возвращает синглтон KafkaProducer."""
    global _producer
    if _producer is not None:
        return _producer
    with _lock:
        if _producer is None:
            kafka = _import_kafka()
            _producer = kafka.KafkaProducer(
                bootstrap_servers=KAFKA_BOOTSTRAP_SERVERS,
            )
            logger.info(f"Kafka producer created: {KAFKA_BOOTSTRAP_SERVERS}")
    return _producer


def reset_clients():
    """Закрывает и сбрасывает клиенты (для тестов)."""
    global _consumer, _producer
    with _lock:
        for client in (_consumer, _producer):
            if client is not None:
                try:
                    client.close()
                except Exception:
                    pass
        _consumer = None
        _producer = None