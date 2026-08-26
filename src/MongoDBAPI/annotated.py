# annotated.py
import logging
from datetime import datetime, timezone
from typing import Optional, Any
from bson import ObjectId
from pydantic import BaseModel, Field, ConfigDict
import os
import sys
import json

script_dir = os.path.dirname(__file__)
project_root = os.path.abspath(os.path.join(script_dir, ".."))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from .database_connector import get_collection, close_mongo_client
from . import RG_raw as rg_raw
from . import ontologies
from . import flask_mongo
from .provenance import GenerationDependency

logger = logging.getLogger(__name__)

ANNOTATED_DB_NAME = os.getenv("MONGO_DB", "UserData")
ANNOTATED_COLLECTION_NAME = os.getenv("ANNOTATION_COLLECTION", "annotations")


class OntologyLink(BaseModel):
    """Pydantic model for linking to an ontology snippet."""

    ontology_collection_id: str = Field(
        ..., description="MongoDB ObjectId of a document in the 'ontologies' collection"
    )

class AnnotationEntity(BaseModel):
    type: str
    value: str
    start: Optional[int] = None
    end: Optional[int] = None
    model_config = ConfigDict(extra="allow")


class SubentryAnnotationEntity(AnnotationEntity):
    subentry_index: Optional[int] = None



class AnnotatedRegestCreate(BaseModel):
    """Pydantic model for creating a new annotated Regest entry."""

    version: str = Field(
        ..., description="Version of the annotation guidelines (e.g., '1.0')"
    )
    regest_id: str = Field(
        ..., description="Links to the 'id' field in the `RG_raw` collection"
    )
    header_entities: list[AnnotationEntity] = Field(default_factory=list)
    subentry_entities: list[SubentryAnnotationEntity] = Field(default_factory=list)
    ontology: Optional[OntologyLink] = None
    dependency: Optional[GenerationDependency] = None
    annotator_id: Optional[str] = None
    competency_questions: Optional[list[str]] = Field(default_factory=list)
    type: Optional[str] = None
    value: Optional[str] = None


class AnnotatedRegestInDB(AnnotatedRegestCreate):
    """Pydantic model representing an annotated Regest entry as stored in MongoDB."""

    mongo_id: str = Field(alias="_id")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    model_config = ConfigDict(
        populate_by_name=True,
        arbitrary_types_allowed=True,
    )


async def add_annotated_regest(
    annotation_data: AnnotatedRegestCreate,
    *,
    collection_name: Optional[str] = None,
    ontology_collection_name: Optional[str] = None,
    db_name: Optional[str] = None,
) -> Optional[str]:
    """
    Adds a new annotated Regest entry to the database.
    Includes cross-collection validation for linked IDs if they are provided.

    Args:
        annotation_data (AnnotatedRegestCreate): Pydantic model containing annotated Regest details.
        collection_name (Optional[str]): Annotation collection override. Defaults to
            the env-configured annotation collection.
        ontology_collection_name (Optional[str]): Ontology collection used when
            validating ontology links. Defaults to the env-configured ontology
            collection.
        db_name (Optional[str]): Database name override. Defaults to the
            env-configured annotation database.

    Returns:
        Optional[str]: The MongoDB ObjectId (as a string) of the created entry, or None on failure.
    """
    resolved_db_name = db_name or ANNOTATED_DB_NAME
    resolved_collection_name = collection_name or ANNOTATED_COLLECTION_NAME
    collection = await get_collection(resolved_db_name, resolved_collection_name)
    if collection is None:
        logger.error(
            f"Failed to get collection '{resolved_collection_name}' for annotation creation."
        )
        return None

    try:
        # Validate regest_id existence in RG_raw collection
        regest_exists = await rg_raw.get_regest_raw_by_regest_id(
            annotation_data.regest_id
        )
        if not regest_exists:
            raise ValueError(
                f"Referenced Regest with ID '{annotation_data.regest_id}' does not exist in 'RG_raw' collection."
            )

        # Check for existing annotation with same regest_id and version
        existing_annotation = await collection.find_one(
            {"regest_id": annotation_data.regest_id, "version": annotation_data.version}
        )
        if existing_annotation:
            raise ValueError(
                f"An annotation for Regest ID '{annotation_data.regest_id}' with version '{annotation_data.version}' already exists."
            )

        if annotation_data.ontology:
            if not annotation_data.ontology.ontology_collection_id:
                raise ValueError(
                    "Ontology link provided but ontology_collection_id is missing."
                )

            if not ObjectId.is_valid(annotation_data.ontology.ontology_collection_id):
                raise ValueError(
                    f"Invalid ObjectId format for ontology_collection_id: {annotation_data.ontology.ontology_collection_id}"
                )

            ontology_exists = await ontologies.get_ontology_by_mongo_id(
                annotation_data.ontology.ontology_collection_id,
                collection_name=ontology_collection_name,
                db_name=resolved_db_name if db_name is not None else None,
            )
            if not ontology_exists:
                raise ValueError(
                    f"Referenced Ontology with ID '{annotation_data.ontology.ontology_collection_id}' does not exist in the configured ontology collection."
                )

        if annotation_data.annotator_id:
            if not ObjectId.is_valid(annotation_data.annotator_id):
                raise ValueError(
                    f"Invalid ObjectId format for annotator_id: {annotation_data.annotator_id}"
                )

            annotator_exists = await flask_mongo.get_user_by_id(
                annotation_data.annotator_id
            )
            if not annotator_exists:
                raise ValueError(
                    "Referenced Annotator with ID "
                    f"'{annotation_data.annotator_id}' does not exist in "
                    f"'{flask_mongo.USER_COLLECTION_NAME}' collection."
                )

        annotation_doc = annotation_data.model_dump(by_alias=True, exclude_none=True)
        annotation_doc["created_at"] = datetime.now(timezone.utc)

        result = await collection.insert_one(annotation_doc)
        if result.inserted_id:
            logger.info(f"Annotated Regest entry created with ID: {result.inserted_id}")
            if annotation_data.annotator_id:
                await flask_mongo.add_created_annotation_link(
                    annotation_data.annotator_id, str(result.inserted_id)
                )
            return str(result.inserted_id)
        else:
            logger.error("Annotated Regest entry creation failed, no ID returned.")
            return None
    except ValueError as ve:
        logger.error(f"Validation error during Annotated Regest creation: {ve}")
        raise
    except Exception as e:
        logger.error(f"Error creating Annotated Regest entry: {e}", exc_info=True)
        return None


async def get_annotated_regest_by_mongo_id(
    mongo_id: str,
    *,
    collection_name: Optional[str] = None,
    db_name: Optional[str] = None,
) -> Optional[AnnotatedRegestInDB]:
    """
    Retrieves an annotated Regest entry by its MongoDB ObjectId (_id).

    Args:
        mongo_id (str): The MongoDB ObjectId (as a string) of the entry.

    Returns:
        Optional[AnnotatedRegestInDB]: The Pydantic AnnotatedRegestInDB model if found, None otherwise.
    """
    if not mongo_id:
        logger.warning("Attempted to get annotated Regest with empty mongo_id.")
        return None

    resolved_db_name = db_name or ANNOTATED_DB_NAME
    resolved_collection_name = collection_name or ANNOTATED_COLLECTION_NAME
    collection = await get_collection(resolved_db_name, resolved_collection_name)
    if collection is None:
        logger.error(
            f"Failed to get collection '{resolved_collection_name}' for retrieval."
        )
        return None

    try:
        if not ObjectId.is_valid(mongo_id):
            logger.error(f"Invalid ObjectId format for mongo_id: {mongo_id}")
            return None

        object_id = ObjectId(mongo_id)
        annotated_data = await collection.find_one({"_id": object_id})

        if annotated_data:
            logger.info(f"Annotated Regest entry found with _id: {mongo_id}")
            if "_id" in annotated_data and isinstance(annotated_data["_id"], ObjectId):
                annotated_data["_id"] = str(annotated_data["_id"])
            return AnnotatedRegestInDB(**annotated_data)
        else:
            logger.info(f"Annotated Regest entry not found with _id: {mongo_id}")
            return None
    except Exception as e:
        logger.error(
            f"Error retrieving Annotated Regest entry by _id '{mongo_id}': {e}",
            exc_info=True,
        )
        return None


async def get_annotated_regests_by_regest_id(
    regest_id: str,
    *,
    collection_name: Optional[str] = None,
    db_name: Optional[str] = None,
) -> list[AnnotatedRegestInDB]:
    """
    Retrieves all annotated Regest entries linked to a specific raw Regest ID.

    Args:
        regest_id (str): The 'id' field from the `RG_raw` collection that this annotation links to.

    Returns:
        list[AnnotatedRegestInDB]: A list of Pydantic AnnotatedRegestInDB models.
    """
    if not regest_id:
        logger.warning("Attempted to get annotated Regests with empty regest_id.")
        return []

    resolved_db_name = db_name or ANNOTATED_DB_NAME
    resolved_collection_name = collection_name or ANNOTATED_COLLECTION_NAME
    collection = await get_collection(resolved_db_name, resolved_collection_name)
    if collection is None:
        logger.error(
            f"Failed to get collection '{resolved_collection_name}' for retrieval by regest_id."
        )
        return []

    try:
        cursor = collection.find({"regest_id": regest_id})
        annotated_entries = []
        async for doc in cursor:
            if "_id" in doc and isinstance(doc["_id"], ObjectId):
                doc["_id"] = str(doc["_id"])
            annotated_entries.append(AnnotatedRegestInDB(**doc))
        logger.info(
            f"Found {len(annotated_entries)} annotated Regest entries for regest_id: {regest_id}"
        )
        return annotated_entries
    except Exception as e:
        logger.error(
            f"Error retrieving Annotated Regest entries by regest_id '{regest_id}': {e}",
            exc_info=True,
        )
        return []


async def get_annotated_regest_by_id_and_version(
    regest_id: str,
    version: str,
    *,
    collection_name: Optional[str] = None,
    db_name: Optional[str] = None,
) -> Optional[AnnotatedRegestInDB]:
    """
    Retrieves a single annotated Regest entry by regest_id and version.

    Args:
        regest_id (str): The 'id' field from the `RG_raw` collection.
        version (str): The version of the annotation guidelines.

    Returns:
        Optional[AnnotatedRegestInDB]: The Pydantic AnnotatedRegestInDB model if found, None otherwise.
    """
    if not regest_id or not version:
        logger.warning(
            "Attempted to get annotated Regest without regest_id and/or version."
        )
        return None

    resolved_db_name = db_name or ANNOTATED_DB_NAME
    resolved_collection_name = collection_name or ANNOTATED_COLLECTION_NAME
    collection = await get_collection(resolved_db_name, resolved_collection_name)
    if collection is None:
        logger.error(
            f"Failed to get collection '{resolved_collection_name}' for retrieval by regest_id and version."
        )
        return None

    try:
        doc = await collection.find_one({"regest_id": regest_id, "version": version})
        if not doc:
            logger.info(
                f"Annotated Regest entry not found for regest_id='{regest_id}' and version='{version}'."
            )
            return None

        if "_id" in doc and isinstance(doc["_id"], ObjectId):
            doc["_id"] = str(doc["_id"])

        return AnnotatedRegestInDB(**doc)
    except Exception as e:
        logger.error(
            f"Error retrieving Annotated Regest entry for regest_id='{regest_id}' and version='{version}': {e}",
            exc_info=True,
        )
        return None


async def get_all_annotated_regest_ids(
    *,
    collection_name: Optional[str] = None,
    db_name: Optional[str] = None,
) -> list[str]:
    """
    Retrieves all regest_ids from every entry in the annotated collection as a list of strings.

    Returns:
        list[str]: A list of regest_id strings.
    """
    resolved_db_name = db_name or ANNOTATED_DB_NAME
    resolved_collection_name = collection_name or ANNOTATED_COLLECTION_NAME
    collection = await get_collection(resolved_db_name, resolved_collection_name)
    if collection is None:
        logger.error(
            f"Failed to get collection '{resolved_collection_name}' for retrieval by regest_id."
        )
        return []
    try:
        cursor = collection.find({}, {"regest_id": 1, "_id": 0})
        regest_ids = []
        async for doc in cursor:
            if "regest_id" in doc:
                regest_ids.append(doc["regest_id"])
        logger.info(
            f"Successfully retrieved {len(regest_ids)} regest_ids from collection."
        )
        return regest_ids
    except Exception as e:
        logger.error(
            f"Error in retrieving RegstIDs for all entries from {resolved_collection_name} collection: {e}",
            exc_info=True,
        )
        raise


async def update_annotated_regest(
    regest_id: str,
    version: str,
    updates: dict[str, Any],
    *,
    collection_name: Optional[str] = None,
    ontology_collection_name: Optional[str] = None,
    db_name: Optional[str] = None,
) -> bool:
    """
    Updates an existing annotated Regest entry identified by (regest_id, version).

    Args:
        regest_id (str): The 'id' field from the `RG_raw` collection.
        version (str): The version of the annotation guidelines.
        updates (dict[str, Any]): A dictionary containing the fields to update.

    Returns:
        bool: True if the entry was updated successfully, False otherwise.
    """
    if not regest_id or not version:
        logger.error(
            "Attempted to update annotated Regest without regest_id and/or version."
        )
        return False

    if not updates:
        logger.warning(
            f"No updates provided for annotated Regest with regest_id='{regest_id}', version='{version}'."
        )
        return False

    # dont allow changes to core fields of the regest
    immutable_fields = ["regest_id", "version", "created_at"]
    for field in immutable_fields:
        if field in updates:
            logger.warning(
                f"Attempted to change immutable/system-managed field '{field}' "
                f"for annotated Regest regest_id='{regest_id}', version='{version}'. Ignoring."
            )
            updates.pop(field, None)

    if not updates:
        logger.warning(
            f"After removing immutable fields, no updates remain for annotated Regest "
            f"with regest_id='{regest_id}', version='{version}'."
        )
        return False

    resolved_db_name = db_name or ANNOTATED_DB_NAME
    resolved_collection_name = collection_name or ANNOTATED_COLLECTION_NAME
    collection = await get_collection(resolved_db_name, resolved_collection_name)
    if collection is None:
        logger.error(
            f"Failed to get collection '{resolved_collection_name}' for update."
        )
        return False

    # fetch existing entry and merge updates for validation
    existing_annotated_regest = await get_annotated_regest_by_id_and_version(
        regest_id,
        version,
        collection_name=resolved_collection_name,
        db_name=resolved_db_name,
    )
    if not existing_annotated_regest:
        logger.warning(
            f"Annotated Regest with regest_id='{regest_id}', version='{version}' "
            f"not found for update."
        )
        return False

    try:
        object_id = ObjectId(existing_annotated_regest.mongo_id)
    except Exception:
        logger.error(
            f"Stored mongo_id '{existing_annotated_regest.mongo_id}' is not a valid ObjectId "
            f"for annotated Regest regest_id='{regest_id}', version='{version}'."
        )
        return False

    update_doc = {"$set": {}}

    # Merge existing and new data
    merged_data = existing_annotated_regest.model_dump(
        by_alias=False, exclude_none=True
    )
    merged_data.update(updates)

    try:
        # collect fields to be validated
        validation_data = {
            k: v
            for k, v in merged_data.items()
            if k in AnnotatedRegestCreate.model_fields
        }

        if "ontology" in validation_data and validation_data["ontology"] is not None:
            ontology_link_obj: OntologyLink
            if isinstance(validation_data["ontology"], dict):
                ontology_link_obj = OntologyLink(**validation_data["ontology"])
            elif isinstance(validation_data["ontology"], OntologyLink):
                ontology_link_obj = validation_data["ontology"]
            else:
                raise ValueError(
                    "Invalid format for 'ontology' field: Must be a dictionary or OntologyLink instance."
                )

            if not ObjectId.is_valid(ontology_link_obj.ontology_collection_id):
                raise ValueError(
                    "Invalid ObjectId format for ontology_collection_id in update: "
                    f"{ontology_link_obj.ontology_collection_id}"
                )

            if ontology_collection_name is not None:
                ontology_exists = await ontologies.get_ontology_by_mongo_id(
                    ontology_link_obj.ontology_collection_id,
                    collection_name=ontology_collection_name,
                    db_name=resolved_db_name if db_name is not None else None,
                )
                if not ontology_exists:
                    raise ValueError(
                        "Referenced Ontology with ID "
                        f"'{ontology_link_obj.ontology_collection_id}' does not exist "
                        "in the configured ontology collection."
                    )

            validation_data["ontology"] = ontology_link_obj.model_dump()

        if (
            "dependency" in validation_data
            and validation_data["dependency"] is not None
        ):
            dependency_obj: GenerationDependency
            if isinstance(validation_data["dependency"], dict):
                dependency_obj = GenerationDependency(**validation_data["dependency"])
            elif isinstance(validation_data["dependency"], GenerationDependency):
                dependency_obj = validation_data["dependency"]
            else:
                raise ValueError(
                    "Invalid format for 'dependency' field: Must be a dictionary or GenerationDependency instance."
                )
            validation_data["dependency"] = dependency_obj.model_dump(
                exclude_none=True
            )

        if (
            "annotator_id" in validation_data
            and validation_data["annotator_id"] is not None
        ):
            if not ObjectId.is_valid(validation_data["annotator_id"]):
                raise ValueError(
                    "Invalid ObjectId format for annotator_id in update: "
                    f"{validation_data['annotator_id']}"
                )

        # validate merged data against model
        AnnotatedRegestCreate(**validation_data)
    except Exception as e:
        logger.error(f"Validation error for Annotated Regest update: {e}")
        raise

    # construct update document
    for key, value in updates.items():
        if key == "ontology":
            if value is None:
                update_doc["$set"][key] = None
            elif isinstance(value, dict):
                update_doc["$set"][key] = OntologyLink(**value).model_dump()
            else:
                logger.warning(
                    f"Attempted to update 'ontology' with invalid type for annotated Regest "
                    f"regest_id='{regest_id}', version='{version}'. Ignoring."
                )
                continue
        elif key == "dependency":
            if value is None:
                update_doc["$set"][key] = None
            elif isinstance(value, dict):
                update_doc["$set"][key] = GenerationDependency(**value).model_dump(
                    exclude_none=True
                )
            elif isinstance(value, GenerationDependency):
                update_doc["$set"][key] = value.model_dump(exclude_none=True)
            else:
                logger.warning(
                    f"Attempted to update 'dependency' with invalid type for annotated Regest "
                    f"regest_id='{regest_id}', version='{version}'. Ignoring."
                )
                continue
        elif key in ["header_entities", "subentry_entities"] and isinstance(
            value, list
        ):
            update_doc["$set"][key] = value
        else:
            # annotator_id, competency_questions, etc.
            update_doc["$set"][key] = value

    if not update_doc["$set"]:
        logger.warning(
            f"No valid fields to update provided for annotated Regest with "
            f"regest_id='{regest_id}', version='{version}'."
        )
        return False

    try:
        result = await collection.update_one({"_id": object_id}, update_doc)
        if result.matched_count == 0:
            logger.warning(
                f"Annotated Regest with _id '{object_id}' not found for update "
                f"(regest_id='{regest_id}', version='{version}')."
            )
            return False
        if result.modified_count > 0:
            logger.info(
                f"Annotated Regest entry for regest_id='{regest_id}', version='{version}' updated successfully."
            )
            return True
        else:
            logger.info(
                f"Annotated Regest entry for regest_id='{regest_id}', version='{version}' "
                f"found but no changes applied."
            )
            # still return true as the operation was successful and this is needed for our frontend logic
            return True
    except Exception as e:
        logger.error(
            f"Error updating Annotated Regest entry for regest_id='{regest_id}', "
            f"version='{version}': {e}",
            exc_info=True,
        )
        return False


async def delete_annotated_regest(
    regest_id: str,
    version: str,
    *,
    collection_name: Optional[str] = None,
    db_name: Optional[str] = None,
) -> bool:
    """
    Deletes an annotated Regest entry identified by (regest_id, version).

    Args:
        regest_id (str): The 'id' field from the `RG_raw` collection.
        version (str): The version of the annotation guidelines.

    Returns:
        bool: True if the entry was deleted successfully, False otherwise.
    """
    if not regest_id or not version:
        logger.error(
            "Attempted to delete annotated Regest without regest_id and/or version."
        )
        return False

    resolved_db_name = db_name or ANNOTATED_DB_NAME
    resolved_collection_name = collection_name or ANNOTATED_COLLECTION_NAME
    collection = await get_collection(resolved_db_name, resolved_collection_name)
    if collection is None:
        logger.error(
            f"Failed to get collection '{resolved_collection_name}' for deletion."
        )
        return False

    try:
        result = await collection.delete_one(
            {"regest_id": regest_id, "version": version}
        )
        if result.deleted_count > 0:
            logger.info(
                f"Annotated Regest entry for regest_id='{regest_id}', version='{version}' deleted successfully."
            )
            return True
        else:
            logger.warning(
                f"Annotated Regest entry with regest_id='{regest_id}', version='{version}' not found for deletion."
            )
            return False
    except Exception as e:
        logger.error(
            f"Error deleting Annotated Regest entry for regest_id='{regest_id}', version='{version}': {e}",
            exc_info=True,
        )
        return False


async def delete_annotated_regest_by_mongo_id(
    mongo_id: str,
    *,
    collection_name: Optional[str] = None,
    db_name: Optional[str] = None,
) -> bool:
    """
    Deletes an annotated Regest entry by its MongoDB ObjectId (_id).

    Args:
        mongo_id (str): The MongoDB ObjectId (as a string) of the entry.

    Returns:
        bool: True if the entry was deleted successfully, False otherwise.
    """
    if not mongo_id or not ObjectId.is_valid(mongo_id):
        logger.error(f"Invalid or empty ObjectId provided for deletion: {mongo_id}")
        return False

    resolved_db_name = db_name or ANNOTATED_DB_NAME
    resolved_collection_name = collection_name or ANNOTATED_COLLECTION_NAME
    collection = await get_collection(resolved_db_name, resolved_collection_name)
    if collection is None:
        logger.error(
            f"Failed to get collection '{resolved_collection_name}' for deletion by mongo_id."
        )
        return False

    try:
        object_id = ObjectId(mongo_id)
        result = await collection.delete_one({"_id": object_id})
        if result.deleted_count > 0:
            logger.info(
                f"Annotated Regest entry with mongo_id='{mongo_id}' deleted successfully."
            )
            return True
        else:
            logger.warning(
                f"Annotated Regest entry with mongo_id='{mongo_id}' not found for deletion."
            )
            return False
    except Exception as e:
        logger.error(
            f"Error deleting Annotated Regest entry by mongo_id='{mongo_id}': {e}",
            exc_info=True,
        )
        return False


if __name__ == "__main__":
    import asyncio

    async def main():

        test_regest_id_for_update = "10300643"
        test_version_for_update = "1.0"
        regest = await get_annotated_regest_by_id_and_version(
            test_regest_id_for_update, test_version_for_update
        )
        logger.info(regest)

        res = await get_all_annotated_regest_ids()
        print(res)
        await close_mongo_client()

    asyncio.run(main())
