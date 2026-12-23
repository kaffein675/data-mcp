import importlib
import sys
from unittest.mock import patch, MagicMock, PropertyMock
from types import SimpleNamespace

import pytest


def _reload_for_kafka():
    """Перезагружает зависимости Kafka-модулей."""
    mods = [
        "data_mcp.core.config",
        "data_mcp.core.kafka_client",
        "data_mcp.core.security",
        "data_mcp.core.app",
        "data_mcp.tools.kafka_tools",
    ]
    for m in mods:
        if m in sys.modules:
            importlib.reload(sys.modules[m])


def _make_msg(topic="orders", partition=0, offset=42, key=None, value=None, ts=1700000000000):
    return SimpleNamespace(
        topic=topic, partition=partition, offset=offset,
        key=key, value=value, timestamp=ts,
    )


def _make_metadata(topics_dict):
    """
    topics_dict: {name: {partition_id: SimpleNamespace(leader, replicas, isr)}}
    """
    built = {}
    for name, parts in topics_dict.items():
        built[name] = SimpleNamespace(
            partitions=parts,
            error=None,
        )
    return SimpleNamespace(topics=built)


class TestKafkaDecode:
    def test_json_value(self):
        from data_mcp.tools.kafka_tools import _decode
        assert _decode(b'{"id": 1}') == {"id": 1}

    def test_plain_utf8(self):
        from data_mcp.tools.kafka_tools import _decode
        assert _decode(b"hello") == "hello"

    def test_binary_fallback(self):
        from data_mcp.tools.kafka_tools import _decode
        result = _decode(b"\xff\xfe")
        assert isinstance(result, str)

    def test_none(self):
        from data_mcp.tools.kafka_tools import _decode
        assert _decode(None) is None


class TestKafkaListTopics:
    def test_lists_topics(self, kafka_env):
        _reload_for_kafka()
        from data_mcp.tools.kafka_tools import kafka_list_topics

        mock_consumer = MagicMock()
        parts = {0: SimpleNamespace(leader=1, replicas=[1], isr=[1]),
                 1: SimpleNamespace(leader=2, replicas=[2], isr=[2])}
        mock_consumer.list_topics.return_value = _make_metadata({"orders": parts, "users": {}})

        with patch("data_mcp.core.kafka_client.get_consumer", return_value=mock_consumer):
            result = kafka_list_topics()
            assert "orders" in result
            assert "users" in result
            assert "2" in result  # число партиций у orders

    def test_empty(self, kafka_env):
        _reload_for_kafka()
        from data_mcp.tools.kafka_tools import kafka_list_topics

        mock_consumer = MagicMock()
        mock_consumer.list_topics.return_value = _make_metadata({})
        with patch("data_mcp.core.kafka_client.get_consumer", return_value=mock_consumer):
            result = kafka_list_topics()
            assert "не найдены" in result

    def test_connection_error(self, kafka_env):
        _reload_for_kafka()
        from data_mcp.tools.kafka_tools import kafka_list_topics

        with patch("data_mcp.core.kafka_client.get_consumer", side_effect=RuntimeError("broker down")):
            result = kafka_list_topics()
            assert "Ошибка" in result
            assert "broker down" in result


class TestKafkaDescribeTopic:
    def test_describes_partitions(self, kafka_env):
        _reload_for_kafka()
        from data_mcp.tools.kafka_tools import kafka_describe_topic

        mock_consumer = MagicMock()
        parts = {0: SimpleNamespace(leader=1, replicas=[1, 2], isr=[1]),
                 1: SimpleNamespace(leader=2, replicas=[2], isr=[2, 1])}
        mock_consumer.list_topics.return_value = _make_metadata({"orders": parts})

        with patch("data_mcp.core.kafka_client.get_consumer", return_value=mock_consumer):
            result = kafka_describe_topic("orders")
            assert "orders" in result
            assert "Партиций: 2" in result

    def test_missing_topic(self, kafka_env):
        _reload_for_kafka()
        from data_mcp.tools.kafka_tools import kafka_describe_topic

        mock_consumer = MagicMock()
        mock_consumer.list_topics.return_value = _make_metadata({})
        with patch("data_mcp.core.kafka_client.get_consumer", return_value=mock_consumer):
            result = kafka_describe_topic("nope")
            assert "не найден" in result


class TestKafkaConsume:
    def test_consume_latest(self, kafka_env):
        _reload_for_kafka()
        from data_mcp.tools.kafka_tools import kafka_consume

        mock_consumer = MagicMock()
        parts = {0: SimpleNamespace(leader=1, replicas=[1], isr=[1])}
        mock_consumer.list_topics.return_value = _make_metadata({"orders": parts})
        mock_consumer.end_offsets.return_value = {"_tp0": 10}
        # end_offsets возвращает dict по TopicPartition; подменим поведение через side_effect
        from kafka import TopicPartition
        tp = TopicPartition("orders", 0)
        mock_consumer.end_offsets.return_value = {tp: 10}
        mock_consumer.consume.return_value = [
            _make_msg(offset=8, key=b"k1", value=b'{"id": 1}'),
            _make_msg(offset=9, key=None, value=b"plain"),
        ]

        with patch("data_mcp.core.kafka_client.get_consumer", return_value=mock_consumer):
            result = kafka_consume("orders", limit=50)
            assert "Прочитано **2**" in result
            assert "k1" in result
            mock_consumer.assign.assert_called_once()
            # seek к концу: end - limit
            seek_call = mock_consumer.seek.call_args[0]
            assert seek_call[1] == max(0, 10 - 50)

    def test_consume_from_offset(self, kafka_env):
        _reload_for_kafka()
        from data_mcp.tools.kafka_tools import kafka_consume

        mock_consumer = MagicMock()
        parts = {0: SimpleNamespace(leader=1, replicas=[1], isr=[1])}
        mock_consumer.list_topics.return_value = _make_metadata({"orders": parts})
        mock_consumer.consume.return_value = [
            _make_msg(offset=5, value=b'{"x": 1}'),
        ]

        with patch("data_mcp.core.kafka_client.get_consumer", return_value=mock_consumer):
            result = kafka_consume("orders", from_offset=5)
            from kafka import TopicPartition
            mock_consumer.seek.assert_called_once_with(
                TopicPartition("orders", 0), 5
            )
            assert "Прочитано **1**" in result

    def test_consume_explicit_partition_skips_metadata(self, kafka_env):
        _reload_for_kafka()
        from data_mcp.tools.kafka_tools import kafka_consume

        mock_consumer = MagicMock()
        mock_consumer.end_offsets.return_value = {}
        mock_consumer.consume.return_value = []

        with patch("data_mcp.core.kafka_client.get_consumer", return_value=mock_consumer):
            result = kafka_consume("orders", partition=3)
            # Без metadata-запроса: только assign
            mock_consumer.list_topics.assert_not_called()
            assert "Новых сообщений нет" in result

    def test_consume_missing_topic(self, kafka_env):
        _reload_for_kafka()
        from data_mcp.tools.kafka_tools import kafka_consume

        mock_consumer = MagicMock()
        mock_consumer.list_topics.return_value = _make_metadata({})
        with patch("data_mcp.core.kafka_client.get_consumer", return_value=mock_consumer):
            result = kafka_consume("nope")
            assert "не найден" in result


class TestKafkaProduce:
    def test_produce_messages(self, kafka_readwrite_env):
        _reload_for_kafka()
        from data_mcp.tools.kafka_tools import kafka_produce

        mock_producer = MagicMock()
        future = MagicMock()
        mock_producer.send.return_value = future

        with patch("data_mcp.core.kafka_client.get_producer", return_value=mock_producer):
            result = kafka_produce(
                "orders",
                [{"key": "u1", "value": {"id": 1}}, {"value": "plain"}],
            )
            assert "Отправлено 2" in result
            assert mock_producer.send.call_count == 2
            future.get.assert_called()

    def test_produce_dry_run(self, kafka_readwrite_env):
        _reload_for_kafka()
        from data_mcp.tools.kafka_tools import kafka_produce

        with patch("data_mcp.core.kafka_client.get_producer") as mock_get:
            result = kafka_produce("orders", [{"key": "k", "value": {"a": 1}}], dry_run=True)
            assert "DRY RUN" in result
            mock_get.assert_not_called()

    def test_produce_empty(self, kafka_readwrite_env):
        _reload_for_kafka()
        from data_mcp.tools.kafka_tools import kafka_produce
        result = kafka_produce("orders", [])
        assert "Нет сообщений" in result

    def test_produce_invalid_message(self, kafka_readwrite_env):
        _reload_for_kafka()
        from data_mcp.tools.kafka_tools import kafka_produce
        result = kafka_produce("orders", ["not-a-dict"])
        assert "объектом" in result

    def test_produce_send_error(self, kafka_readwrite_env):
        _reload_for_kafka()
        from data_mcp.tools.kafka_tools import kafka_produce

        mock_producer = MagicMock()
        mock_producer.send.side_effect = RuntimeError("broker down")
        with patch("data_mcp.core.kafka_client.get_producer", return_value=mock_producer):
            with pytest.raises(RuntimeError, match="Ошибка отправки"):
                kafka_produce("orders", [{"value": "x"}])


class TestKafkaClientSingleton:
    def test_consumer_singleton(self, kafka_env):
        _reload_for_kafka()
        import data_mcp.core.kafka_client as kc

        with patch.object(kc, "_import_kafka") as mock_import:
            mock_kafka = MagicMock()
            mock_import.return_value = mock_kafka
            c1 = kc.get_consumer()
            c2 = kc.get_consumer()
            assert c1 is c2
            # KafkaConsumer создан ровно один раз
            mock_kafka.KafkaConsumer.assert_called_once()

    def test_producer_singleton(self, kafka_env):
        _reload_for_kafka()
        import data_mcp.core.kafka_client as kc

        with patch.object(kc, "_import_kafka") as mock_import:
            mock_kafka = MagicMock()
            mock_import.return_value = mock_kafka
            p1 = kc.get_producer()
            p2 = kc.get_producer()
            assert p1 is p2
            mock_kafka.KafkaProducer.assert_called_once()

    def test_reset_clients(self, kafka_env):
        _reload_for_kafka()
        import data_mcp.core.kafka_client as kc

        with patch.object(kc, "_import_kafka") as mock_import:
            mock_kafka = MagicMock()
            mock_import.return_value = mock_kafka
            kc.get_consumer()
            kc.reset_clients()
            assert kc._consumers == {}
            mock_kafka.KafkaConsumer.return_value.close.assert_called_once()

    def test_missing_library_raises_helpful_error(self, kafka_env, monkeypatch):
        _reload_for_kafka()
        import data_mcp.core.kafka_client as kc

        # Имитируем отсутствие библиотеки: import kafka выбросит ImportError
        monkeypatch.setitem(sys.modules, "kafka", None)
        with pytest.raises(RuntimeError, match="kafka-python-ng"):
            kc.get_consumer()

class TestKafkaMultiCluster:
    """Несколько Kafka-кластеров: клиенты по имени источника."""

    def test_separate_consumers_per_cluster(self, config_file):
        from tests.helpers import write_config
        write_config(config_file, {
            "mode": "readonly",
            "sources": {
                "kafka": {"type": "kafka", "bootstrap_servers": "localhost:9092"},
                "prod": {"type": "kafka", "bootstrap_servers": "prod:9092"},
            },
        })
        _reload_for_kafka()
        import data_mcp.core.kafka_client as kc

        with patch.object(kc, "_import_kafka") as mock_import:
            mock_kafka = MagicMock()
            # Разные клиенты на каждый вызов KafkaConsumer(...)
            mock_kafka.KafkaConsumer.side_effect = [MagicMock(), MagicMock()]
            mock_import.return_value = mock_kafka
            default_c = kc.get_consumer("kafka")   # дефолтный кластер
            prod_c = kc.get_consumer("prod")       # именованный
            assert default_c is not prod_c
            # Адреса разные
            calls = mock_kafka.KafkaConsumer.call_args_list
            servers = [c.kwargs["bootstrap_servers"] for c in calls]
            assert "localhost:9092" in servers
            assert "prod:9092" in servers

    def test_multiple_clusters_without_source_raises(self, config_file):
        from tests.helpers import write_config
        write_config(config_file, {
            "mode": "readonly",
            "sources": {
                "a": {"type": "kafka", "bootstrap_servers": "a:9092"},
                "b": {"type": "kafka", "bootstrap_servers": "b:9092"},
            },
        })
        _reload_for_kafka()
        import data_mcp.core.kafka_client as kc

        with pytest.raises(RuntimeError, match="source"):
            kc.get_consumer()

    def test_no_kafka_source_raises(self, config_file):
        _reload_for_kafka()
        import data_mcp.core.kafka_client as kc

        with pytest.raises(RuntimeError, match="Kafka"):
            kc.get_consumer()

    def test_named_source_unknown_raises(self, kafka_env):
        _reload_for_kafka()
        import data_mcp.core.kafka_client as kc

        with pytest.raises(RuntimeError):
            kc.get_consumer("nope")
