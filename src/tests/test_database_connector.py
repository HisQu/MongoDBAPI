"""Connector diagnostics never render credentials or driver exception messages."""

import importlib.util
import logging
import sys
import traceback
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest


URI = "mongodb://test_user:test_password@127.0.0.1:27027/fake?secret=test_query"
SENTINEL = "upstream-credential-sentinel"


class ConnectionFailure(Exception):
    pass


@pytest.fixture
def connector(monkeypatch, caplog):
    """Load this source file with no dotenv reads or real database client imports."""
    state = SimpleNamespace(
        clients=[], databases={}, constructor_error=False, ping_error=False,
        close_error=False, dotenv_calls=[],
    )

    class Client:
        def __init__(self, uri, **options):
            assert uri == URI
            assert options == {"serverSelectionTimeoutMS": 5000, "maxPoolSize": 10,
                               "minPoolSize": 1}
            if state.constructor_error:
                raise ConnectionFailure(f"{URI}: {SENTINEL}")
            state.clients.append(self)
            self.admin = self
            self.pings = 0
            self.closes = 0

        async def command(self, command):
            assert command == "ping"
            self.pings += 1
            if state.ping_error:
                raise ConnectionFailure(f"{URI}: {SENTINEL}")

        async def close(self):
            self.closes += 1
            if state.close_error:
                raise ConnectionFailure(f"{URI}: {SENTINEL}")

        def __getitem__(self, name):
            return state.databases.setdefault(name, {})

    pymongo = ModuleType("pymongo")
    pymongo.AsyncMongoClient = Client
    dotenv = ModuleType("dotenv")
    dotenv.load_dotenv = lambda: state.dotenv_calls.append(True)
    monkeypatch.setitem(sys.modules, "pymongo", pymongo)
    monkeypatch.setitem(sys.modules, "dotenv", dotenv)
    monkeypatch.setenv("MONGO_URI", URI)
    caplog.set_level(logging.INFO)
    source = Path(__file__).resolve().parents[1] / "MongoDBAPI" / "database_connector.py"
    spec = importlib.util.spec_from_file_location("connector_logging_test", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert state.dotenv_calls == [True]
    return module, state


def _assert_safe(text):
    for secret in (URI, "test_user", "test_password", "test_query", SENTINEL):
        assert secret not in text


def test_import_does_not_log_connection_credentials(connector, caplog):
    module, state = connector
    assert module.MONGO_URI == URI
    assert state.clients == []
    _assert_safe(caplog.text)


@pytest.mark.asyncio
async def test_success_preserves_connection_options_and_per_loop_cache(connector, caplog):
    module, state = connector
    first = await module.get_mongo_client()
    assert await module.get_mongo_client() is first
    database = await module.get_db("fixture_database")
    assert await module.get_db("fixture_database") is database
    collection = object()
    database["fixture_collection"] = collection
    assert await module.get_collection("fixture_database", "fixture_collection") is collection
    assert len(state.clients) == 1 and first.pings == 1
    await module.close_mongo_client()
    assert first.closes == 1
    assert module._mongo_client is None and module._current_loop_id is None
    assert module._db_cache == {}
    assert "Successfully connected to MongoDB" in caplog.text
    _assert_safe(caplog.text)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["constructor", "ping", "ping_and_cleanup"])
async def test_connection_failure_has_safe_logs_and_rendered_traceback(
    connector, caplog, failure,
):
    module, state = connector
    state.constructor_error = failure == "constructor"
    state.ping_error = failure != "constructor"
    state.close_error = failure == "ping_and_cleanup"
    with pytest.raises(RuntimeError, match=r"^Failed to connect to MongoDB\.$") as raised:
        await module.get_mongo_client()
    assert raised.value.__cause__ is None and raised.value.__suppress_context__
    assert module._mongo_client is None and module._current_loop_id is None
    assert "ConnectionFailure" in caplog.text
    if state.clients:
        assert state.clients[0].closes == 1
    _assert_safe(caplog.text)
    _assert_safe("".join(traceback.format_exception(raised.value)))


@pytest.mark.asyncio
async def test_previous_loop_close_failure_does_not_leak_or_block_new_client(connector, caplog):
    module, state = connector
    first = await module.get_mongo_client()
    state.close_error = True
    module._current_loop_id = -1
    second = await module.get_mongo_client()
    assert second is not first and first.closes == 1 and second.pings == 1
    assert "Error closing previous MongoDB client (ConnectionFailure)" in caplog.text
    _assert_safe(caplog.text)


@pytest.mark.asyncio
async def test_explicit_close_failure_logs_safe_type_and_clears_cache(connector, caplog):
    module, state = connector
    await module.get_db("fixture_database")
    state.close_error = True
    await module.close_mongo_client()
    assert module._mongo_client is None and module._current_loop_id is None
    assert module._db_cache == {}
    assert "Error closing MongoDB client (ConnectionFailure)" in caplog.text
    _assert_safe(caplog.text)


@pytest.mark.asyncio
async def test_collection_failure_keeps_none_contract_without_raw_error(connector, caplog, monkeypatch):
    module, _state = connector

    async def failed_db(_name):
        raise ConnectionFailure(f"{URI}: {SENTINEL}")

    monkeypatch.setattr(module, "get_db", failed_db)
    assert await module.get_collection("fixture_database", "fixture_collection") is None
    assert "ConnectionFailure" in caplog.text
    _assert_safe(caplog.text)
