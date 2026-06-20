import re
from dataclasses import dataclass
from typing import Optional

from .database_connector import get_collection
from . import annotated, ontologies

BRANCH_SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


@dataclass(frozen=True)
class AnnotationOntologyScope:
    """Physical MongoDB collections used by one runtime annotation/ontology scope."""

    db_name: str
    annotation_collection_name: str
    ontology_collection_name: str
    branch_slug: str


@dataclass(frozen=True)
class AnnotationOntologyRepository:
    """Scoped repository facade for branch-specific annotation and ontology data."""

    scope: AnnotationOntologyScope
    annotations: "ScopedAnnotationRepository"
    ontologies: "ScopedOntologyRepository"

    async def ensure_indexes(self) -> None:
        """Create indexes for both scoped physical collections."""
        await ensure_branch_collections(self.scope)


@dataclass(frozen=True)
class ScopedAnnotationRepository:
    """Annotation CRUD bound to one physical annotation collection."""

    scope: AnnotationOntologyScope

    async def add_annotated_regest(
        self, annotation_data: annotated.AnnotatedRegestCreate
    ) -> Optional[str]:
        return await annotated.add_annotated_regest(
            annotation_data,
            collection_name=self.scope.annotation_collection_name,
            ontology_collection_name=self.scope.ontology_collection_name,
            db_name=self.scope.db_name,
        )

    async def add(
        self, annotation_data: annotated.AnnotatedRegestCreate
    ) -> Optional[str]:
        return await self.add_annotated_regest(annotation_data)

    async def get_by_mongo_id(
        self, mongo_id: str
    ) -> Optional[annotated.AnnotatedRegestInDB]:
        return await annotated.get_annotated_regest_by_mongo_id(
            mongo_id,
            collection_name=self.scope.annotation_collection_name,
            db_name=self.scope.db_name,
        )

    async def get_by_regest_id_and_version(
        self, regest_id: str, version: str
    ) -> Optional[annotated.AnnotatedRegestInDB]:
        return await annotated.get_annotated_regest_by_id_and_version(
            regest_id,
            version,
            collection_name=self.scope.annotation_collection_name,
            db_name=self.scope.db_name,
        )

    async def get_by_regest_id(
        self, regest_id: str
    ) -> list[annotated.AnnotatedRegestInDB]:
        return await annotated.get_annotated_regests_by_regest_id(
            regest_id,
            collection_name=self.scope.annotation_collection_name,
            db_name=self.scope.db_name,
        )

    async def update(self, regest_id: str, version: str, updates: dict) -> bool:
        return await annotated.update_annotated_regest(
            regest_id,
            version,
            updates,
            collection_name=self.scope.annotation_collection_name,
            ontology_collection_name=self.scope.ontology_collection_name,
            db_name=self.scope.db_name,
        )

    async def delete(self, regest_id: str, version: str) -> bool:
        return await annotated.delete_annotated_regest(
            regest_id,
            version,
            collection_name=self.scope.annotation_collection_name,
            db_name=self.scope.db_name,
        )

    async def delete_by_mongo_id(self, mongo_id: str) -> bool:
        return await annotated.delete_annotated_regest_by_mongo_id(
            mongo_id,
            collection_name=self.scope.annotation_collection_name,
            db_name=self.scope.db_name,
        )


@dataclass(frozen=True)
class ScopedOntologyRepository:
    """Ontology CRUD bound to one physical ontology collection."""

    scope: AnnotationOntologyScope

    async def add_ontology(
        self, ontology_data: ontologies.OntologyCreate
    ) -> Optional[str]:
        return await ontologies.add_ontology(
            ontology_data,
            collection_name=self.scope.ontology_collection_name,
            annotation_collection_name=self.scope.annotation_collection_name,
            db_name=self.scope.db_name,
        )

    async def add(self, ontology_data: ontologies.OntologyCreate) -> Optional[str]:
        return await self.add_ontology(ontology_data)

    async def get_by_mongo_id(self, mongo_id: str) -> Optional[ontologies.OntologyInDB]:
        return await ontologies.get_ontology_by_mongo_id(
            mongo_id,
            collection_name=self.scope.ontology_collection_name,
            db_name=self.scope.db_name,
        )

    async def get_by_regest_id_and_version(
        self, regest_id: str, version: str
    ) -> Optional[ontologies.OntologyInDB]:
        return await ontologies.get_ontology_by_id_and_version(
            regest_id,
            version,
            collection_name=self.scope.ontology_collection_name,
            db_name=self.scope.db_name,
        )

    async def get_by_regest_id(self, regest_id: str) -> list[ontologies.OntologyInDB]:
        return await ontologies.get_ontology_by_regest_id(
            regest_id,
            collection_name=self.scope.ontology_collection_name,
            db_name=self.scope.db_name,
        )

    async def update(self, regest_id: str, version: str, updates: dict) -> bool:
        return await ontologies.update_ontology(
            regest_id,
            version,
            updates,
            collection_name=self.scope.ontology_collection_name,
            annotation_collection_name=self.scope.annotation_collection_name,
            db_name=self.scope.db_name,
        )

    async def delete(self, mongo_id: str) -> bool:
        return await ontologies.delete_ontology(
            mongo_id,
            collection_name=self.scope.ontology_collection_name,
            db_name=self.scope.db_name,
        )


def validate_branch_slug(branch_slug: str) -> str:
    """Validate and return a branch slug usable in physical Mongo collection names."""
    if not isinstance(branch_slug, str) or not BRANCH_SLUG_PATTERN.fullmatch(
        branch_slug
    ):
        raise ValueError(
            "branch_slug must start with a lowercase letter or number and contain "
            "only lowercase letters, numbers, hyphens, and underscores."
        )
    return branch_slug


def collection_name_for_branch(base_collection: str, branch_slug: str) -> str:
    """Return the branch-specific physical collection name: {base}__{branch_slug}."""
    if not isinstance(base_collection, str) or not base_collection:
        raise ValueError("base_collection must be a non-empty string.")
    return f"{base_collection}__{validate_branch_slug(branch_slug)}"


def build_annotation_ontology_scope(
    *,
    branch_slug: str,
    annotation_base_collection: str = "annotations",
    ontology_base_collection: str = "ontologies",
    db_name: Optional[str] = None,
) -> AnnotationOntologyScope:
    """Build a scope whose annotation and ontology data live in separate collections."""
    validated_slug = validate_branch_slug(branch_slug)
    return AnnotationOntologyScope(
        db_name=db_name or annotated.ANNOTATED_DB_NAME,
        annotation_collection_name=collection_name_for_branch(
            annotation_base_collection, validated_slug
        ),
        ontology_collection_name=collection_name_for_branch(
            ontology_base_collection, validated_slug
        ),
        branch_slug=validated_slug,
    )


def create_annotation_ontology_repository(
    scope: AnnotationOntologyScope,
) -> AnnotationOntologyRepository:
    """Create annotation and ontology repositories bound to a runtime collection scope."""
    return AnnotationOntologyRepository(
        scope=scope,
        annotations=ScopedAnnotationRepository(scope),
        ontologies=ScopedOntologyRepository(scope),
    )


async def ensure_annotation_indexes(
    collection_name: str,
    *,
    db_name: Optional[str] = None,
) -> None:
    """Create the expected indexes on a physical annotation collection."""
    resolved_db_name = db_name or annotated.ANNOTATED_DB_NAME
    collection = await get_collection(resolved_db_name, collection_name)
    if collection is None:
        raise RuntimeError(f"Failed to get annotation collection '{collection_name}'.")

    await collection.create_index([("regest_id", 1), ("version", 1)], unique=True)
    await collection.create_index([("created_at", 1)])
    await collection.create_index([("ontology.ontology_collection_id", 1)])


async def ensure_ontology_indexes(
    collection_name: str,
    *,
    db_name: Optional[str] = None,
) -> None:
    """Create the expected indexes on a physical ontology collection."""
    resolved_db_name = db_name or ontologies.ONTOLOGY_DB_NAME
    collection = await get_collection(resolved_db_name, collection_name)
    if collection is None:
        raise RuntimeError(f"Failed to get ontology collection '{collection_name}'.")

    await collection.create_index([("regest_id", 1), ("version", 1)], unique=True)
    await collection.create_index([("created_at", 1)])
    await collection.create_index([("annotations.annotations_collection_id", 1)])


async def ensure_branch_collections(scope: AnnotationOntologyScope) -> None:
    """Create indexes for the physical collections represented by a scope."""
    await ensure_annotation_indexes(
        scope.annotation_collection_name,
        db_name=scope.db_name,
    )
    await ensure_ontology_indexes(
        scope.ontology_collection_name,
        db_name=scope.db_name,
    )
