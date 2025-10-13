# annotated.py
import logging
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from bson import ObjectId
from pydantic import BaseModel, Field, ConfigDict
import os
import sys
import json

script_dir = os.path.dirname(__file__)
project_root = os.path.abspath(os.path.join(script_dir, ".."))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from src.database_connector import get_collection, close_mongo_client
from src import RG_raw as rg_raw
from src import ontologies
from src import flask_mongo

logger = logging.getLogger(__name__)

ANNOTATED_DB_NAME = os.getenv("MONGO_DB", "UserData")
ANNOTATED_COLLECTION_NAME = os.getenv("ANNOTATION_COLLECTION", "annotations")


class OntologyLink(BaseModel):
    """Pydantic model for linking to an ontology snippet."""

    ontology_collection_id: str = Field(
        ..., description="MongoDB ObjectId of a document in the 'ontologies' collection"
    )


class AnnotatedRegestCreate(BaseModel):
    """Pydantic model for creating a new annotated Regest entry."""

    version: str = Field(
        ..., description="Version of the annotation guidelines (e.g., '1.0')"
    )
    regest_id: str = Field(
        ..., description="Links to the 'id' field in the `RG_raw` collection"
    )
    header_entities: List[Dict[str, Any]] = []
    subentry_entities: List[Dict[str, Any]] = []
    ontology: Optional[OntologyLink] = None
    annotator_id: Optional[str] = None
    competency_questions: Optional[List[str]] = Field(default_factory=list)


class AnnotatedRegestInDB(AnnotatedRegestCreate):
    """Pydantic model representing an annotated Regest entry as stored in MongoDB."""

    mongo_id: str = Field(alias="_id")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    model_config = ConfigDict(
        populate_by_name=True,
        json_encoders={ObjectId: str, datetime: lambda dt: dt.isoformat()},
        arbitrary_types_allowed=True,
    )


async def add_annotated_regest(annotation_data: AnnotatedRegestCreate) -> Optional[str]:
    """
    Adds a new annotated Regest entry to the database.
    Includes cross-collection validation for linked IDs if they are provided.

    Args:
        annotation_data (AnnotatedRegestCreate): Pydantic model containing annotated Regest details.

    Returns:
        Optional[str]: The MongoDB ObjectId (as a string) of the created entry, or None on failure.
    """
    collection = await get_collection(ANNOTATED_DB_NAME, ANNOTATED_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"❌ Failed to get collection '{ANNOTATED_COLLECTION_NAME}' for annotation creation."
        )
        return None

    try:
        regest_exists = await rg_raw.get_regest_raw_by_regest_id(
            annotation_data.regest_id
        )
        if not regest_exists:
            raise ValueError(
                f"Referenced Regest with ID '{annotation_data.regest_id}' does not exist in 'RG_raw' collection."
            )
        logger.info(f"Regest ID '{annotation_data.regest_id}' validated successfully.")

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
                annotation_data.ontology.ontology_collection_id
            )
            if not ontology_exists:
                raise ValueError(
                    f"Referenced Ontology with ID '{annotation_data.ontology.ontology_collection_id}' does not exist in 'ontologies' collection."
                )
            logger.info(
                f"Ontology ID '{annotation_data.ontology.ontology_collection_id}' validated successfully."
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
                    f"Referenced Annotator with ID '{annotation_data.annotator_id}' does not exist in 'flask_mongo' collection."
                )
            logger.info(
                f"Annotator ID '{annotation_data.annotator_id}' validated successfully."
            )

        annotation_doc = annotation_data.model_dump(by_alias=True, exclude_none=True)
        annotation_doc["created_at"] = datetime.now(timezone.utc)

        result = await collection.insert_one(annotation_doc)
        if result.inserted_id:
            logger.info(
                f"✅ Annotated Regest entry created with ID: {result.inserted_id}"
            )
            if annotation_data.annotator_id:
                await flask_mongo.add_created_annotation_link(
                    annotation_data.annotator_id, str(result.inserted_id)
                )
            return str(result.inserted_id)
        else:
            logger.error("❌ Annotated Regest entry creation failed, no ID returned.")
            return None
    except ValueError as ve:
        logger.error(f"Validation error during Annotated Regest creation: {ve}")
        raise
    except Exception as e:
        logger.error(f"🔥 Error creating Annotated Regest entry: {e}", exc_info=True)
        return None


async def get_annotated_regest_by_mongo_id(
    mongo_id: str,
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

    collection = await get_collection(ANNOTATED_DB_NAME, ANNOTATED_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"❌ Failed to get collection '{ANNOTATED_COLLECTION_NAME}' for retrieval."
        )
        return None

    try:
        if not ObjectId.is_valid(mongo_id):
            logger.error(f"❌ Invalid ObjectId format for mongo_id: {mongo_id}")
            return None

        object_id = ObjectId(mongo_id)
        annotated_data = await collection.find_one({"_id": object_id})

        if annotated_data:
            logger.info(f"✅ Annotated Regest entry found with _id: {mongo_id}")
            if "_id" in annotated_data and isinstance(annotated_data["_id"], ObjectId):
                annotated_data["_id"] = str(annotated_data["_id"])
            return AnnotatedRegestInDB(**annotated_data)
        else:
            logger.info(f"🔍 Annotated Regest entry not found with _id: {mongo_id}")
            return None
    except Exception as e:
        logger.error(
            f"🔥 Error retrieving Annotated Regest entry by _id '{mongo_id}': {e}",
            exc_info=True,
        )
        return None


async def get_annotated_regest_by_regest_id(
    regest_id: str,
) -> List[AnnotatedRegestInDB]:
    """
    Retrieves all annotated Regest entries linked to a specific raw Regest ID.

    Args:
        regest_id (str): The 'id' field from the `RG_raw` collection that this annotation links to.

    Returns:
        List[AnnotatedRegestInDB]: A list of Pydantic AnnotatedRegestInDB models.
    """
    if not regest_id:
        logger.warning("Attempted to get annotated Regests with empty regest_id.")
        return []

    collection = await get_collection(ANNOTATED_DB_NAME, ANNOTATED_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"❌ Failed to get collection '{ANNOTATED_COLLECTION_NAME}' for retrieval by regest_id."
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
            f"✅ Found {len(annotated_entries)} annotated Regest entries for regest_id: {regest_id}"
        )
        return annotated_entries
    except Exception as e:
        logger.error(
            f"🔥 Error retrieving Annotated Regest entries by regest_id '{regest_id}': {e}",
            exc_info=True,
        )
        return []


async def get_all_annotated_regest_ids() -> List[str]:
    """
    Retrieves all regest_ids from every entry in the annotated collection as a list of strings.

    Returns:
        List[str]: A list of regest_id strings.
    """
    collection = await get_collection(ANNOTATED_DB_NAME, ANNOTATED_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"❌ Failed to get collection '{ANNOTATED_COLLECTION_NAME}' for retrieval by regest_id."
        )
        return []
    try:
        cursor = collection.find({}, {"regest_id": 1, "_id": 0})
        regest_ids = []
        async for doc in cursor:
            if "regest_id" in doc:
                regest_ids.append(doc["regest_id"])
        logger.info(f"✅ Successfully retrieved {len(regest_ids)} regest_ids from collection.")
        return regest_ids
    except Exception as e:
        logger.error(f"🔥 Error in retrieving RegstIDs for all entries from {ANNOTATED_COLLECTION_NAME} collection: {e}", exc_info=True)
        raise


async def update_annotated_regest(mongo_id: str, updates: Dict[str, Any]) -> bool:
    """
    Updates an existing annotated Regest entry.

    Args:
        mongo_id (str): The MongoDB ObjectId (as a string) of the entry to update.
        updates (Dict[str, Any]): A dictionary containing the fields to update.

    Returns:
        bool: True if the entry was updated successfully, False otherwise.
    """
    if not ObjectId.is_valid(mongo_id):
        logger.error(f"❌ Invalid ObjectId format for mongo_id: {mongo_id}")
        return False
    if not updates:
        logger.warning(
            f"No updates provided for annotated Regest with mongo_id: {mongo_id}"
        )
        return False

    collection = await get_collection(ANNOTATED_DB_NAME, ANNOTATED_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"❌ Failed to get collection '{ANNOTATED_COLLECTION_NAME}' for update."
        )
        return False

    object_id = ObjectId(mongo_id)
    update_doc = {"$set": {}}

    existing_annotated_regest = await get_annotated_regest_by_mongo_id(mongo_id)
    if not existing_annotated_regest:
        logger.warning(
            f"🔍 Annotated Regest with _id '{mongo_id}' not found for update validation."
        )
        return False

    merged_data = existing_annotated_regest.model_dump(
        by_alias=False, exclude_none=True
    )
    merged_data.update(updates)

    try:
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
                    f"Invalid ObjectId format for ontology_collection_id in update: {ontology_link_obj.ontology_collection_id}"
                )

            validation_data["ontology"] = ontology_link_obj.model_dump()

        if (
            "annotator_id" in validation_data
            and validation_data["annotator_id"] is not None
        ):
            if not ObjectId.is_valid(validation_data["annotator_id"]):
                raise ValueError(
                    f"Invalid ObjectId format for annotator_id in update: {validation_data['annotator_id']}"
                )

        AnnotatedRegestCreate(**validation_data)
    except Exception as e:
        logger.error(f"Validation error for Annotated Regest update: {e}")
        raise

    for key, value in updates.items():
        if key in ["regest_id", "created_at"]:
            logger.warning(
                f"Attempted to change immutable/system-managed field '{key}' for annotated Regest {mongo_id}. Ignoring."
            )
            continue
        if key == "ontology":
            if value is None:
                update_doc["$set"][key] = None
            elif isinstance(value, dict):
                update_doc["$set"][key] = OntologyLink(**value).model_dump()
            else:
                logger.warning(
                    f"Attempted to update 'ontology' with invalid type for annotated Regest {mongo_id}. Ignoring."
                )
                continue
        elif key in ["header_entities", "subentry_entities"] and isinstance(
            value, list
        ):
            update_doc["$set"][key] = value
        elif key == "annotator_id":
            update_doc["$set"][key] = value
        else:
            update_doc["$set"][key] = value

    if not update_doc["$set"]:
        logger.warning(
            f"No valid fields to update provided for annotated Regest with mongo_id: {mongo_id}"
        )
        return False

    try:
        result = await collection.update_one({"_id": object_id}, update_doc)
        if result.matched_count == 0:
            logger.warning(
                f"🔍 Annotated Regest with _id '{mongo_id}' not found for update."
            )
            return False
        if result.modified_count > 0:
            logger.info(f"✅ Annotated Regest entry '{mongo_id}' updated successfully.")
            return True
        else:
            logger.info(
                f"Annotated Regest entry '{mongo_id}' found but no changes applied (modified_count=0)."
            )
            return False
    except Exception as e:
        logger.error(
            f"🔥 Error updating Annotated Regest entry '{mongo_id}': {e}", exc_info=True
        )
        return False


async def delete_annotated_regest(mongo_id: str) -> bool:
    """
    Deletes an annotated Regest entry from the database.

    Args:
        mongo_id (str): The MongoDB ObjectId (as a string) of the entry to delete.

    Returns:
        bool: True if the entry was deleted successfully, False otherwise.
    """
    if not ObjectId.is_valid(mongo_id):
        logger.error(f"❌ Invalid ObjectId format for mongo_id: {mongo_id}")
        return False

    collection = await get_collection(ANNOTATED_DB_NAME, ANNOTATED_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"❌ Failed to get collection '{ANNOTATED_COLLECTION_NAME}' for deletion."
        )
        return False

    object_id = ObjectId(mongo_id)
    try:
        result = await collection.delete_one({"_id": object_id})
        if result.deleted_count > 0:
            logger.info(f"✅ Annotated Regest entry '{mongo_id}' deleted successfully.")
            return True
        else:
            logger.warning(
                f"🔍 Annotated Regest entry with _id '{mongo_id}' not found for deletion."
            )
            return False
    except Exception as e:
        logger.error(
            f"🔥 Error deleting Annotated Regest entry '{mongo_id}': {e}", exc_info=True
        )
        return False


if __name__ == "__main__":
    import asyncio

    async def main():

        test_regest_id_for_update = "10300643"
        regest = await get_annotated_regest_by_regest_id(test_regest_id_for_update)
        logger.info(regest)

        res = await get_all_annotated_regest_ids()
        print(res)
        await close_mongo_client()

    asyncio.run(main())
