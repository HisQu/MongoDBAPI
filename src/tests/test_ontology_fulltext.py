from types import SimpleNamespace

import pytest

import MongoDBAPI.ontologies as ontologies


def test_query_to_mongodb_keeps_regest_paths_as_default():
    assert ontologies.query_to_mongodb(
        {"type": "phrase", "value": "test"}
    )["phrase"]["path"] == [
        {"value": "header", "multi": "exact"},
        {"value": "subentries", "multi": "exact"},
    ]


@pytest.mark.asyncio
async def test_get_ontology_by_fulltext_returns_matches_and_score(monkeypatch):
    captured = {}
    expected_results = [
        {"_id": "ontology-1", "ontology_name": "Test", "score": 8.2}
    ]

    class DummyCursor:
        async def to_list(self, length=None):
            return expected_results

    class DummyCollection:
        async def aggregate(self, pipeline):
            captured["pipeline"] = pipeline
            return DummyCursor()

    async def fake_get_collection(db_name, collection_name):
        captured["collection"] = (db_name, collection_name)
        return DummyCollection()

    monkeypatch.setattr(ontologies, "get_collection", fake_get_collection)
    context = SimpleNamespace(ontology_collection="ontologies__test")

    result = await ontologies.get_ontology_by_fulltext(
        context,
        {"type": "phrase", "value": "Test"},
        page=2,
        page_size=10,
        scoring_option="constant",
    )

    assert result == expected_results
    assert captured["collection"] == (
        ontologies.ONTOLOGY_DB_NAME,
        "ontologies__test",
    )
    assert captured["pipeline"][0] == {
        "$search": {
            "index": "ontology_search",
            "phrase": {
                "query": "Test",
                "path": ["ontology_name", "explanation", "abox", "tbox"],
                "score": {"constant": {"value": 1}},
            },
        }
    }
    assert captured["pipeline"][-2:] == [{"$skip": 10}, {"$limit": 10}]
    assert captured["pipeline"][1]["$project"]["score"] == {"$meta": "searchScore"}


@pytest.mark.asyncio
async def test_get_ontology_by_fulltext_empty_query_skips_database(monkeypatch):
    async def fail_if_called(*args, **kwargs):
        pytest.fail("Database should not be accessed for an empty query")

    monkeypatch.setattr(ontologies, "get_collection", fail_if_called)

    result = await ontologies.get_ontology_by_fulltext(
        SimpleNamespace(ontology_collection="ontologies__test"),
        {},
        page=1,
        page_size=10,
    )

    assert result is None


@pytest.mark.asyncio
async def test_count_ontology_by_fulltext_returns_total(monkeypatch):
    captured = {}

    class DummyCursor:
        async def to_list(self, length=None):
            return [{"total": 7}]

    class DummyCollection:
        async def aggregate(self, pipeline):
            captured["pipeline"] = pipeline
            return DummyCursor()

    async def fake_get_collection(db_name, collection_name):
        captured["collection"] = (db_name, collection_name)
        return DummyCollection()

    monkeypatch.setattr(ontologies, "get_collection", fake_get_collection)
    context = SimpleNamespace(ontology_collection="ontologies__test")

    result = await ontologies.count_ontology_by_fulltext(
        context, {"type": "phrase", "value": "Test"}
    )

    assert result == 7
    assert captured["collection"] == (
        ontologies.ONTOLOGY_DB_NAME,
        "ontologies__test",
    )
    assert captured["pipeline"] == [
        {
            "$search": {
                "index": "ontology_search",
                "phrase": {
                    "query": "Test",
                    "path": ["ontology_name", "explanation", "abox", "tbox"],
                },
            }
        },
        {"$count": "total"},
    ]


@pytest.mark.asyncio
async def test_count_ontology_by_fulltext_empty_query_skips_database(monkeypatch):
    async def fail_if_called(*args, **kwargs):
        pytest.fail("Database should not be accessed for an empty query")

    monkeypatch.setattr(ontologies, "get_collection", fail_if_called)

    result = await ontologies.count_ontology_by_fulltext(
        SimpleNamespace(ontology_collection="ontologies__test"), {}
    )

    assert result is None
