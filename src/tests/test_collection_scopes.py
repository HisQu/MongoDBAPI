from copy import deepcopy

import pytest
from bson import ObjectId

from MongoDBAPI import annotated, collection_scopes, ontologies
from MongoDBAPI.annotated import AnnotatedRegestCreate
from MongoDBAPI.ontologies import OntologyCreate


class InsertResult:
    def __init__(self, inserted_id):
        self.inserted_id = inserted_id


class UpdateResult:
    def __init__(self, matched_count, modified_count):
        self.matched_count = matched_count
        self.modified_count = modified_count


class DeleteResult:
    def __init__(self, deleted_count):
        self.deleted_count = deleted_count


class AsyncCursor:
    def __init__(self, docs):
        self.docs = iter(docs)

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return next(self.docs)
        except StopIteration:
            raise StopAsyncIteration


class FakeCollection:
    def __init__(self, name):
        self.name = name
        self.docs = []
        self.indexes = []

    async def insert_one(self, doc):
        stored = deepcopy(doc)
        stored.setdefault("_id", ObjectId())
        self.docs.append(stored)
        return InsertResult(stored["_id"])

    async def find_one(self, query):
        for doc in self.docs:
            if self._matches(doc, query):
                return deepcopy(doc)
        return None

    def find(self, query, projection=None):
        docs = []
        for doc in self.docs:
            if self._matches(doc, query):
                result = deepcopy(doc)
                if projection:
                    result = {
                        key: value
                        for key, value in result.items()
                        if projection.get(key) == 1
                    }
                docs.append(result)
        return AsyncCursor(docs)

    async def update_one(self, query, update_doc):
        for doc in self.docs:
            if self._matches(doc, query):
                for key, value in update_doc.get("$set", {}).items():
                    doc[key] = deepcopy(value)
                return UpdateResult(1, 1)
        return UpdateResult(0, 0)

    async def delete_one(self, query):
        for index, doc in enumerate(self.docs):
            if self._matches(doc, query):
                self.docs.pop(index)
                return DeleteResult(1)
        return DeleteResult(0)

    async def create_index(self, keys, unique=False):
        self.indexes.append((tuple(keys), unique))
        return "_".join(f"{key}_{direction}" for key, direction in keys)

    def _matches(self, doc, query):
        return all(doc.get(key) == value for key, value in query.items())


@pytest.fixture
def fake_mongo(monkeypatch):
    collections = {}
    calls = []

    async def fake_get_collection(db_name, collection_name):
        calls.append((db_name, collection_name))
        return collections.setdefault(collection_name, FakeCollection(collection_name))

    async def fake_regest_exists(regest_id):
        return {"id": regest_id}

    async def fake_user_exists(user_id):
        return {"_id": user_id}

    async def fake_add_user_link(user_id, linked_id):
        return True

    monkeypatch.setattr(annotated, "get_collection", fake_get_collection)
    monkeypatch.setattr(ontologies, "get_collection", fake_get_collection)
    monkeypatch.setattr(collection_scopes, "get_collection", fake_get_collection)
    monkeypatch.setattr(
        annotated.rg_raw, "get_regest_raw_by_regest_id", fake_regest_exists
    )
    monkeypatch.setattr(
        ontologies.rg_raw, "get_regest_raw_by_regest_id", fake_regest_exists
    )
    monkeypatch.setattr(annotated.flask_mongo, "get_user_by_id", fake_user_exists)
    monkeypatch.setattr(
        annotated.flask_mongo, "add_created_annotation_link", fake_add_user_link
    )
    monkeypatch.setattr(ontologies.flask_mongo, "get_user_by_id", fake_user_exists)
    monkeypatch.setattr(
        ontologies.flask_mongo, "add_created_ontology_link", fake_add_user_link
    )
    monkeypatch.setattr(annotated, "ANNOTATED_DB_NAME", "test_db")
    monkeypatch.setattr(ontologies, "ONTOLOGY_DB_NAME", "test_db")

    return collections, calls


def annotation(regest_id="REG001", version="1.0", ontology_id=None):
    ontology = None
    if ontology_id:
        ontology = {"ontology_collection_id": ontology_id}
    return AnnotatedRegestCreate(
        regest_id=regest_id,
        version=version,
        header_entities=[],
        subentry_entities=[],
        ontology=ontology,
        annotator_id=None,
        competency_questions=[],
    )


def ontology(regest_id="REG001", version="1.0", annotation_id=None):
    annotations = []
    if annotation_id:
        annotations = [{"annotations_collection_id": annotation_id}]
    return OntologyCreate(
        regest_id=regest_id,
        ontology_name="Ontology",
        explanation="Explanation",
        abox={},
        tbox={},
        creator_id=str(ObjectId()),
        version=version,
        annotations=annotations,
    )


@pytest.mark.asyncio
async def test_annotation_dependency_create_update_and_read(fake_mongo):
    annotation_id = await annotated.add_annotated_regest(
        AnnotatedRegestCreate(
            regest_id="REG_DEP_ANN",
            version="1.0",
            header_entities=[],
            subentry_entities=[],
            dependency={
                "ner_commit": "997f355358ea2d4741018621e881139612d9627a",
                "gta_commit": "5f66ad4d153581e10b969f4c5f421c3a4bc675ce",
            },
            annotator_id=None,
            competency_questions=[],
        )
    )

    fetched_by_id = await annotated.get_annotated_regest_by_mongo_id(annotation_id)
    fetched_by_version = await annotated.get_annotated_regest_by_id_and_version(
        "REG_DEP_ANN", "1.0"
    )
    fetched_by_regest = await annotated.get_annotated_regests_by_regest_id(
        "REG_DEP_ANN"
    )

    assert fetched_by_id.dependency.ner_commit == (
        "997f355358ea2d4741018621e881139612d9627a"
    )
    assert fetched_by_id.dependency.opa_commit is None
    assert fetched_by_id.dependency.gta_commit == (
        "5f66ad4d153581e10b969f4c5f421c3a4bc675ce"
    )
    assert fetched_by_version.dependency.ner_commit == (
        "997f355358ea2d4741018621e881139612d9627a"
    )
    assert fetched_by_regest[0].dependency.ner_commit == (
        "997f355358ea2d4741018621e881139612d9627a"
    )

    updated = await annotated.update_annotated_regest(
        "REG_DEP_ANN",
        "1.0",
        {"dependency": {"opa_commit": "15b99c22fdf577424960729a5c32cc461a345a65"}},
    )
    fetched_after_update = await annotated.get_annotated_regest_by_id_and_version(
        "REG_DEP_ANN", "1.0"
    )

    assert updated is True
    assert fetched_after_update.dependency.ner_commit is None
    assert fetched_after_update.dependency.opa_commit == (
        "15b99c22fdf577424960729a5c32cc461a345a65"
    )


@pytest.mark.asyncio
async def test_ontology_dependency_create_update_and_read(fake_mongo):
    ontology_id = await ontologies.add_ontology(
        OntologyCreate(
            regest_id="REG_DEP_ONT",
            ontology_name="Ontology",
            explanation="Explanation",
            abox={},
            tbox={},
            creator_id=str(ObjectId()),
            version="1.0",
            annotations=[],
            dependency={
                "ner_commit": "997f355358ea2d4741018621e881139612d9627a",
                "opa_commit": "15b99c22fdf577424960729a5c32cc461a345a65",
                "gta_commit": "5f66ad4d153581e10b969f4c5f421c3a4bc675ce",
                "haiu_commit": "5d26a54048833c5c3c75023ad9178d6b751d573d",
            },
        )
    )

    fetched_by_id = await ontologies.get_ontology_by_mongo_id(ontology_id)
    fetched_by_version = await ontologies.get_ontology_by_id_and_version(
        "REG_DEP_ONT", "1.0"
    )
    fetched_by_regest = await ontologies.get_ontology_by_regest_id("REG_DEP_ONT")

    assert fetched_by_id.dependency.ner_commit == (
        "997f355358ea2d4741018621e881139612d9627a"
    )
    assert fetched_by_id.dependency.opa_commit == (
        "15b99c22fdf577424960729a5c32cc461a345a65"
    )
    assert fetched_by_id.dependency.gta_commit == (
        "5f66ad4d153581e10b969f4c5f421c3a4bc675ce"
    )
    assert fetched_by_id.dependency.haiu_commit == (
        "5d26a54048833c5c3c75023ad9178d6b751d573d"
    )
    assert fetched_by_version.dependency.ner_commit == (
        "997f355358ea2d4741018621e881139612d9627a"
    )
    assert fetched_by_regest[0].dependency.opa_commit == (
        "15b99c22fdf577424960729a5c32cc461a345a65"
    )

    updated = await ontologies.update_ontology(
        "REG_DEP_ONT",
        "1.0",
        {"dependency": {"ner_commit": "updated-ner-commit"}},
    )
    fetched_after_update = await ontologies.get_ontology_by_id_and_version(
        "REG_DEP_ONT", "1.0"
    )

    assert updated is True
    assert fetched_after_update.dependency.ner_commit == "updated-ner-commit"
    assert fetched_after_update.dependency.opa_commit is None


@pytest.mark.asyncio
async def test_reads_documents_without_dependency(fake_mongo):
    annotation_id = await annotated.add_annotated_regest(
        annotation(regest_id="REG_NO_DEP_ANN", version="1.0")
    )
    ontology_id = await ontologies.add_ontology(
        ontology(regest_id="REG_NO_DEP_ONT", version="1.0")
    )

    fetched_annotation_by_id = await annotated.get_annotated_regest_by_mongo_id(
        annotation_id
    )
    fetched_annotation_by_version = (
        await annotated.get_annotated_regest_by_id_and_version("REG_NO_DEP_ANN", "1.0")
    )
    fetched_ontology_by_id = await ontologies.get_ontology_by_mongo_id(ontology_id)
    fetched_ontology_by_version = await ontologies.get_ontology_by_id_and_version(
        "REG_NO_DEP_ONT", "1.0"
    )

    assert fetched_annotation_by_id.dependency is None
    assert fetched_annotation_by_version.dependency is None
    assert fetched_ontology_by_id.dependency is None
    assert fetched_ontology_by_version.dependency is None


@pytest.mark.asyncio
async def test_default_functions_use_default_collection_names(fake_mongo, monkeypatch):
    collections, _ = fake_mongo
    monkeypatch.setattr(annotated, "ANNOTATED_COLLECTION_NAME", "legacy_annotations")
    monkeypatch.setattr(ontologies, "ONTOLOGY_COLLECTION_NAME", "legacy_ontologies")

    annotation_id = await annotated.add_annotated_regest(annotation())
    ontology_id = await ontologies.add_ontology(ontology(version="2.0"))

    assert annotation_id is not None
    assert ontology_id is not None
    assert len(collections["legacy_annotations"].docs) == 1
    assert len(collections["legacy_ontologies"].docs) == 1


def test_scoped_collection_naming():
    scope = collection_scopes.build_annotation_ontology_scope(
        branch_slug="charters_2026",
        annotation_base_collection="annotations",
        ontology_base_collection="ontologies",
    )

    assert scope.annotation_collection_name == "annotations__charters_2026"
    assert scope.ontology_collection_name == "ontologies__charters_2026"
    assert (
        collection_scopes.collection_name_for_branch("base", "a-1_b") == "base__a-1_b"
    )

    with pytest.raises(ValueError):
        collection_scopes.validate_branch_slug("BadSlug")


@pytest.mark.asyncio
async def test_scoped_annotation_crud_writes_to_branch_collection(fake_mongo):
    collections, _ = fake_mongo
    repo = collection_scopes.create_annotation_ontology_repository(
        collection_scopes.build_annotation_ontology_scope(branch_slug="branch_a")
    )

    annotation_id = await repo.annotations.add_annotated_regest(annotation())
    fetched = await repo.annotations.get_by_regest_id_and_version("REG001", "1.0")
    updated = await repo.annotations.update(
        "REG001", "1.0", {"header_entities": [{"type": "Person", "value": "A"}]}
    )
    deleted = await repo.annotations.delete_by_mongo_id(annotation_id)

    assert fetched is not None
    assert updated is True
    assert deleted is True
    assert len(collections["annotations__branch_a"].docs) == 0
    assert "annotations" not in collections


@pytest.mark.asyncio
async def test_scoped_ontology_crud_writes_to_branch_collection(fake_mongo):
    collections, _ = fake_mongo
    repo = collection_scopes.create_annotation_ontology_repository(
        collection_scopes.build_annotation_ontology_scope(branch_slug="branch_b")
    )

    ontology_id = await repo.ontologies.add_ontology(ontology())
    fetched = await repo.ontologies.get_by_regest_id_and_version("REG001", "1.0")
    updated = await repo.ontologies.update("REG001", "1.0", {"explanation": "Updated"})
    deleted = await repo.ontologies.delete(ontology_id)

    assert fetched is not None
    assert updated is True
    assert deleted is True
    assert len(collections["ontologies__branch_b"].docs) == 0
    assert "ontologies" not in collections


@pytest.mark.asyncio
async def test_same_regest_and_version_can_exist_in_different_scopes(fake_mongo):
    collections, _ = fake_mongo
    repo_a = collection_scopes.create_annotation_ontology_repository(
        collection_scopes.build_annotation_ontology_scope(branch_slug="branch_a")
    )
    repo_b = collection_scopes.create_annotation_ontology_repository(
        collection_scopes.build_annotation_ontology_scope(branch_slug="branch_b")
    )

    id_a = await repo_a.annotations.add_annotated_regest(annotation())
    id_b = await repo_b.annotations.add_annotated_regest(annotation())

    assert id_a is not None
    assert id_b is not None
    assert len(collections["annotations__branch_a"].docs) == 1
    assert len(collections["annotations__branch_b"].docs) == 1


@pytest.mark.asyncio
async def test_index_creation_on_scoped_collections(fake_mongo):
    collections, _ = fake_mongo
    scope = collection_scopes.build_annotation_ontology_scope(branch_slug="branch_idx")
    repo = collection_scopes.create_annotation_ontology_repository(scope)

    await repo.ensure_indexes()

    assert (
        (("regest_id", 1), ("version", 1)),
        True,
    ) in collections["annotations__branch_idx"].indexes
    assert (
        (("ontology.ontology_collection_id", 1),),
        False,
    ) in collections["annotations__branch_idx"].indexes
    assert (
        (("regest_id", 1), ("version", 1)),
        True,
    ) in collections["ontologies__branch_idx"].indexes
    assert (
        (("annotations.annotations_collection_id", 1),),
        False,
    ) in collections["ontologies__branch_idx"].indexes


@pytest.mark.asyncio
async def test_scoped_annotation_ontology_linking(fake_mongo):
    repo = collection_scopes.create_annotation_ontology_repository(
        collection_scopes.build_annotation_ontology_scope(branch_slug="branch_links")
    )

    annotation_id = await repo.annotations.add_annotated_regest(
        annotation(regest_id="REG_LINK_ANN", version="1.0")
    )
    ontology_id = await repo.ontologies.add_ontology(
        ontology(regest_id="REG_LINK_ONT", version="1.0", annotation_id=annotation_id)
    )
    linked_annotation_id = await repo.annotations.add_annotated_regest(
        annotation(regest_id="REG_LINK_ANN_2", version="1.0", ontology_id=ontology_id)
    )

    fetched_ontology = await repo.ontologies.get_by_mongo_id(ontology_id)
    fetched_annotation = await repo.annotations.get_by_mongo_id(linked_annotation_id)

    assert fetched_ontology.annotations[0].annotations_collection_id == annotation_id
    assert fetched_annotation.ontology.ontology_collection_id == ontology_id
