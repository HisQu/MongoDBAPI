import pytest
from types import SimpleNamespace

import MongoDBAPI.ontologies as ontologies


@pytest.mark.asyncio
async def test_get_regests_with_annotations_uses_fulltext_query_and_paginates(
    monkeypatch,
):
    captured = {}
    fulltext_results = [
        {"id": "REG-001", "score": 6.5},
        {"id": "REG-002", "score": 3.0},
        {"id": "REG-003", "score": 4.0},
    ]

    class DummyCursor:
        def __init__(self, results):
            self.results = results

        async def to_list(self, length=None):
            return self.results

    class DummyCollection:
        async def aggregate(self, pipeline):
            captured.setdefault("pipelines", []).append(pipeline)
            if len(captured["pipelines"]) == 1:
                return DummyCursor(
                    [
                        {"regest_id": "REG-001", "score": 2.5},
                        {"regest_id": "REG-001", "score": 1.5},
                        {"regest_id": "REG-002", "score": 5.0},
                        {"regest_id": "REG-003", "score": 0.5},
                    ]
                )
            return DummyCursor(fulltext_results)

    async def fake_get_collection(db_name, collection_name):
        captured.setdefault("collections", []).append((db_name, collection_name))
        return DummyCollection()

    monkeypatch.setattr(ontologies, "get_collection", fake_get_collection)

    context = SimpleNamespace(annotation_collection="annotations__main")
    result = await ontologies.get_regests_with_annotations(
        context,
        {"type": "phrase", "value": "friedrich"},
        header_annotation_labels=["person", "place"],
        subentry_annotation_labels=["event", "date"],
        page=2,
        page_size=1,
        scoring_option="constant",
    )

    data, total = result
    assert data == [{"id": "REG-002", "score": 8.0}]
    assert total == 3
    assert captured["collections"] == [
        (
            ontologies.annotated.ANNOTATED_DB_NAME,
            "annotations__main",
        ),
        (ontologies.rg_raw.RG_RAW_DB_NAME, ontologies.rg_raw.RG_RAW_COLLECTION_NAME),
    ]
    assert captured["pipelines"][0] == [
        {
            "$search": {
                "index": "annotation_label_search",
                "compound": {
                    "must": [
                        {
                            "phrase": {
                                "query": "person",
                                "path": ["header_entities.type"],
                                "score": {"constant": {"value": 1}},
                            }
                        },
                        {
                            "phrase": {
                                "query": "place",
                                "path": ["header_entities.type"],
                                "score": {"constant": {"value": 1}},
                            }
                        },
                        {
                            "phrase": {
                                "query": "event",
                                "path": ["subentry_entities.type"],
                                "score": {"constant": {"value": 1}},
                            }
                        },
                        {
                            "phrase": {
                                "query": "date",
                                "path": ["subentry_entities.type"],
                                "score": {"constant": {"value": 1}},
                            }
                        },
                    ]
                },
            }
        },
        {
            "$project": {
                "_id": 0,
                "regest_id": 1,
                "score": {"$meta": "searchScore"},
            }
        },
    ]
    assert captured["pipelines"][1] == [
        {
            "$search": {
                "index": "regest_raw_search",
                "compound": {
                    "must": [
                        {
                            "phrase": {
                                "query": "friedrich",
                                "path": ["header", "subentries"],
                                "score": {"constant": {"value": 1}},
                            }
                        },
                    ],
                    "filter": [
                        {
                            "in": {
                                "path": "id",
                                "value": ["REG-001", "REG-002", "REG-003"],
                            }
                        }
                    ],
                },
            },
        },
        {
            "$project": {
                "_id": 0,
                "id": 1,
                "score": {"$meta": "searchScore"},
            }
        },
    ]


@pytest.mark.asyncio
async def test_get_regests_with_annotations_skips_raw_search_without_label_matches(
    monkeypatch,
):
    collections = []

    class DummyCursor:
        async def to_list(self, length=None):
            return []

    class DummyCollection:
        async def aggregate(self, pipeline):
            return DummyCursor()

    async def fake_get_collection(db_name, collection_name):
        collections.append(collection_name)
        return DummyCollection()

    monkeypatch.setattr(ontologies, "get_collection", fake_get_collection)

    result = await ontologies.get_regests_with_annotations(
        SimpleNamespace(annotation_collection="annotations__main"),
        {"type": "phrase", "value": "friedrich"},
        header_annotation_labels=["person"],
        subentry_annotation_labels=[],
        page=1,
        page_size=10,
        scoring_option="constant",
    )

    assert result == ([], 0)
    assert collections == ["annotations__main"]


@pytest.mark.asyncio
async def test_get_regests_with_annotations_empty_query_skips_database(monkeypatch):
    async def fail_if_called(*args, **kwargs):
        pytest.fail("Database should not be accessed for an empty query")

    monkeypatch.setattr(ontologies, "get_collection", fail_if_called)

    result = await ontologies.get_regests_with_annotations(
        SimpleNamespace(annotation_collection="annotations__main"),
        {},
        header_annotation_labels=[],
        subentry_annotation_labels=[],
        page=1,
        page_size=10,
        scoring_option="constant",
    )

    assert result == ([], 0)


@pytest.mark.asyncio
async def test_get_regests_with_annotations_empty_query_searches_only_labels(
    monkeypatch,
):
    captured = {"collections": [], "pipeline": None}

    class DummyCursor:
        async def to_list(self, length=None):
            return [
                {"regest_id": "REG-001", "score": 2.5},
                {"regest_id": "REG-002", "score": 1.5},
                {"regest_id": "REG-001", "score": 3.0},
            ]

    class DummyCollection:
        async def aggregate(self, pipeline):
            captured["pipeline"] = pipeline
            return DummyCursor()

    async def fake_get_collection(db_name, collection_name):
        captured["collections"].append((db_name, collection_name))
        return DummyCollection()

    monkeypatch.setattr(ontologies, "get_collection", fake_get_collection)

    data, total = await ontologies.get_regests_with_annotations(
        SimpleNamespace(annotation_collection="annotations__main"),
        {},
        header_annotation_labels=["person"],
        subentry_annotation_labels=[],
        page=1,
        page_size=10,
        scoring_option="constant",
    )

    assert data == [
        {"id": "REG-001", "score": 3.0},
        {"id": "REG-002", "score": 1.5},
    ]
    assert total == 2
    assert captured["collections"] == [
        (ontologies.annotated.ANNOTATED_DB_NAME, "annotations__main")
    ]
    assert captured["pipeline"][0]["$search"]["index"] == "annotation_label_search"


@pytest.mark.asyncio
async def test_get_regests_with_annotations_uses_context_collection(
    monkeypatch,
):
    captured = {}

    class DummyCursor:
        def __init__(self, results):
            self.results = results

        async def to_list(self, length=None):
            return self.results

    class DummyCollection:
        def __init__(self, results):
            self.results = results

        async def aggregate(self, pipeline):
            captured.setdefault("pipelines", []).append(pipeline)
            return DummyCursor(self.results)

    async def fake_get_collection(db_name, collection_name):
        captured.setdefault("collections", []).append((db_name, collection_name))
        if collection_name == "annotations__feature-branch":
            return DummyCollection([{"regest_id": "REG-001", "score": 2.0}])
        return DummyCollection([{"id": "REG-001", "score": 2.0}])

    monkeypatch.setattr(ontologies, "get_collection", fake_get_collection)

    result = await ontologies.get_regests_with_annotations(
        SimpleNamespace(annotation_collection="annotations__feature-branch"),
        {"type": "phrase", "value": "friedrich"},
        header_annotation_labels=["person"],
        subentry_annotation_labels=[],
        page=1,
        page_size=10,
        scoring_option="constant",
    )

    assert result == ([{"id": "REG-001", "score": 4.0}], 1)
    assert captured["collections"] == [
        (
            ontologies.annotated.ANNOTATED_DB_NAME,
            "annotations__feature-branch",
        ),
        (ontologies.rg_raw.RG_RAW_DB_NAME, ontologies.rg_raw.RG_RAW_COLLECTION_NAME),
    ]


@pytest.mark.asyncio
async def test_specific_annotation_search_matches_labels_and_values_then_query(
    monkeypatch,
):
    captured = {"collections": [], "pipelines": []}

    class DummyCursor:
        def __init__(self, results):
            self.results = results

        async def to_list(self, length=None):
            return self.results

    class DummyCollection:
        def __init__(self, results):
            self.results = results

        async def aggregate(self, pipeline):
            captured["pipelines"].append(pipeline)
            return DummyCursor(self.results)

    async def fake_get_collection(db_name, collection_name):
        captured["collections"].append((db_name, collection_name))
        if collection_name == "annotations__main":
            return DummyCollection(
                [
                    {"regest_id": "REG-001", "score": 2.0},
                    {"regest_id": "REG-002", "score": 3.0},
                ]
            )
        return DummyCollection(
            [
                {"id": "REG-001", "score": 6.0},
                {"id": "REG-002", "score": 4.0},
                {"id": "REG-003", "score": 5.0},
            ]
        )

    monkeypatch.setattr(ontologies, "get_collection", fake_get_collection)

    data, total = await ontologies.specific_annotation_search(
        SimpleNamespace(annotation_collection="annotations__main"),
        {"type": "phrase", "value": "friedrich"},
        header_labels=["person"],
        header_values=["Friedrich"],
        subentry_labels=["event"],
        subentry_values=["coronation"],
        page=2,
        page_size=1,
        scoring_option="constant",
    )

    assert data == [{"id": "REG-002", "score": 7.0}]
    assert total == 2
    assert captured["collections"] == [
        (ontologies.annotated.ANNOTATED_DB_NAME, "annotations__main"),
        (ontologies.rg_raw.RG_RAW_DB_NAME, ontologies.rg_raw.RG_RAW_COLLECTION_NAME),
    ]
    assert captured["pipelines"][0][0]["$search"] == {
        "index": "annotation_label_search",
        "compound": {
            "must": [
                {
                    "phrase": {
                        "query": "person",
                        "path": ["header_entities.type"],
                        "score": {"constant": {"value": 1}},
                    }
                },
                {
                    "phrase": {
                        "query": "Friedrich",
                        "path": ["header_entities.value"],
                        "score": {"constant": {"value": 1}},
                    }
                },
                {
                    "phrase": {
                        "query": "event",
                        "path": ["subentry_entities.type"],
                        "score": {"constant": {"value": 1}},
                    }
                },
                {
                    "phrase": {
                        "query": "coronation",
                        "path": ["subentry_entities.value"],
                        "score": {"constant": {"value": 1}},
                    }
                },
            ]
        },
    }
    assert captured["pipelines"][0][1] == {
        "$match": {
            "$and": [
                {
                    "header_entities": {
                        "$elemMatch": {
                            "type": {"$regex": "person", "$options": "i"},
                            "value": {"$regex": "Friedrich", "$options": "i"},
                        }
                    }
                },
                {
                    "subentry_entities": {
                        "$elemMatch": {
                            "type": {"$regex": "event", "$options": "i"},
                            "value": {"$regex": "coronation", "$options": "i"},
                        }
                    }
                },
            ]
        }
    }
    assert captured["pipelines"][1][0]["$search"]["compound"]["filter"] == [
        {
            "in": {
                "path": "id",
                "value": ["REG-001", "REG-002"],
            }
        }
    ]


@pytest.mark.asyncio
async def test_specific_annotation_search_rejects_unpaired_values(monkeypatch):
    async def fail_if_called(*args, **kwargs):
        pytest.fail("Database should not be accessed with unpaired labels and values")

    monkeypatch.setattr(ontologies, "get_collection", fail_if_called)

    result = await ontologies.specific_annotation_search(
        SimpleNamespace(annotation_collection="annotations__main"),
        None,
        header_labels=["person"],
        header_values=[],
        subentry_labels=[],
        subentry_values=[],
        page=1,
        page_size=10,
    )

    assert result == ([], 0)


@pytest.mark.asyncio
async def test_specific_annotation_search_without_query_returns_annotation_matches(
    monkeypatch,
):
    collections = []

    class DummyCursor:
        async def to_list(self, length=None):
            return [
                {"regest_id": "REG-001", "score": 1.0},
                {"regest_id": "REG-001", "score": 2.5},
            ]

    class DummyCollection:
        async def aggregate(self, pipeline):
            return DummyCursor()

    async def fake_get_collection(db_name, collection_name):
        collections.append((db_name, collection_name))
        return DummyCollection()

    monkeypatch.setattr(ontologies, "get_collection", fake_get_collection)

    result = await ontologies.specific_annotation_search(
        SimpleNamespace(annotation_collection="annotations__main"),
        None,
        header_labels=["person"],
        header_values=["Friedrich"],
        subentry_labels=[],
        subentry_values=[],
        page=1,
        page_size=10,
    )

    assert result == ([{"id": "REG-001", "score": 2.5}], 1)
    assert collections == [
        (ontologies.annotated.ANNOTATED_DB_NAME, "annotations__main")
    ]
