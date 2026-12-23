"""
Ленивый клиент Kafka (kafka-python-ng).
Клиенты создаются при первом обращении к каждому источнику, импорт
библиотеки — ленивый, чтобы тесты работали без установленной библиотеки.

Поддержка нескольких Kafka-кластеров: клиенты хранятся по имени источника
(дефолтный — "kafka", именованные — имя инстанса, напр. "prod").

KafkaConsumer не thread-safe — все операции с ним сериализуются
через consumer_lock() (HTTP-сервер обслуживает несколько сессий).
"""
import logging
import threading
from typing import Dict, Optional

from data_mcp.core.config import KAFKA_BOOTSTRAP_SERVERS, SOURCES, get_source

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_consumers: Dict[str, object] = {}  # source name -> kafka.KafkaConsumer
_producers: Dict[str, object] = {}  # source name -> kafka.KafkaProducer

# KafkaConsumer не потокобезопасен: assign/seek/poll — только под этим локом.
consumer_lock = threading.RLock()


def _import_kafka():
    """Ленивый импорт kafka-python-ng."""
    try:
        import kafka
        return kafka
    except ImportError as e:
        raise RuntimeError(
            "Для работы с Kafka установите зависимость: pip install kafka-python-ng"
        ) from e


def _resolve_source(source: Optional[str]) -> str:
    """
    Имя кластера Kafka: при source=None — единственный настроенный
    (или дефолтный "kafka").
    """
    if source is not None:
        return source
    kafka_sources = [n for n, s in SOURCES.items() if s["type"] == "kafka"]
    if len(kafka_sources) == 1:
        return kafka_sources[0]
    if not kafka_sources:
        raise RuntimeError(
            "Источник Kafka не настроен. Задайте KAFKA_BOOTSTRAP_SERVERS "
            "(или именованные KAFKA_<ИМЯ>_BOOTSTRAP_SERVERS)."
        )
    raise RuntimeError(
        f"Настроено несколько Kafka-кластеров: {', '.join(sorted(kafka_sources))}. "
        f"Укажите параметр source."
    )


def _bootstrap_for(source: str) -> str:
    """Bootstrap-адрес кластера; дефолтный берётся из плоской переменной."""
    if source == "kafka" and source not in SOURCES:
        return KAFKA_BOOTSTRAP_SERVERS
    return get_source(source, "kafka")["config"]["bootstrap_servers"]


def _wrap_connection_error(e: Exception, source: str, servers: str) -> RuntimeError:
    """Превращает ошибки Kafka в внятное сообщение с адресом брокера."""
    return RuntimeError(
        f"Не удалось подключиться к Kafka '{source}' ({servers}): {e}\n"
        f"Проверьте, что брокер запущен и адрес доступен "
        f"(например: nc -z {servers.split(':')[0]} "
        f"{servers.split(':')[1] if ':' in servers else '9092'})."
    )


def get_consumer(source: Optional[str] = None):
    """
    Возвращает KafkaConsumer для кластера (создаётся при первом обращении).
    group_id=None (ручной assign партиций в tools),
    value_deserializer=None — сырые байты, декодирование в tools.
    """
    name = _resolve_source(source)
    if name in _consumers:
        return _consumers[name]
    with _lock:
        if name not in _consumers:
            servers = _bootstrap_for(name)
            kafka = _import_kafka()
            try:
                _consumers[name] = kafka.KafkaConsumer(
                    bootstrap_servers=servers,
                    group_id=None,
                    auto_offset_reset="earliest",
                    enable_auto_commit=False,
                )
            except Exception as e:
                raise _wrap_connection_error(e, name, servers) from e
            logger.info(f"Kafka consumer created: {name} -> {servers}")
    return _consumers[name]


def get_producer(source: Optional[str] = None):
    """Возвращает KafkaProducer для кластера (создаётся при первом обращении)."""
    name = _resolve_source(source)
    if name in _producers:
        return _producers[name]
    with _lock:
        if name not in _producers:
            servers = _bootstrap_for(name)
            kafka = _import_kafka()
            try:
                _producers[name] = kafka.KafkaProducer(bootstrap_servers=servers)
            except Exception as e:
                raise _wrap_connection_error(e, name, servers) from e
            logger.info(f"Kafka producer created: {name} -> {servers}")
    return _producers[name]


def reset_clients():
    """Закрывает и сбрасывает все клиенты (для тестов)."""
    with _lock:
        for store in (_consumers, _producers):
            for client in store.values():
                if client is not None:
                    try:
                        client.close()
                    except Exception:
                        pass
            store.clear()