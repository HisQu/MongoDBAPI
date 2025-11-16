# test_regests.py

import os
import pytest
import pytest_asyncio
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

TEST_DB_NAME = "UserData_test_regests"


@pytest_asyncio.fixture(autouse=True)
async def use_test_database():
    """
    Ensures that all tests use a separate test database, which is dropped after each test.
    """

    # Link to test database
    rg_raw.RG_RAW_DB_NAME = TEST_DB_NAME
    annotated.ANNOTATED_DB_NAME = TEST_DB_NAME

    yield

    # drop test database after test
    mongo_uri = os.getenv("MONGO_URI", "mongodb://localhost:27017")
    client = AsyncIOMotorClient(mongo_uri)
    await client.drop_database(TEST_DB_NAME)
    client.close()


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
    assert fetched.header_entities[0]["value"] == "Erhardus"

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
    assert fetched_after_update.header_entities[1]["value"] == "Naseloys"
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
