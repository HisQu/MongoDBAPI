from types import SimpleNamespace

import pytest

import MongoDBAPI.ontologies as ontologies


@pytest.mark.asyncio
async def test_get_ontologies_with_annotations_combines_scores_and_paginates(
    monkeypatch,
):
    captured = {"collections": [], "pipelines": []}
    ontology_results = [
        {"regest_id": "REG-001", "score": 6.5},
        {"regest_id": "REG-002", "score": 3.0},
        {"regest_id": "REG-003", "score": 4.0},
    ]
    annotation_results = [
        {"regest_id": "REG-001", "score": 2.5},
        {"regest_id": "REG-001", "score": 1.5},
        {"regest_id": "REG-002", "score": 5.0},
        {"regest_id": "REG-003", "score": 0.5},
    ]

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
        if collection_name == "ontology_branch":
            return DummyCollection(ontology_results)
        return DummyCollection(annotation_results)

    monkeypatch.setattr(ontologies, "get_collection", fake_get_collection)
    context = SimpleNamespace(
        ontology_collection="ontology_branch",
        annotation_collection="annotation_branch",
    )

    data, total = await ontologies.get_ontologies_with_annotations(
        context,
        {"type": "phrase", "value": "history"},
        header_annotation_labels=["person"],
        subentry_annotation_labels=["event"],
        page=2,
        page_size=1,
    )

    assert data == [{"regest_id": "REG-002", "score": 8.0}]
    assert total == 3
    assert captured["collections"] == [
        (ontologies.ONTOLOGY_DB_NAME, "ontology_branch"),
        (ontologies.annotated.ANNOTATED_DB_NAME, "annotation_branch"),
    ]
    assert captured["pipelines"][0][0]["$search"]["index"] == "ontology_search"
    assert captured["pipelines"][0][0]["$search"]["phrase"]["path"] == [
        "ontology_name",
        "explanation",
        "abox",
        "tbox",
    ]
    assert captured["pipelines"][1][0]["$search"] == {
        "index": "annotation_label_search",
        "compound": {
            "must": [
                {
                    "phrase": {
                        "query": "person",
                        "path": ["header_entities.type"],
                        "score": {"function": {"constant": 1}},
                    }
                },
                {
                    "phrase": {
                        "query": "event",
                        "path": ["subentry_entities.type"],
                        "score": {"function": {"constant": 1}},
                    }
                },
            ]
        },
    }


@pytest.mark.asyncio
async def test_get_ontologies_with_annotations_without_labels_skips_annotation_query(
    monkeypatch,
):
    class DummyCursor:
        async def to_list(self, length=None):
            return [{"regest_id": "REG-001", "score": 4.0}]

    class DummyCollection:
        async def aggregate(self, pipeline):
            return DummyCursor()

    collections = []

    async def fake_get_collection(db_name, collection_name):
        collections.append((db_name, collection_name))
        return DummyCollection()

    monkeypatch.setattr(ontologies, "get_collection", fake_get_collection)
    context = SimpleNamespace(
        ontology_collection="ontology_branch",
        annotation_collection="annotation_branch",
    )

    data, total = await ontologies.get_ontologies_with_annotations(
        context,
        {"type": "phrase", "value": "history"},
        header_annotation_labels=[],
        subentry_annotation_labels=[],
        page=1,
        page_size=10,
    )

    assert data == [{"regest_id": "REG-001", "score": 4.0}]
    assert total == 1
    assert collections == [(ontologies.ONTOLOGY_DB_NAME, "ontology_branch")]


@pytest.mark.asyncio
async def test_get_ontologies_with_annotations_empty_query_searches_only_labels(
    monkeypatch,
):
    captured = {"collections": [], "pipelines": []}

    class DummyCursor:
        async def to_list(self, length=None):
            return [
                {"regest_id": "REG-001", "score": 2.5},
                {"regest_id": "REG-002", "score": 1.5},
                {"regest_id": "REG-001", "score": 3.0},
            ]

    class DummyCollection:
        async def aggregate(self, pipeline):
            captured["pipelines"].append(pipeline)
            return DummyCursor()

    async def fake_get_collection(db_name, collection_name):
        captured["collections"].append((db_name, collection_name))
        return DummyCollection()

    monkeypatch.setattr(ontologies, "get_collection", fake_get_collection)
    context = SimpleNamespace(
        ontology_collection="ontology_branch",
        annotation_collection="annotation_branch",
    )

    data, total = await ontologies.get_ontologies_with_annotations(
        context,
        {},
        header_annotation_labels=["person"],
        subentry_annotation_labels=[],
        page=1,
        page_size=10,
        scoring_option="constant",
    )

    assert data == [
        {"regest_id": "REG-001", "score": 3.0},
        {"regest_id": "REG-002", "score": 1.5},
    ]
    assert total == 2
    assert captured["collections"] == [
        (ontologies.annotated.ANNOTATED_DB_NAME, "annotation_branch")
    ]
    assert len(captured["pipelines"]) == 1
    assert (
        captured["pipelines"][0][0]["$search"]["index"]
        == "annotation_label_search"
    )
