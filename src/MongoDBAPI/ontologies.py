import logging
import re
from datetime import datetime, timezone
from typing import Optional, Any, Union
from bson import ObjectId
from pydantic import BaseModel, Field, ConfigDict, ValidationError
import sys
import os

script_dir = os.path.dirname(__file__)
project_root = os.path.abspath(os.path.join(script_dir, ".."))
sys.path.insert(0, project_root)
from .database_connector import get_collection
from .database_connector import close_mongo_client
from mongodbapi_search.convert_query import query_to_mongodb
from mongodbapi_search.convert_query import list_to_mongodb
from . import RG_raw as rg_raw
from . import annotated
from . import flask_mongo
from .provenance import GenerationDependency

logger = logging.getLogger(__name__)

ONTOLOGY_DB_NAME = os.getenv("MONGO_DB", "UserData")
ONTOLOGY_COLLECTION_NAME = os.getenv("ONTOLOGIES_COLLECTION", "ontologies")
USERS_COLLECTION_NAME = os.getenv("USERS_COLLECTION", "users")


class OntologyDataPayload(BaseModel):
    """Pydantic model for the detailed ontology content."""

    explanation: str = Field(..., description="Explanation part of the ontology")
    abox: Union[dict[str, Any], str] = Field(
        ...,
        description="ABox (Assertional Box) of the ontology. Can be JSON object or string.",
    )
    tbox: Union[dict[str, Any], str] = Field(
        ...,
        description="TBox (Terminological Box) of the ontology. Can be JSON object or string.",
    )


class AnnotationLink(BaseModel):
    """Pydantic model for linking annotations to ontology entries."""

    annotations_collection_id: str = Field(
        ...,
        description="MongoDB ObjectId of the annotation entry (links to `annotations` collection)",
    )


class OntologyCreate(BaseModel):
    """Pydantic model for creating a new ontology entry."""

    regest_id: str = Field(
        ..., description="Links to the 'id' field in the `RG_raw` collection"
    )
    ontology_name: str = Field(
        ..., min_length=1, description="Name of the ontology snippet"
    )
    explanation: str = Field(
        ..., description="A human-readable explanation of the ontology snippet"
    )
    abox: Union[dict[str, Any], str] = Field(..., description="Actual OWL ABox content")
    tbox: Union[dict[str, Any], str] = Field(..., description="Actual OWL TBox content")
    creator_id: str = Field(
        ...,
        description="MongoDB ObjectId of the user who created this ontology snippet",
    )
    version: str = Field(..., description=" Version of the ontology snippet")
    annotations: Optional[list[AnnotationLink]] = Field(
        default_factory=list,
        description="List of linked annotations associated with this ontology entry",
    )
    dependency: Optional[GenerationDependency] = None
    type: Optional[str] = None
    value: Optional[str] = None


class OntologyInDB(OntologyCreate):
    """Pydantic model representing an ontology entry as stored in MongoDB."""

    mongo_id: str = Field(alias="_id")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    model_config = ConfigDict(
        populate_by_name=True,
        arbitrary_types_allowed=True,
    )


ONTOLOGY_DB_NAME = os.getenv("MONGO_DB", "UserData")
ONTOLOGY_COLLECTION_NAME = os.getenv("ONTOLOGIES_COLLECTION", "ontologies")


async def _validate_annotation_links(
    annotation_links: Optional[list[AnnotationLink]],
    *,
    annotation_collection_name: Optional[str],
    db_name: str,
) -> None:
    if not annotation_links or annotation_collection_name is None:
        return

    annotation_collection = await get_collection(db_name, annotation_collection_name)
    if annotation_collection is None:
        raise ValueError(
            f"Failed to get collection '{annotation_collection_name}' for annotation link validation."
        )

    for link in annotation_links:
        annotation_id = link.annotations_collection_id
        if not ObjectId.is_valid(annotation_id):
            raise ValueError(
                f"Invalid ObjectId format for annotations_collection_id: {annotation_id}"
            )

        annotation_exists = await annotation_collection.find_one(
            {"_id": ObjectId(annotation_id)}
        )
        if not annotation_exists:
            raise ValueError(
                f"Referenced Annotation with ID '{annotation_id}' does not exist in the configured annotation collection."
            )


async def add_ontology(
    ontology_data: OntologyCreate,
    *,
    collection_name: Optional[str] = None,
    annotation_collection_name: Optional[str] = None,
    db_name: Optional[str] = None,
) -> Optional[str]:
    """
    Adds a new ontology entry to the database.
    Includes cross-collection validation for linked IDs.

    Args:
        ontology_data (OntologyCreate): Pydantic model containing ontology details.
        collection_name (Optional[str]): Ontology collection override. Defaults to
            the env-configured ontology collection.
        annotation_collection_name (Optional[str]): Annotation collection used when
            validating annotation links. When omitted, legacy behavior is preserved.
        db_name (Optional[str]): Database name override. Defaults to the
            env-configured ontology database.

    Returns:
        Optional[str]: The MongoDB ObjectId (as a string) of the created entry, or None on failure.
    """
    resolved_db_name = db_name or ONTOLOGY_DB_NAME
    resolved_collection_name = collection_name or ONTOLOGY_COLLECTION_NAME
    collection = await get_collection(resolved_db_name, resolved_collection_name)
    if collection is None:
        logger.error(
            f"Failed to get collection '{resolved_collection_name}' for ontology creation."
        )
        return None

    try:
        regest_exists = await rg_raw.get_regest_raw_by_regest_id(
            ontology_data.regest_id
        )
        if not regest_exists:
            raise ValueError(
                f"Referenced Regest with ID '{ontology_data.regest_id}' does not exist in 'RG_raw' collection."
            )
        logger.info(f"Regest ID '{ontology_data.regest_id}' validated successfully.")

        creator_user = await flask_mongo.get_user_by_id(ontology_data.creator_id)
        if not creator_user:
            raise ValueError(
                f"Referenced Creator with ID '{ontology_data.creator_id}' does not exist in 'users' collection."
            )
        logger.info(f"Creator ID '{ontology_data.creator_id}' validated successfully.")

        annotation_links: list[AnnotationLink] = []
        for link in ontology_data.annotations or []:
            if isinstance(link, AnnotationLink):
                annotation_links.append(link)
            else:
                annotation_links.append(AnnotationLink(**link))
        await _validate_annotation_links(
            annotation_links,
            annotation_collection_name=annotation_collection_name,
            db_name=resolved_db_name,
        )

        ontology_doc = ontology_data.model_dump(by_alias=True, exclude_none=True)
        ontology_doc["created_at"] = datetime.now(timezone.utc)

        # check for existing ontology with same regest_id and version
        existing_ontology = await collection.find_one(
            {"regest_id": ontology_data.regest_id, "version": ontology_data.version}
        )
        if existing_ontology:
            raise ValueError(
                f"Ontology entry for regest_id '{ontology_data.regest_id}' "
                f"and version '{ontology_data.version}' already exists."
            )

        result = await collection.insert_one(ontology_doc)
        if result.inserted_id:
            logger.info(f"Ontology created with ID: {result.inserted_id}")
            await flask_mongo.add_created_ontology_link(
                ontology_data.creator_id, str(result.inserted_id)
            )
            return str(result.inserted_id)
        else:
            logger.error("Ontology creation failed, no ID returned.")
            return None
    except ValueError as ve:
        logger.error(f"Validation error during ontology creation: {ve}")
        raise
    except Exception as e:
        logger.error(f"Error creating ontology: {e}", exc_info=True)
        return None


async def get_ontology_by_mongo_id(
    mongo_id: str,
    *,
    collection_name: Optional[str] = None,
    db_name: Optional[str] = None,
) -> Optional[OntologyInDB]:
    """
    Retrieves an ontology entry by its MongoDB ObjectId (_id).

    Args:
        mongo_id (str): The MongoDB ObjectId (as a string) of the entry.

    Returns:
        Optional[OntologyInDB]: The Pydantic OntologyInDB model if found, None otherwise.
    """
    if not mongo_id:
        logger.warning("Attempted to get ontology with empty mongo_id.")
        return None

    resolved_db_name = db_name or ONTOLOGY_DB_NAME
    resolved_collection_name = collection_name or ONTOLOGY_COLLECTION_NAME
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
        ontology_data = await collection.find_one({"_id": object_id})

        if ontology_data:
            logger.info(f"Ontology entry found with _id: {mongo_id}")
            if "_id" in ontology_data and isinstance(ontology_data["_id"], ObjectId):
                ontology_data["_id"] = str(ontology_data["_id"])
            try:
                return OntologyInDB(**ontology_data)
            except ValidationError as e:
                logger.error(
                    f"Validation error for OntologyInDB retrieved with _id '{mongo_id}': {e}",
                    exc_info=True,
                )
                return None
        else:
            logger.info(f"Ontology entry not found with _id: {mongo_id}")
            return None
    except Exception as e:
        logger.error(
            f"Error retrieving ontology entry by _id '{mongo_id}': {e}",
            exc_info=True,
        )
        return None


async def get_ontology_by_regest_id(
    regest_id: str,
    *,
    collection_name: Optional[str] = None,
    db_name: Optional[str] = None,
) -> list[OntologyInDB]:
    """
    Retrieves all ontology entries linked to a specific raw Regest ID.

    Args:
        regest_id (str): The 'id' field from the `RG_raw` collection that this ontology links to.

    Returns:
        List[OntologyInDB]: A list of Pydantic OntologyInDB models.
    """
    if not regest_id:
        logger.warning("Attempted to get ontologies with empty regest_id.")
        return []

    resolved_db_name = db_name or ONTOLOGY_DB_NAME
    resolved_collection_name = collection_name or ONTOLOGY_COLLECTION_NAME
    collection = await get_collection(resolved_db_name, resolved_collection_name)
    if collection is None:
        logger.error(
            f"Failed to get collection '{resolved_collection_name}' for retrieval by regest_id."
        )
        return []

    try:
        cursor = collection.find({"regest_id": regest_id})
        ontology_entries = []
        async for doc in cursor:
            if "_id" in doc and isinstance(doc["_id"], ObjectId):
                doc["_id"] = str(doc["_id"])
            try:
                ontology_entries.append(OntologyInDB(**doc))
            except ValidationError as e:
                logger.error(
                    f"Validation error for OntologyInDB retrieved for regest_id '{regest_id}' (document _id: {doc.get('_id')}): {e}",
                    exc_info=True,
                )
                continue
        logger.info(
            f"Found {len(ontology_entries)} ontology entries for regest_id: {regest_id}"
        )
        return ontology_entries
    except Exception as e:
        logger.error(
            f"Error retrieving ontology entries by regest_id '{regest_id}': {e}",
            exc_info=True,
        )
        return []


async def get_ontology_by_id_and_version(
    regest_id: str,
    version: str,
    *,
    collection_name: Optional[str] = None,
    db_name: Optional[str] = None,
) -> Optional[OntologyInDB]:
    """
    Retrieves a single ontology entry by regest_id and ontology version.

    Args:
        regest_id (str): The 'id' field from the `RG_raw` collection.
        version (str): The version of the ontology snippet.

    Returns:
        Optional[OntologyInDB]: The Pydantic OntologyInDB model if found, None otherwise.
    """
    if not regest_id or not version:
        logger.warning("Attempted to get ontology without regest_id and/or version.")
        return None

    resolved_db_name = db_name or ONTOLOGY_DB_NAME
    resolved_collection_name = collection_name or ONTOLOGY_COLLECTION_NAME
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
                f"Ontology entry not found for regest_id='{regest_id}' and version='{version}'."
            )
            return None

        if "_id" in doc and isinstance(doc["_id"], ObjectId):
            doc["_id"] = str(doc["_id"])

        try:
            ontology = OntologyInDB(**doc)
        except ValidationError as e:
            logger.error(
                f"Validation error for OntologyInDB retrieved for regest_id='{regest_id}', "
                f"version='{version}': {e}",
                exc_info=True,
            )
            return None

        logger.info(
            f"Ontology entry found for regest_id='{regest_id}', version='{version}'."
        )
        return ontology
    except Exception as e:
        logger.error(
            f"Error retrieving ontology entry for regest_id='{regest_id}', "
            f"version='{version}': {e}",
            exc_info=True,
        )
        return None


async def update_ontology(
    regest_id: str,
    version: str,
    updates: dict[str, Any],
    *,
    collection_name: Optional[str] = None,
    annotation_collection_name: Optional[str] = None,
    db_name: Optional[str] = None,
) -> bool:
    """
    Updates an existing ontology entry identified by (regest_id, version).

    Args:
        regest_id (str): The 'id' field from the `RG_raw` collection.
        version (str): The version of the ontology snippet.
        updates (Dict[str, Any]): A dictionary containing the fields to update.
    Returns:
        bool: True if the entry was updated successfully, False otherwise.
    """

    if not regest_id or not version:
        logger.warning("Attempted to update ontology without regest_id and/or version.")
        return False

    if not updates:
        logger.warning(
            f"No updates provided for ontology with regest_id: {regest_id} and version: {version}"
        )
        return False

    immutable_fields = ["regest_id", "created_at", "creator_id"]
    for field in immutable_fields:
        if field in updates:
            logger.warning(
                f"Attempted to change immutable/system-managed field '{field}' for ontology with regest_id: {regest_id} and version: {version}. Ignoring."
            )
            updates.pop(field)

    if not updates:
        logger.warning(
            f"No valid fields to update provided for ontology with regest_id: {regest_id} and version: {version}"
        )
        return False

    resolved_db_name = db_name or ONTOLOGY_DB_NAME
    resolved_collection_name = collection_name or ONTOLOGY_COLLECTION_NAME
    collection = await get_collection(resolved_db_name, resolved_collection_name)
    if collection is None:
        logger.error(
            f"Failed to get collection '{resolved_collection_name}' for update."
        )
        return False

    existing_ontology = await get_ontology_by_id_and_version(
        regest_id,
        version,
        collection_name=resolved_collection_name,
        db_name=resolved_db_name,
    )
    if not existing_ontology:
        return False

    try:
        object_id = ObjectId(existing_ontology.mongo_id)
    except Exception as e:
        logger.error(
            f"Error converting mongo_id '{existing_ontology.mongo_id}' to ObjectId: {e}",
            exc_info=True,
        )
        return False

    update_doc = {"$set": {}}

    # merge existing data with updates for validation
    merged_data = existing_ontology.model_dump(by_alias=False, exclude_none=True)
    merged_data.update(updates)

    try:
        validation_data = {
            k: v for k, v in merged_data.items() if k in OntologyCreate.model_fields
        }

        # cast annotations in annotationlinks if present
        if (
            "annotations" in validation_data
            and validation_data["annotations"] is not None
        ):
            if isinstance(validation_data["annotations"], list):
                links: list[AnnotationLink] = []
                for item in validation_data["annotations"]:
                    if isinstance(item, dict):
                        links.append(AnnotationLink(**item))
                    elif isinstance(item, AnnotationLink):
                        links.append(item)
                    else:
                        raise ValueError(f"Invalid annotation link format: {item}")
                # dump in plain dicts again
                validation_data["annotations"] = [link.model_dump() for link in links]
                await _validate_annotation_links(
                    links,
                    annotation_collection_name=annotation_collection_name,
                    db_name=resolved_db_name,
                )
            else:
                raise ValueError(
                    "Annotations field must be a list of AnnotationLink or dicts."
                )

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

        OntologyCreate(**validation_data)

    except Exception as e:
        logger.error(f"Validation error for ontology update: {e}")
        raise

    for key, value in updates.items():
        if key == "annotations":
            if value is None:
                update_doc["$set"][key] = []
            elif isinstance(value, list):
                valid_links: list[dict[str, Any]] = []
                for item in value:
                    if isinstance(item, dict):
                        valid_links.append(AnnotationLink(**item).model_dump())
                    elif isinstance(item, AnnotationLink):
                        valid_links.append(item.model_dump())
                    else:
                        logger.warning(
                            f"Invalid annotation link format in updates for ontology with regest_id: {regest_id} and version: {version}. Skipping item: {item}"
                        )
                update_doc["$set"][key] = valid_links
            else:
                logger.warning(
                    f"Annotations field in updates must be a list for ontology with regest_id: {regest_id} and version: {version}. Skipping update for this field."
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
                    f"Dependency field in updates must be a dict or GenerationDependency for ontology with regest_id: {regest_id} and version: {version}. Skipping update for this field."
                )
                continue
        else:
            # abox, tbox, explanation, ontology_name, etc.
            update_doc["$set"][key] = value
    if not update_doc["$set"]:
        logger.warning(
            f"No valid fields to update after processing for ontology with regest_id: {regest_id} and version: {version}"
        )
        return False

    try:
        result = await collection.update_one({"_id": object_id}, update_doc)

        if result.modified_count > 0:
            logger.info(
                f"Ontology entry with regest_id: {regest_id} and version: {version} updated successfully."
            )
            return True
        else:
            logger.info(
                f"Ontology entry with regest_id: {regest_id} and version: {version} update resulted in no changes."
            )
            return True  # still true as the operation was successful
    except Exception as e:
        logger.error(
            f"Error updating ontology entry with regest_id: {regest_id} and version: {version}: {e}",
            exc_info=True,
        )
        return False


async def delete_ontology(
    mongo_id: str,
    *,
    collection_name: Optional[str] = None,
    db_name: Optional[str] = None,
) -> bool:
    """
    Deletes an ontology entry from the database.

    Args:
        mongo_id (str): The MongoDB ObjectId (as a string) of the entry to delete.

    Returns:
        bool: True if the entry was deleted successfully, False otherwise.
    """
    if not ObjectId.is_valid(mongo_id):
        logger.error(f"Invalid ObjectId format for mongo_id: {mongo_id}")
        return False

    resolved_db_name = db_name or ONTOLOGY_DB_NAME
    resolved_collection_name = collection_name or ONTOLOGY_COLLECTION_NAME
    collection = await get_collection(resolved_db_name, resolved_collection_name)
    if collection is None:
        logger.error(
            f"Failed to get collection '{resolved_collection_name}' for deletion."
        )
        return False

    object_id = ObjectId(mongo_id)
    try:
        result = await collection.delete_one({"_id": object_id})
        if result.deleted_count > 0:
            logger.info(f"Ontology entry '{mongo_id}' deleted successfully.")
            return True
        else:
            logger.warning(
                f"Ontology entry with _id '{mongo_id}' not found for deletion."
            )
            return False
    except Exception as e:
        logger.error(f"Error deleting ontology entry '{mongo_id}': {e}", exc_info=True)
        return False


async def get_all_ontologized_regest_ids(
    *,
    collection_name: Optional[str] = None,
    db_name: Optional[str] = None,
) -> list[str]:
    """
    Retrieves all regest_ids from every entry in the ontologies collection as a list of strings.

    Returns:
        List[str]: A list of regest_id strings.
    """
    resolved_db_name = db_name or ONTOLOGY_DB_NAME
    resolved_collection_name = collection_name or ONTOLOGY_COLLECTION_NAME
    collection = await get_collection(resolved_db_name, resolved_collection_name)
    if collection is None:
        logger.error(
            f"Failed to get collection '{resolved_collection_name}' for retrieving all regest_ids."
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
            f"Error in retrieving RegestIDs for all entries from {resolved_collection_name} collection: {e}",
            exc_info=True,
        )
        return []


async def get_mongo_ids_by_regest_id_raw(
    regest_id: str,
    *,
    collection_name: Optional[str] = None,
    db_name: Optional[str] = None,
) -> list[str]:
    """
    Retrieves MongoDB ObjectIds for all ontology entries linked to a specific raw Regest ID,
    without attempting Pydantic model validation. This is useful for deleting malformed entries.

    Args:
        regest_id (str): The 'id' field from the `RG_raw` collection that this ontology links to.

    Returns:
        List[str]: A list of MongoDB ObjectIds (as strings) of the matching entries.
    """
    if not regest_id:
        logger.warning("Attempted to get raw mongo_ids for empty regest_id.")
        return []

    resolved_db_name = db_name or ONTOLOGY_DB_NAME
    resolved_collection_name = collection_name or ONTOLOGY_COLLECTION_NAME
    collection = await get_collection(resolved_db_name, resolved_collection_name)
    if collection is None:
        logger.error(
            f"Failed to get collection '{resolved_collection_name}' for raw _id retrieval."
        )
        return []

    try:
        cursor = collection.find({"regest_id": regest_id}, {"_id": 1})
        mongo_ids = []
        async for doc in cursor:
            if "_id" in doc and isinstance(doc["_id"], ObjectId):
                mongo_ids.append(str(doc["_id"]))
        logger.info(f"Found {len(mongo_ids)} raw mongo_ids for regest_id: {regest_id}")
        return mongo_ids
    except Exception as e:
        logger.error(
            f"Error retrieving raw mongo_ids by regest_id '{regest_id}': {e}",
            exc_info=True,
        )
        return []

async def get_ontology_by_fulltext(
    context: Any, query: dict, page: int, page_size: int, scoring_option: str,
) -> Optional[list[dict[str, Any]]]:
    """
    Retrieves ontology entries matching a fulltext search query.

    Args:
        query: The search query AST produced by query_to_mongodb.
        page: The page number to retrieve.
        page_size: The number of results per page.

    Returns:
        A list of matching ontology entries with their search scores, or None if the
        query is empty, pagination is invalid, the collection is unavailable, or the
        search fails.
    """
    if not query:
        logger.warning("Attempted to get ontology entries with empty fulltext query.")
        return None

    if page < 1 or page_size < 1:
        logger.warning(
            "Attempted to get ontology entries with invalid pagination values: "
            f"page={page}, page_size={page_size}."
        )
        return None

    collection = await get_collection(
        ONTOLOGY_DB_NAME, context.ontology_collection
    )
    if collection is None:
        logger.error(
            "Failed to get collection '%s' for fulltext retrieval.",
            context.ontology_collection,
        )
        return None

    try:
        search_query = query_to_mongodb(
            query,
            path=["ontology_name", "explanation", "abox", "tbox"],
            scoring_option=scoring_option,
        )
        offset = (page - 1) * page_size

        pipeline = [
            {
                "$search": {
                    "index": "ontology_search",
                    **search_query,
                }
            },
            {
                "$project": {
                    "_id": 1,
                    "regest_id": 1,
                    "version": 1,
                    "type": 1,
                    "score": {"$meta": "searchScore"},
                }
            },
            {"$skip": offset},
            {"$limit": page_size},
        ]

        cursor = await collection.aggregate(pipeline)
        results = await cursor.to_list(length=None)

        if results:
            logger.info(f"Fulltext ontology search returned {len(results)} matches.")
            return results

        logger.info("No ontology fulltext matches found for query: %s", query)
        return None
    except Exception as e:
        logger.error(
            f"Error retrieving ontology entries by fulltext query '{query}': {e}",
            exc_info=True,
        )
        return None

async def count_ontology_by_fulltext(context: Any, query: dict) -> Optional[int]:
    """
    Counts ontology entries matching a fulltext search query.

    Args:
        query: The MongoDB Atlas Search query AST produced by query_to_mongodb.

    Returns:
        The number of matching ontology entries, or None if the query is empty,
        the collection is unavailable, or the search fails.
    """
    if not query:
        logger.warning("Attempted to count ontology entries with empty fulltext query.")
        return None

    collection = await get_collection(
        ONTOLOGY_DB_NAME, context.ontology_collection
    )
    if collection is None:
        logger.error(
            "Failed to get collection '%s' for fulltext count.",
            context.ontology_collection,
        )
        return None

    try:
        search_query = query_to_mongodb(
            query,
            path=["ontology_name", "explanation", "abox", "tbox"],
        )
        count_pipeline = [
            {
                "$search": {
                    "index": "ontology_search",
                    **search_query,
                }
            },
            {"$count": "total"},
        ]

        count_cursor = await collection.aggregate(count_pipeline)
        count_result = await count_cursor.to_list(length=None)

        total = count_result[0]["total"] if count_result else 0
        logger.info("Fulltext ontology count query returned %s matches.", total)
        return total
    except Exception as e:
        logger.error(
            f"Error counting ontology entries by fulltext query '{query}': {e}",
            exc_info=True,
        )
        return None

async def get_regests_with_annotations(
    context: Any,
    query: dict,
    header_annotation_labels: list[str],
    subentry_annotation_labels: list[str],
    page: int,
    page_size: int,
    scoring_option: str,
) -> tuple[list[dict[str, Any]], int]:
    """
    Retrieves paginated raw regests and the total number of matching results.

    Searches annotation labels in the branch-specific collection from ``context``.
    When labels are provided, their regest IDs filter the raw-regest Atlas Search.
    If ``query`` is empty, at least one annotation label is required and only the
    annotation label search is performed.

    Returns:
        A tuple of the current page's results and the total number of combined matches.
    """
    has_annotation_labels = bool(
        header_annotation_labels or subentry_annotation_labels
    )
    if not query and not has_annotation_labels:
        logger.warning(
            "Attempted to get Regest entries with annotations using an empty fulltext query."
        )
        return [], 0

    if page < 1 or page_size < 1:
        logger.warning(
            "Attempted to get Regest entries with annotations using invalid pagination "
            f"values: page={page}, page_size={page_size}."
        )
        return [], 0

    try:
        label_queries = []
        if header_annotation_labels:
            label_queries.extend(
                list_to_mongodb(
                    [
                        {"type": "phrase", "value": label}
                        for label in header_annotation_labels
                    ],
                    path=["header_entities.type"],
                    scoring_option=scoring_option,
                )["compound"]["must"]
            )
        if subentry_annotation_labels:
            label_queries.extend(
                list_to_mongodb(
                    [
                        {"type": "phrase", "value": label}
                        for label in subentry_annotation_labels
                    ],
                    path=["subentry_entities.type"],
                    scoring_option=scoring_option,
                )["compound"]["must"]
            )

        label_results = []
        if label_queries:
            annotation_collection = await get_collection(
                annotated.ANNOTATED_DB_NAME, context.annotation_collection
            )
            if annotation_collection is None:
                logger.error(
                    "Failed to get collection '%s' for annotation label search.",
                    context.annotation_collection,
                )
                return [], 0

            label_query = {"compound": {"must": label_queries}}
            label_pipeline = [
                {
                    "$search": {
                        "index": "annotation_label_search",
                        **label_query,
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
            label_cursor = await annotation_collection.aggregate(label_pipeline)
            label_results = await label_cursor.to_list(length=None)

        logger.info("Annotation label search returned %s matches.", len(label_results))

        label_scores: dict[str, float] = {}
        for label_result in label_results:
            regest_id = label_result.get("regest_id")
            if regest_id is None:
                continue
            label_score = label_result["score"]
            label_scores[regest_id] = max(
                label_scores.get(regest_id, label_score), label_score
            )

        fulltext_results = []
        if query:
            if label_queries and not label_scores:
                logger.info("No regests match the requested annotation labels.")
                return [], 0

            collection = await get_collection(
                rg_raw.RG_RAW_DB_NAME, rg_raw.RG_RAW_COLLECTION_NAME
            )
            if collection is None:
                logger.error(
                    f"Failed to get collection '{rg_raw.RG_RAW_COLLECTION_NAME}' "
                    "for fulltext retrieval."
                )
                return [], 0

            search_query = rg_raw.query_to_mongodb(
                query,
                path=["header", "subentries"],
                scoring_option=scoring_option,
            )
            if label_queries:
                search_query = {
                    "compound": {
                        "must": [search_query],
                        "filter": [
                            {
                                "in": {
                                    "path": "id",
                                    "value": sorted(label_scores),
                                }
                            }
                        ],
                    }
                }

            pipeline = [
                {
                    "$search": {
                        "index": "regest_raw_search",
                        **search_query,
                    }
                },
                {
                    "$project": {
                        "_id": 0,
                        "id": 1,
                        "score": {"$meta": "searchScore"},
                    }
                },
            ]
            cursor = await collection.aggregate(pipeline)
            fulltext_results = await cursor.to_list(length=None)

            if not fulltext_results:
                logger.info("No fulltext regest matches found for query: %s", query)
                return [], 0

        combined_results = []
        if query:
            for fulltext_result in fulltext_results:
                regest_id = fulltext_result["id"]
                if not label_queries:
                    combined_results.append(dict(fulltext_result))
                elif regest_id in label_scores:
                    combined_result = dict(fulltext_result)
                    # Transitional scoring: sum the full-text and annotation scores.
                    combined_result["score"] += label_scores[regest_id]
                    combined_results.append(combined_result)
        else:
            combined_results = [
                {"id": regest_id, "score": score}
                for regest_id, score in label_scores.items()
            ]

        total = len(combined_results)
        offset = (page - 1) * page_size
        paginated_results = combined_results[offset : offset + page_size]
        return paginated_results, total
    except Exception as e:
        logger.error(
            f"Error retrieving regests with annotations for fulltext query '{query}': {e}",
            exc_info=True,
        )
        return [], 0


async def specific_annotation_search(
    context: Any,
    query: dict | None,
    header_labels: list[str],
    header_values: list[str],
    subentry_labels: list[str],
    subentry_values: list[str],
    page: int,
    page_size: int,
    scoring_option: str = "constant",
) -> tuple[list[dict[str, Any]], int]:
    """Search annotation labels and values, then optionally filter by regest text."""
    has_header_annotations = bool(header_labels or header_values)
    has_subentry_annotations = bool(subentry_labels or subentry_values)
    has_annotation_filters = has_header_annotations or has_subentry_annotations

    if not query and not has_annotation_filters:
        logger.warning(
            "Attempted specific annotation search without a query or annotation filters."
        )
        return [], 0

    if page < 1 or page_size < 1:
        logger.warning(
            "Attempted specific annotation search using invalid pagination values: "
            "page=%s, page_size=%s.",
            page,
            page_size,
        )
        return [], 0

    if len(header_labels) != len(header_values) or len(subentry_labels) != len(
        subentry_values
    ):
        logger.warning(
            "Specific annotation search requires one value for each header and "
            "subentry label."
        )
        return [], 0

    try:
        annotation_queries = []
        annotation_match_queries = []
        for labels, values, path in (
            (header_labels, header_values, "header_entities"),
            (subentry_labels, subentry_values, "subentry_entities"),
        ):
            for label, value in zip(labels, values):
                annotation_queries.extend(
                    list_to_mongodb(
                        [{"type": "phrase", "value": label}],
                        path=[f"{path}.type"],
                        scoring_option=scoring_option,
                    )["compound"]["must"]
                )
                annotation_queries.extend(
                    list_to_mongodb(
                        [{"type": "phrase", "value": value}],
                        path=[f"{path}.value"],
                        scoring_option=scoring_option,
                    )["compound"]["must"]
                )
                annotation_match_queries.append(
                    {
                        path: {
                            "$elemMatch": {
                                "type": {
                                    "$regex": re.escape(label),
                                    "$options": "i",
                                },
                                "value": {
                                    "$regex": re.escape(value),
                                    "$options": "i",
                                },
                            }
                        }
                    }
                )

        annotation_scores: dict[str, float] = {}
        if annotation_queries:
            annotation_collection = await get_collection(
                annotated.ANNOTATED_DB_NAME, context.annotation_collection
            )
            if annotation_collection is None:
                logger.error(
                    "Failed to get collection '%s' for specific annotation search.",
                    context.annotation_collection,
                )
                return [], 0

            annotation_cursor = await annotation_collection.aggregate(
                [
                    {
                        "$search": {
                            "index": "annotation_label_search",
                            "compound": {"must": annotation_queries},
                        }
                    },
                    {"$match": {"$and": annotation_match_queries}},
                    {
                        "$project": {
                            "_id": 0,
                            "regest_id": 1,
                            "score": {"$meta": "searchScore"},
                        }
                    },
                ]
            )
            annotation_results = await annotation_cursor.to_list(length=None)
            for annotation_result in annotation_results:
                regest_id = annotation_result.get("regest_id")
                if regest_id is None:
                    continue
                score = annotation_result["score"]
                annotation_scores[regest_id] = max(
                    annotation_scores.get(regest_id, score), score
                )

        fulltext_results = []
        if query:
            if annotation_queries and not annotation_scores:
                logger.info("No regests match the requested specific annotations.")
                return [], 0

            collection = await get_collection(
                rg_raw.RG_RAW_DB_NAME, rg_raw.RG_RAW_COLLECTION_NAME
            )
            if collection is None:
                logger.error(
                    "Failed to get collection '%s' for fulltext retrieval.",
                    rg_raw.RG_RAW_COLLECTION_NAME,
                )
                return [], 0

            search_query = rg_raw.query_to_mongodb(
                query,
                path=["header", "subentries"],
                scoring_option=scoring_option,
            )
            if annotation_queries:
                search_query = {
                    "compound": {
                        "must": [search_query],
                        "filter": [
                            {
                                "in": {
                                    "path": "id",
                                    "value": sorted(annotation_scores),
                                }
                            }
                        ],
                    }
                }

            raw_cursor = await collection.aggregate(
                [
                    {
                        "$search": {
                            "index": "regest_raw_search",
                            **search_query,
                        }
                    },
                    {
                        "$project": {
                            "_id": 0,
                            "id": 1,
                            "score": {"$meta": "searchScore"},
                        }
                    },
                ]
            )
            fulltext_results = await raw_cursor.to_list(length=None)

        if query:
            combined_results = []
            for fulltext_result in fulltext_results:
                regest_id = fulltext_result["id"]
                combined_result = dict(fulltext_result)
                if annotation_queries:
                    if regest_id not in annotation_scores:
                        continue
                    combined_result["score"] += annotation_scores[regest_id]
                combined_results.append(combined_result)
        else:
            combined_results = [
                {"id": regest_id, "score": score}
                for regest_id, score in annotation_scores.items()
            ]

        total = len(combined_results)
        offset = (page - 1) * page_size
        return combined_results[offset : offset + page_size], total
    except Exception as e:
        logger.error(
            "Error retrieving regests with specific annotations for query '%s': %s",
            query,
            e,
            exc_info=True,
        )
        return [], 0


async def get_ontologies_with_annotations(
    context: Any,
    query: dict,
    header_annotation_labels: list[str],
    subentry_annotation_labels: list[str],
    page: int,
    page_size: int,
    scoring_option: str,
) -> tuple[list[dict[str, Any]], int]:
    has_annotation_labels = bool(
        header_annotation_labels or subentry_annotation_labels
    )
    if not query and not has_annotation_labels:
        return [], 0
    if page < 1 or page_size < 1:
        logger.warning(
            "Attempted to get ontologies with annotations using invalid pagination "
            "values: page=%s, page_size=%s.",
            page,
            page_size,
        )
        return [], 0

    try:
        label_queries = []
        if header_annotation_labels:
            label_queries.extend(
                list_to_mongodb(
                    [
                        {"type": "phrase", "value": label}
                        for label in header_annotation_labels
                    ],
                    path=["header_entities.type"],
                    scoring_option=scoring_option,
                )["compound"]["must"]
            )
        if subentry_annotation_labels:
            label_queries.extend(
                list_to_mongodb(
                    [
                        {"type": "phrase", "value": label}
                        for label in subentry_annotation_labels
                    ],
                    path=["subentry_entities.type"],
                    scoring_option=scoring_option,
                )["compound"]["must"]
            )

        ontology_results = []
        if query:
            ontology_collection = await get_collection(
                ONTOLOGY_DB_NAME, context.ontology_collection
            )
            if ontology_collection is None:
                logger.error(
                    "Failed to get collection '%s' for fulltext retrieval.",
                    context.ontology_collection,
                )
                return [], 0

            ontology_query = query_to_mongodb(
                query,
                path=["ontology_name", "explanation", "abox", "tbox"],
                scoring_option=scoring_option,
            )
            ontology_cursor = await ontology_collection.aggregate(
                [
                    {
                        "$search": {
                            "index": "ontology_search",
                            **ontology_query,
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
            )
            ontology_results = await ontology_cursor.to_list(length=None)
            if not ontology_results:
                logger.info("No fulltext ontology matches found for query: %s", query)
                return [], 0

        annotation_scores: dict[str, float] = {}
        if label_queries:
            annotation_collection = await get_collection(
                annotated.ANNOTATED_DB_NAME, context.annotation_collection
            )
            if annotation_collection is None:
                logger.error(
                    "Annotation collection '%s' is unavailable.",
                    context.annotation_collection,
                )
                return [], 0

            annotation_cursor = await annotation_collection.aggregate(
                [
                    {
                        "$search": {
                            "index": "annotation_label_search",
                            "compound": {"must": label_queries},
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
            )
            annotation_results = await annotation_cursor.to_list(length=None)
            for annotation_result in annotation_results:
                regest_id = annotation_result.get("regest_id")
                if regest_id is None:
                    continue
                score = annotation_result["score"]
                annotation_scores[regest_id] = max(
                    annotation_scores.get(regest_id, score), score
                )

            logger.info("Annotation label search returned %s matches.", len(annotation_results))

        combined_results = []
        if query:
            for ontology_result in ontology_results:
                regest_id = ontology_result.get("regest_id")
                if not label_queries:
                    combined_results.append(dict(ontology_result))
                elif regest_id in annotation_scores:
                    combined_result = dict(ontology_result)
                    # Transitional scoring: sum the ontology and annotation scores.
                    combined_result["score"] += annotation_scores[regest_id]
                    combined_results.append(combined_result)
        else:
            combined_results = [
                {"regest_id": regest_id, "score": score}
                for regest_id, score in annotation_scores.items()
            ]

        total = len(combined_results)
        offset = (page - 1) * page_size
        return combined_results[offset : offset + page_size], total
    except Exception as e:
        logger.error(
            "Error retrieving ontologies with annotations for fulltext query '%s': %s",
            query,
            e,
            exc_info=True,
        )
        return [], 0


if __name__ == "__main__":
    import asyncio

    async def main():
        print("\n--- Executing deletion logic ---")
        to_delete_regest_ids = sorted(
            list(set(["10300057", "10300057", "10300057", "10300057", "10300630"]))
        )

        for regest_id_to_process in to_delete_regest_ids:
            print(f"\nProcessing deletion for regest_id: {regest_id_to_process}")
            mongo_ids_to_delete_for_this_regest = await get_mongo_ids_by_regest_id_raw(
                regest_id_to_process
            )

            if not mongo_ids_to_delete_for_this_regest:
                logger.info(
                    f"No ontology entries (or valid mongo_ids) found for regestID: {regest_id_to_process}. Skipping deletion for this ID."
                )
                continue

            for mongo_id_to_delete in mongo_ids_to_delete_for_this_regest:
                res = await delete_ontology(mongo_id_to_delete)
                logger.info(
                    f"Entry mongoID: {mongo_id_to_delete}, regestID: {regest_id_to_process} deleted: {res}"
                )

        print("\n--- Verifying remaining ontologies after deletion ---")
        entries_after_deletion = await get_all_ontologized_regest_ids()
        print(f"Remaining ontologized regest_ids: {entries_after_deletion}")
        await close_mongo_client()

    asyncio.run(main())
