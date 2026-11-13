import os
import pytest
import pytest_asyncio
from types import SimpleNamespace
from datetime import datetime, timezone

from motor.motor_asyncio import AsyncIOMotorClient

import MongoDBAPI.RG_raw as rg_raw
import MongoDBAPI.annotated as annotated
from MongoDBAPI.RG_raw import RegestRawCreate, get_regest_raw_by_regest_id, add_regest_raw
from MongoDBAPI.annotated import (
    AnnotatedRegestCreate,
    add_annotated_regest,
    get_annotated_regests_by_regest_id,
    get_annotated_regest_by_id_and_version,
    update_annotated_regest,
)

import MongoDBAPI.ontologies as ontologies
from MongoDBAPI.ontologies import (
    OntologyCreate,
    add_ontology,
    get_ontology_by_regest_id,
    get_ontology_by_id_and_version,
    update_ontology,
)

TEST_DB_NAME = "UserData_test_regests"


def test_query_to_mongodb_phrase():
    ast = {"type": "phrase", "value": "friedrich"}

    assert rg_raw.query_to_mongodb(ast) == {
        "phrase": {
            "query": "friedrich",
            "path": ["header", "subentries"],
        }
    }


def test_query_to_mongodb_phrase_constant_scoring():
    ast = {"type": "phrase", "value": "friedrich"}

    assert rg_raw.query_to_mongodb(ast, scoring_option="constant") == {
        "phrase": {
            "query": "friedrich",
            "path": ["header", "subentries"],
            "score": {"constant": {"value": 1}},
        }
    }


def test_query_to_mongodb_phrase_omits_nonconstant_scoring():
    ast = {"type": "phrase", "value": "friedrich"}

    assert "score" not in rg_raw.query_to_mongodb(
        ast, scoring_option="boost"
    )["phrase"]


def test_query_to_mongodb_text_uses_partial_search_paths():
    ast = {"type": "text", "value": "fried"}

    assert rg_raw.query_to_mongodb(ast) == {
        "text": {
            "query": "fried",
            "path": ["header", "subentries"],
        }
    }


def test_query_to_mongodb_text_converts_custom_paths_and_scores():
    ast = {"type": "text", "value": "fried"}

    assert rg_raw.query_to_mongodb(
        ast, path=["header_entities.type"], scoring_option="constant"
    ) == {
        "phrase": {
            "query": "fried",
            "path": [{"value": "header_entities.type", "multi": "exact"}],
            "slop": 0,
            "score": {"constant": {"value": 1}},
        }
    }


def test_query_to_mongodb_text_is_exact_when_path_is_explicit():
    ast = {"type": "text", "value": "fried"}

    assert rg_raw.query_to_mongodb(
        ast, path=["header", "subentries"]
    ) == {
        "phrase": {
            "query": "fried",
            "path": [
                {"value": "header", "multi": "exact"},
                {"value": "subentries", "multi": "exact"},
            ],
            "slop": 0,
        }
    }


def test_query_to_mongodb_fuzzy_and_compound():
    ast = {
        "type": "and",
        "children": [
            {"type": "phrase", "value": "erhard"},
            {
                "type": "or",
                "children": [
                    {"type": "phrase", "value": "ulm"},
                    {"type": "fuzzy", "value": "wien", "distance": 1},
                ],
            },
        ],
    }

    result = rg_raw.query_to_mongodb(ast)

    assert result == {
        "compound": {
            "must": [
                {
                    "phrase": {
                        "query": "erhard",
                        "path": ["header", "subentries"],
                    }
                },
                {
                    "compound": {
                        "should": [
                            {
                                "phrase": {
                                    "query": "ulm",
                                    "path": ["header", "subentries"],
                                }
                            },
                            {
                                "text": {
                                    "query": "wien",
                                    "path": ["header", "subentries"],
                                    "fuzzy": {"maxEdits": 1},
                                }
                            },
                        ],
                        "minimumShouldMatch": 1,
                    }
                },
            ]
        }
    }


@pytest.mark.asyncio
async def test_count_regests_by_fulltext_empty_query_returns_none():
    assert (
        await rg_raw.count_regests_by_fulltext(
            SimpleNamespace(), {}, "raw"
        )
        is None
    )


@pytest.mark.asyncio
async def test_count_regests_by_fulltext_returns_total_matches(monkeypatch):
    captured = {}

    class DummyCursor:
        async def to_list(self, length=None):
            return [{"total": 7}]

    class DummyCollection:
        async def aggregate(self, pipeline):
            captured["pipeline"] = pipeline
            return DummyCursor()

    async def fake_get_collection(db_name, collection_name):
        return DummyCollection()

    monkeypatch.setattr(rg_raw, "get_collection", fake_get_collection)
    result = await rg_raw.count_regests_by_fulltext(
        SimpleNamespace(),
        {"type": "text", "value": "friedrich"},
        "raw",
    )

    assert result == 7
    assert captured["pipeline"] == [
        {
            "$search": {
                "index": "regest_raw_search",
                "text": {
                    "query": "friedrich",
                    "path": ["header", "subentries"],
                },
            }
        },
        {"$count": "total"},
    ]


@pytest.mark.asyncio
async def test_get_regests_by_fulltext_returns_matches_and_score(monkeypatch):
    captured = {}

    class DummyCursor:
        async def to_list(self, length=None):
            return [
                {"id": "TST-001", "score": 10.8},
                {"id": "TST-002", "score": 7.6},
            ]

    class DummyCollection:
        async def aggregate(self, pipeline):
            captured["pipeline"] = pipeline
            return DummyCursor()

    async def fake_get_collection(db_name, collection_name):
        return DummyCollection()

    monkeypatch.setattr(rg_raw, "get_collection", fake_get_collection)
    result = await rg_raw.get_regests_by_fulltext(
        {"type": "text", "value": "friedrich"},
        page=2,
        page_size=10,
        scoring_option=None,
    )

    assert result == [
        {"id": "TST-001", "score": 10.8},
        {"id": "TST-002", "score": 7.6},
    ]
    assert captured["pipeline"] == [
        {
            "$search": {
                "index": "regest_raw_search",
                "text": {
                    "query": "friedrich",
                    "path": ["header", "subentries"],
                },
            }
        },
        {
            "$project": {
                "_id": 0,
                "id": 1,
                "score": {"$meta": "searchScore"},
            }
        },
        {"$skip": 10},
        {"$limit": 10},
    ]


@pytest.mark.asyncio
async def test_get_regests_by_fulltext_empty_query_returns_none(monkeypatch):
    async def fail_if_called(*args, **kwargs):
        pytest.fail("Database should not be accessed for an empty query")

    monkeypatch.setattr(rg_raw, "get_collection", fail_if_called)

    result = await rg_raw.get_regests_by_fulltext({}, page=1, page_size=10)

    assert result is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("page", "page_size"),
    [(0, 10), (-1, 10), (1, 0), (1, -1)],
)
async def test_get_regests_by_fulltext_invalid_pagination_returns_none(
    monkeypatch, page, page_size
):
    async def fail_if_called(*args, **kwargs):
        pytest.fail("Database should not be accessed with invalid pagination")

    monkeypatch.setattr(rg_raw, "get_collection", fail_if_called)

    result = await rg_raw.get_regests_by_fulltext(
        {"type": "phrase", "value": "friedrich"},
        page=page,
        page_size=page_size,
    )

    assert result is None


@pytest.mark.asyncio
async def test_get_regests_by_fulltext_no_matches_returns_none(monkeypatch):
    class DummyCursor:
        async def to_list(self, length=None):
            return []

    class DummyCollection:
        async def aggregate(self, pipeline):
            return DummyCursor()

    async def fake_get_collection(db_name, collection_name):
        return DummyCollection()

    monkeypatch.setattr(rg_raw, "get_collection", fake_get_collection)
    monkeypatch.setattr(
        rg_raw,
        "query_to_mongodb",
        lambda query: {
            "phrase": {"query": query["value"], "path": ["header", "subentries"]}
        },
    )

    result = await rg_raw.get_regests_by_fulltext(
        {"type": "phrase", "value": "not-found"},
        page=1,
        page_size=10,
    )

    assert result is None


@pytest.mark.asyncio
async def test_get_regests_by_fulltext_aggregate_error_returns_none(monkeypatch):
    class DummyCollection:
        async def aggregate(self, pipeline):
            raise RuntimeError("Atlas Search unavailable")

    async def fake_get_collection(db_name, collection_name):
        return DummyCollection()

    monkeypatch.setattr(rg_raw, "get_collection", fake_get_collection)
    monkeypatch.setattr(
        rg_raw,
        "query_to_mongodb",
        lambda query: {
            "phrase": {"query": query["value"], "path": ["header", "subentries"]}
        },
    )

    result = await rg_raw.get_regests_by_fulltext(
        {"type": "phrase", "value": "friedrich"},
        page=1,
        page_size=10,
    )

    assert result is None


@pytest_asyncio.fixture(autouse=True)
async def use_test_database(monkeypatch):
    """
    Ensures that all tests use a separate test database, which is dropped after each test.
    """
    # Link to test database
    rg_raw.RG_RAW_DB_NAME = TEST_DB_NAME
    annotated.ANNOTATED_DB_NAME = TEST_DB_NAME
    ontologies.ONTOLOGY_DB_NAME = TEST_DB_NAME

    yield

    # drop test database after test
    mongo_uri = os.getenv("MONGO_URI", "mongodb://localhost:27017")
    client = AsyncIOMotorClient(mongo_uri)
    db = client[TEST_DB_NAME]
    for name in await db.list_collection_names():
        await db.drop_collection(name)

    client.close()


@pytest_asyncio.fixture
async def mock_ontology_dependencies(monkeypatch):
    """
    Mocks flask dependencies for ontologies so we dont need real users in tests.
    """

    async def fake_get_user_by_id(user_id: str):
        return {"_id": user_id, "name": "Test User"}

    async def fake_add_created_ontology_link(user_id: str, ontology_id: str):
        # noop
        return True

    monkeypatch.setattr(ontologies.flask_mongo, "get_user_by_id", fake_get_user_by_id)
    monkeypatch.setattr(
        ontologies.flask_mongo,
        "add_created_ontology_link",
        fake_add_created_ontology_link,
    )

    yield



# RG_raw tests
# ---------------------------------------------------------

@pytest.mark.asyncio
async def test_add_and_get_regest_raw():
    """
    Creates a raw regest and retrieves it by regest_id.
    """
    regest_id = "TST00001"
    regest = RegestRawCreate(
        id=regest_id,
        header="Testheader",
        subentries=["Subentry 1", "Subentry 2"],
        resolved_header=None,
        resolved_subentries=None,
    )

    inserted_id = await add_regest_raw(regest)
    assert inserted_id is not None

    fetched = await get_regest_raw_by_regest_id(regest_id)
    assert fetched is not None
    assert fetched.id == regest_id
    assert fetched.header == "Testheader"
    assert fetched.subentries == ["Subentry 1", "Subentry 2"]
    assert isinstance(fetched.created_at, datetime)


# Annotated tests
# ---------------------------------------------------------

@pytest.mark.asyncio
async def test_add_annotated_regest_and_get_all_versions_for_regest():
    """
    Creates a raw regest and adds two annotated versions. Then retrieves all
    annotated regests for that regest_id and checks both versions are present.
    """
    regest_id = "TST_ANN_01"

    # create raw regest first
    raw_regest = RegestRawCreate(
        id=regest_id,
        header="Regest für Annotationen",
        subentries=["Subentry A"],
    )
    await add_regest_raw(raw_regest)

    # create two versions
    ann_v1 = AnnotatedRegestCreate(
        version="0.1.0",
        regest_id=regest_id,
        header_entities=[{"type": "Vorname", "value": "Erhardus"}],
        subentry_entities=[],
        ontology=None,
        annotator_id=None,
        competency_questions=[],
    )
    id_v1 = await add_annotated_regest(ann_v1)
    assert id_v1 is not None

    ann_v2 = AnnotatedRegestCreate(
        version="0.2.0",
        regest_id=regest_id,
        header_entities=[{"type": "Vorname", "value": "Erhardus"}, {"type": "Namenszusatz", "value": "Naseloys"}],
        subentry_entities=[
            {"type": "Datum", "value": "18 mart. 1413", "subentry_index": 0}
        ],
        ontology=None,
        annotator_id=None,
        competency_questions=["Ist das Datum vollständig?"],
    )
    id_v2 = await add_annotated_regest(ann_v2)
    assert id_v2 is not None

    # fetch all annotated regests for that regest_id (expected: 2)
    all_for_regest = await get_annotated_regests_by_regest_id(regest_id)

    assert len(all_for_regest) == 2
    versions = sorted(a.version for a in all_for_regest)
    assert versions == ["0.1.0", "0.2.0"]


@pytest.mark.asyncio
async def test_get_annotated_regest_by_regest_id_and_version_and_update():
    """
    Uses an existing regest_id and version to fetch a specific annotated regest.
    Then updates some fields and verifies the update.
    """
    regest_id = "TST_ANN_02"

    raw_regest = RegestRawCreate(
        id=regest_id,
        header="Regest für gezielte Version",
        subentries=["Subentry X"],
    )
    await add_regest_raw(raw_regest)

    version = "0.1.0"
    ann = AnnotatedRegestCreate(
        version=version,
        regest_id=regest_id,
        header_entities=[{"type": "Vorname", "value": "Erhardus"}],
        subentry_entities=[
            {"type": "Datum", "value": "18 mart. 1413", "subentry_index": 0}
        ],
        ontology=None,
        annotator_id=None,
        competency_questions=[],
    )
    await add_annotated_regest(ann)

    # fetch by regest_id and version
    fetched = await get_annotated_regest_by_id_and_version(regest_id, version)
    assert fetched is not None
    assert fetched.regest_id == regest_id
    assert fetched.version == version
    assert len(fetched.header_entities) == 1
    assert fetched.header_entities[0].value == "Erhardus"

    # update some properties
    new_header_entities = [
        {"type": "Vorname", "value": "Erhardus"},
        {"type": "Namenszusatz", "value": "Naseloys"},
    ]
    new_questions = ["Frage 1", "Frage 2"]

    updated_ok = await update_annotated_regest(
        regest_id,
        version,
        {
            "header_entities": new_header_entities,
            "competency_questions": new_questions,
        },
    )
    assert updated_ok is True

    # after update, fetch again and verify changes
    fetched_after_update = await get_annotated_regest_by_id_and_version(regest_id, version)
    assert fetched_after_update is not None
    assert len(fetched_after_update.header_entities) == 2
    assert fetched_after_update.header_entities[1].value == "Naseloys"
    assert fetched_after_update.competency_questions == new_questions


@pytest.mark.asyncio
async def test_add_annotated_regest_prevents_duplicate_version_for_same_regest():
    """
    Verfiy error is raised when trying to add an annotated regest
    with a (regest_id, version) combination that already exists.
    """
    regest_id = "TST_ANN_DUP"
    version = "0.1.0"

    raw_regest = RegestRawCreate(
        id=regest_id,
        header="Regest für Duplicate-Test",
        subentries=["Subentry D"],
    )
    await add_regest_raw(raw_regest)

    base_ann = AnnotatedRegestCreate(
        version=version,
        regest_id=regest_id,
        header_entities=[],
        subentry_entities=[],
        ontology=None,
        annotator_id=None,
        competency_questions=[],
    )

    # first create is ok
    first_id = await add_annotated_regest(base_ann)
    assert first_id is not None

    # second create with same (regest_id, version) should raise ValueError
    with pytest.raises(ValueError):
        await add_annotated_regest(base_ann)


# Ontologies test
# ---------------------------------------------------------

@pytest.mark.asyncio
async def test_add_ontology_and_get_all_versions_for_regest(mock_ontology_dependencies):
    """
    Creates a raw regest, then two ontology snippets with different versions
    and checks if get_ontology_by_regest_id returns both.
    """
    regest_id = "TST_ONT_01"

    raw_regest = RegestRawCreate(
        id=regest_id,
        header="Regest für Ontologie-Tests",
        subentries=["Subentry ONT A"],
    )
    await add_regest_raw(raw_regest)

    creator_id = "test_creator_1"

    ont_v1 = OntologyCreate(
        regest_id=regest_id,
        ontology_name="Ontology v1",
        explanation="Erste Version",
        abox="ABox v1",
        tbox="TBox v1",
        creator_id=creator_id,
        version="1.0.0",
        annotations=[],
    )
    id_v1 = await add_ontology(ont_v1)
    assert id_v1 is not None

    ont_v2 = OntologyCreate(
        regest_id=regest_id,
        ontology_name="Ontology v2",
        explanation="Zweite Version",
        abox="ABox v2",
        tbox="TBox v2",
        creator_id=creator_id,
        version="1.1.0",
        annotations=[
            {"annotations_collection_id": "68694b7b5d7df43313a44bfd"},
        ],
    )
    id_v2 = await add_ontology(ont_v2)
    assert id_v2 is not None

    all_for_regest = await get_ontology_by_regest_id(regest_id)
    assert len(all_for_regest) == 2
    versions = sorted(o.version for o in all_for_regest)
    assert versions == ["1.0.0", "1.1.0"]


@pytest.mark.asyncio
async def test_get_ontology_by_regest_id_and_version_and_update(mock_ontology_dependencies):
    """
    Creates an ontology for (regest_id, version), fetches it specifically
    via get_ontology and then updates it with update_ontology.
    """
    regest_id = "TST_ONT_02"
    version = "2.0.0"

    raw_regest = RegestRawCreate(
        id=regest_id,
        header="Regest für gezielte Ontologie-Version",
        subentries=["Subentry ONT X"],
    )
    await add_regest_raw(raw_regest)

    creator_id = "test_creator_2"

    ont = OntologyCreate(
        regest_id=regest_id,
        ontology_name="Ontology v2.0.0",
        explanation="Initiale Erklärung",
        abox={"abox": "content_v2"},
        tbox={"tbox": "content_v2"},
        creator_id=creator_id,
        version=version,
        annotations=[],
    )
    await add_ontology(ont)

    # fetch per (regest_id, version)
    fetched = await get_ontology_by_id_and_version(regest_id, version)
    assert fetched is not None
    assert fetched.regest_id == regest_id
    assert fetched.version == version
    assert fetched.ontology_name == "Ontology v2.0.0"
    assert fetched.explanation == "Initiale Erklärung"

    # update some fields
    new_explanation = "Geänderte Erklärung"
    new_annotations = [
        {"annotations_collection_id": "AAA111"},
        {"annotations_collection_id": "BBB222"},
    ]

    updated_ok = await update_ontology(
        regest_id,
        version,
        {
            "explanation": new_explanation,
            "annotations": new_annotations,
        },
    )
    assert updated_ok is True

    # fetch again to verify changes
    fetched_after_update = await get_ontology_by_id_and_version(regest_id, version)
    assert fetched_after_update is not None
    assert fetched_after_update.explanation == new_explanation
    assert len(fetched_after_update.annotations) == 2
    assert fetched_after_update.annotations[0].annotations_collection_id == "AAA111"


@pytest.mark.asyncio
async def test_add_ontology_prevents_duplicate_version_for_same_regest(
    mock_ontology_dependencies,
):
    """
    Check if add_ontology prevents adding a second ontology
    with the same (regest_id, version) by raising an error (ValueError).
    """
    regest_id = "TST_ONT_DUP"
    version = "3.0.0"

    raw_regest = RegestRawCreate(
        id=regest_id,
        header="Regest für Ontologie-Duplicate-Test",
        subentries=["Subentry ONT D"],
    )
    await add_regest_raw(raw_regest)

    creator_id = "test_creator_3"

    base_ont = OntologyCreate(
        regest_id=regest_id,
        ontology_name="Ontology Duplicate",
        explanation="Duplicate-Test",
        abox="ABox dup",
        tbox="TBox dup",
        creator_id=creator_id,
        version=version,
        annotations=[],
    )

    # firs create is ok
    first_id = await add_ontology(base_ont)
    assert first_id is not None

    # second create with same (regest_id, version) should raise ValueError
    with pytest.raises(ValueError):
        await add_ontology(base_ont)
