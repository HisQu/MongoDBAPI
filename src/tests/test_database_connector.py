from __future__ import annotations

import logging
from typing import Any

import pytest

from MongoDBAPI import database_connector


class _FakeAdmin:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    async def command(self, _command: str) -> None:
        if self.error is not None:
            raise self.error


class _FakeClient:
    error: Exception | None = None
    close_error: Exception | None = None

    def __init__(self, *_args: Any, **_kwargs: Any) -> None:
        self.admin = _FakeAdmin(self.error)

    async def close(self) -> None:
        if self.close_error is not None:
            raise self.close_error


@pytest.fixture(autouse=True)
def reset_connector_state() -> None:
    database_connector._mongo_client = None
    database_connector._db_cache.clear()
    database_connector._current_loop_id = None
    _FakeClient.error = None
    _FakeClient.close_error = None


@pytest.mark.asyncio
async def test_connection_logs_do_not_include_mongodb_credentials(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    password = "never-log-this-password"
    mongo_uri = f"mongodb://publication-user:{password}@database.example:27017/research"
    monkeypatch.setattr(database_connector, "MONGO_URI", mongo_uri)
    monkeypatch.setattr(database_connector, "AsyncMongoClient", _FakeClient)

    with caplog.at_level(logging.INFO):
        await database_connector.get_mongo_client()

    assert "Attempting to connect to MongoDB." in caplog.text
    assert password not in caplog.text
    assert mongo_uri not in caplog.text


@pytest.mark.asyncio
async def test_connection_errors_do_not_repeat_provider_messages(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    password = "never-repeat-this-password"
    mongo_uri = f"mongodb://publication-user:{password}@database.example:27017/research"
    _FakeClient.error = RuntimeError(f"Connection failed for {mongo_uri}")
    _FakeClient.close_error = RuntimeError(f"Close failed for {mongo_uri}")
    monkeypatch.setattr(database_connector, "MONGO_URI", mongo_uri)
    monkeypatch.setattr(database_connector, "AsyncMongoClient", _FakeClient)

    with (
        caplog.at_level(logging.ERROR),
        pytest.raises(RuntimeError, match=r"^Failed to connect to MongoDB\.$"),
    ):
        await database_connector.get_mongo_client()

    assert password not in caplog.text
    assert mongo_uri not in caplog.text
