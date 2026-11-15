import logging
from datetime import datetime, timezone
from typing import Optional, Any, Literal
from bson import ObjectId
from pydantic import BaseModel, Field, ConfigDict
import sys
import os
import json
from pymongo.errors import DuplicateKeyError

script_dir = os.path.dirname(__file__)
project_root = os.path.abspath(os.path.join(script_dir, ".."))
sys.path.insert(0, project_root)
from .database_connector import get_collection
from .database_connector import close_mongo_client
from mongodbapi_search.convert_query import query_to_mongodb

logger = logging.getLogger(__name__)

RG_RAW_DB_NAME = os.getenv("MONGO_DB", "UserData")
RG_RAW_COLLECTION_NAME = os.getenv("RG_RAW_COLLECTION", "RG_raw")
ANNOTATED_COLLECTION_NAME = os.getenv("ANNOTATION_COLLECTION", "annotations")


class RegestRawCreate(BaseModel):
    """Pydantic model for creating a new raw Regest entry."""

    id: str = Field(
        ...,
        description="Unique string identifier for the Regest entry (e.g., '10301020')",
    )
    header: str = Field(..., description="The main header text of the Regest")
    subentries: list[str] = Field(
        ..., description="An array of sub-entries for the Regest"
    )
    resolved_header: Optional[str] = Field(None, description="Header with abbreviations resolved")
    resolved_subentries: Optional[list[str]] = Field(None, description="Subentries with abbreviations resolved")


class RegestRawInDB(RegestRawCreate):
    """Pydantic model representing a raw Regest entry as stored in MongoDB."""

    mongo_id: str = Field(alias="_id")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    model_config = ConfigDict(
        populate_by_name=True,
        arbitrary_types_allowed=True,
    )


async def get_unannotated_regests_paginated(
    page: int = 1, page_size: int = 50
) -> dict[str, Any]:
    """
    Retrieves a paginated list of raw Regest entries that have no corresponding annotations.

    This function uses a MongoDB aggregation pipeline to perform a "left join" from
    the raw regests collection to the annotated collection and filters for those
    raw regests that do not have a match.

    Args:
        page (int): The page number to retrieve.
        page_size (int): The number of items per page.

    Returns:
        Dict[str, Any]: A dictionary containing the paginated results, including
                        'items', 'total', 'page', 'page_size', and 'has_next'.
    """
    raw_collection = await get_collection(RG_RAW_DB_NAME, RG_RAW_COLLECTION_NAME)
    if raw_collection is None:
        logger.error(
            f"Failed to get collection '{RG_RAW_COLLECTION_NAME}' for retrieval."
        )
        return {
            "items": [],
            "total": 0,
            "page": page,
            "page_size": page_size,
            "has_next": False,
        }
    
    offset = (page - 1) * page_size

    # This pipeline finds raw regests that do NOT have a matching annotation.
    # It's the same logic used in your app.py endpoint.
    pipeline_base = [
        # Performs a left join to the annotations collection
        {
            "$lookup": {
                "from": ANNOTATED_COLLECTION_NAME,
                "let": {"rid": "$id"},
                "pipeline": [
                    # Matches documents where the annotation's regest_id equals the raw regest's id
                    {"$match": {"$expr": {"$eq": ["$regest_id", "$$rid"]}}},
                    # Optimization: we only need to know if at least one exists
                    {"$limit": 1},
                ],
                "as": "annotations_join",
            }
        },
        # Filters to include only documents where the join result array is empty
        {"$match": {"annotations_join": {"$size": 0}}},
    ]
    
    # --- Create pipeline to get the paginated data ---
    data_pipeline = pipeline_base + [
        {"$sort": {"id": 1}},
        {"$skip": offset},
        {"$limit": page_size},
        # Ensure we only return fields defined in the Regest model
        {"$project": {"annotations_join": 0}},
    ]

    # --- Create a separate pipeline to get the total count efficiently ---
    count_pipeline = pipeline_base + [{"$count": "total_count"}]
    
    try:
        # Execute both queries concurrently for better performance
        data_cursor = raw_collection.aggregate(data_pipeline)
        count_cursor = raw_collection.aggregate(count_pipeline)
        
        page_docs = await data_cursor.to_list(length=page_size)
        count_result = await count_cursor.to_list(length=1)
        
        total = count_result[0]["total_count"] if count_result else 0
        items = [RegestRawInDB(**doc) for doc in page_docs]

        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "has_next": (offset + len(items)) < total,
        }
    except Exception as e:
        logger.error(f"Error retrieving unannotated regests: {e}", exc_info=True)
        return {
            "items": [], "total": 0, "page": page, "page_size": page_size, "has_next": False
        }

async def count_regests_by_fulltext(
    context: Any,
    query: dict,
    regest_type: Literal["annotated", "raw", "ontology"] | None,
) -> Optional[int]:
    """
    Counts regest-text matches, optionally restricted to annotated or ontologized IDs.

    Args:
        context: Branch context with annotation and ontology collection names.
        query (dict): The MongoDB Atlas Search query AST produced by query_to_mongodb.
        regest_type: ``None`` or ``"raw"`` counts all raw regests; ``"annotated"``
            and ``"ontology"`` restrict the count to IDs found in the matching
            branch collection.

    Returns:
        The number of matching regests, or None if the query/type is invalid, a
        required collection is unavailable, or the search fails.
    """
    if not query:
        logger.warning("Attempted to count Regest raw entries with empty fulltext query.")
        return None

    if regest_type not in (None, "annotated", "raw", "ontology"):
        logger.warning("Unsupported regest type for fulltext count: %s", regest_type)
        return None

    collection = await get_collection(RG_RAW_DB_NAME, RG_RAW_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"Failed to get collection '{RG_RAW_COLLECTION_NAME}' for Regest Count by fulltext."
        )
        return None

    try:
        search_query = query_to_mongodb(
            query,
            path=None if regest_type in (None, "raw") else ["header", "subentries"],
        )

        search_pipeline = [
            {
                "$search": {
                    "index": "regest_raw_search",
                    **search_query,
                }
            },
            {"$project": {"_id": 0, "id": 1}},
        ]

        if regest_type in (None, "raw"):
            count_pipeline = [
                {
                    "$search": {
                        "index": "regest_raw_search",
                        **search_query,
                    }
                },
                {"$count": "total"},
            ]
            count_cursor = await collection.aggregate(count_pipeline)
            count_result = await count_cursor.to_list(length=None)
            total = count_result[0]["total"] if count_result else 0
            logger.info(
                "Fulltext regest count query returned %s matches (type=%s).",
                total,
                regest_type or "raw",
            )
            return total

        raw_cursor = await collection.aggregate(search_pipeline)
        raw_results = await raw_cursor.to_list(length=None)
        if not raw_results:
            logger.info("No fulltext regest matches found for query: %s", query)
            return 0

        if regest_type == "annotated":
            scoped_collection_name = context.annotation_collection
        else:
            scoped_collection_name = context.ontology_collection

        scoped_collection = await get_collection(RG_RAW_DB_NAME, scoped_collection_name)
        if scoped_collection is None:
            logger.error(
                "Failed to get collection '%s' for %s regest count.",
                scoped_collection_name,
                regest_type,
            )
            return None

        scoped_cursor = scoped_collection.find({}, {"regest_id": 1, "_id": 0})
        scoped_regest_ids = {
            document["regest_id"]
            async for document in scoped_cursor
            if document.get("regest_id") is not None
        }
        matching_regest_ids = {
            result["id"]
            for result in raw_results
            if result.get("id") in scoped_regest_ids
        }
        total = len(matching_regest_ids)
        logger.info("Fulltext %s regest count query returned %s matches.", regest_type, total)
        return total
    except Exception as e:
        logger.error(
            f"Error counting Regest raw entries by fulltext query '{query}': {e}",
            exc_info=True,
        )
        return None

async def get_regests_by_fulltext(query: dict, page: int, page_size: int, scoring_option: str,) -> Optional[list[dict[str, Any]]]:
    """
    Retrieves raw regests matching a fulltext search query.

    Args:
        query (dict): The MongoDB Atlas Search query AST produced by query_to_mongodb.
        page (int): The page number to retrieve.
        page_size (int): The number of results per page.

    Returns:
        Optional[list[dict[str, Any]]]: A list of matching regests, or None if no query
        is provided, the collection is unavailable, or the search fails.
    """
    if not query:
        logger.warning("Attempted to get Regest raw entries with empty fulltext query.")
        return None

    if page < 1 or page_size < 1:
        logger.warning(
            "Attempted to get Regest raw entries with invalid pagination values: "
            f"page={page}, page_size={page_size}."
        )
        return None

    collection = await get_collection(RG_RAW_DB_NAME, RG_RAW_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"Failed to get collection '{RG_RAW_COLLECTION_NAME}' for fulltext retrieval."
        )
        return None

    try:
        search_query = query_to_mongodb(
            query, path=None, scoring_option=scoring_option
        )

        logger.info("DEBUG: %s", search_query)

        offset = (page - 1) * page_size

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
                    "score": { "$meta": "searchScore" }
                }
            },
            {"$skip": offset},
            {"$limit": page_size},
        ]

        cursor = await collection.aggregate(pipeline)
        results = await cursor.to_list(length=None)

        if results:
            logger.info(f"Fulltext regest search returned {len(results)} matches.")
            return results

        logger.info("No fulltext matches found for query: %s", query)
        return None
    except Exception as e:
        logger.error(
            f"Error retrieving Regest raw entries by fulltext query '{query}': {e}",
            exc_info=True,
        )
        return None

async def add_regest_raw(regest_data: RegestRawCreate) -> Optional[str]:
    """
    Adds a new raw Regest entry to the database.

    Args:
        regest_data (RegestRawCreate): Pydantic model containing raw Regest details.

    Returns:
        Optional[str]: The MongoDB ObjectId (as a string) of the created entry, or None on failure.
    """
    collection = await get_collection(RG_RAW_DB_NAME, RG_RAW_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"Failed to get collection '{RG_RAW_COLLECTION_NAME}' for Regest creation."
        )
        return None

    if await collection.find_one({"id": regest_data.id}):
        logger.warning(f"Attempted to add duplicate Regest with id: {regest_data.id}")
        raise ValueError(f"Regest with id '{regest_data.id}' already exists.")

    try:
        regest_doc = regest_data.model_dump(by_alias=True, exclude_none=True)
        regest_doc["created_at"] = datetime.now(timezone.utc)

        result = await collection.insert_one(regest_doc)
        if result.inserted_id:
            logger.info(f"Regest raw entry created with ID: {result.inserted_id}")
            return str(result.inserted_id)
        else:
            logger.error("Regest raw entry creation failed, no ID returned.")
            return None
    except DuplicateKeyError:
        logger.warning(f"Attempted to add duplicate Regest with id: {regest_data.id}")
        raise ValueError(f"Regest with id '{regest_data.id}' already exists.")
    except ValueError as ve:
        logger.error(f"Validation error during Regest raw creation: {ve}")
        raise
    except Exception as e:
        logger.error(f"Error creating Regest raw entry: {e}", exc_info=True)
        return None


async def get_regest_raw_by_mongo_id(mongo_id: str) -> Optional[RegestRawInDB]:
    """
    Retrieves a raw Regest entry by its MongoDB ObjectId (_id).

    Args:
        mongo_id (str): The MongoDB ObjectId (as a string) of the entry.

    Returns:
        Optional[RegestRawInDB]: The Pydantic RegestRawInDB model if found, None otherwise.
    """
    if not mongo_id:
        logger.warning("Attempted to get Regest raw with empty mongo_id.")
        return None

    collection = await get_collection(RG_RAW_DB_NAME, RG_RAW_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"Failed to get collection '{RG_RAW_COLLECTION_NAME}' for retrieval."
        )
        return None

    try:
        if not ObjectId.is_valid(mongo_id):
            logger.error(f"Invalid ObjectId format for mongo_id: {mongo_id}")
            return None

        object_id = ObjectId(mongo_id)
        regest_data = await collection.find_one({"_id": object_id})

        if regest_data:
            logger.info(f"Regest raw entry found with _id: {mongo_id}")
            if "_id" in regest_data and isinstance(regest_data["_id"], ObjectId):
                regest_data["_id"] = str(regest_data["_id"])
            return RegestRawInDB(**regest_data)
        else:
            logger.info(f"Regest raw entry not found with _id: {mongo_id}")
            return None
    except Exception as e:
        logger.error(
            f"Error retrieving Regest raw entry by _id '{mongo_id}': {e}",
            exc_info=True,
        )
        return None


async def get_regest_raw_by_regest_id(regest_id: str) -> Optional[RegestRawInDB]:
    """
    Retrieves a raw Regest entry by its custom 'id' field.

    Args:
        regest_id (str): The custom string ID of the Regest entry.

    Returns:
        Optional[RegestRawInDB]: The Pydantic RegestRawInDB model if found, None otherwise.
    """
    if not regest_id:
        logger.warning("Attempted to get Regest raw with empty regest_id.")
        return None

    collection = await get_collection(RG_RAW_DB_NAME, RG_RAW_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"Failed to get collection '{RG_RAW_COLLECTION_NAME}' for retrieval by custom id."
        )
        return None

    try:
        regest_data = await collection.find_one({"id": regest_id})

        if regest_data:
            logger.info(f"Regest raw entry found with custom id: {regest_id}")
            if "_id" in regest_data and isinstance(regest_data["_id"], ObjectId):
                regest_data["_id"] = str(regest_data["_id"])
            return RegestRawInDB(**regest_data)
        else:
            logger.info(f"Regest raw entry not found with custom id: {regest_id}")
            return None
    except Exception as e:
        logger.error(
            f"Error retrieving Regest raw entry by custom id '{regest_id}': {e}",
            exc_info=True,
        )
        return None


async def get_regest_header_and_subentry(regest_id: str, subentry_index: int) -> Optional[dict[str, Any]]:
    """
    Retrieves the header and a specific subentry from a raw regest entry.

    Args:
        regest_id (str): The custom string ID of the regest entry.
        subentry_index (int): The index of the subentry to retrieve (0-based).

    Returns:
        Dictionary containing the header and subentry, or None if not found.
        Format: {"header": str, "subentry": str, "regest_id": str}
    """
    if not regest_id:
        logger.warning("Attempted to get Regest with empty regest_id.")
        return None

    regest = await get_regest_raw_by_regest_id(regest_id)
    if not regest:
        logger.info(f"Regest with id {regest_id} not found.")
        return None

    if subentry_index >= len(regest.subentries):
        logger.warning(
            f"Subentry index {subentry_index} not in range of {len(regest.subentries)} entries."
        )
        return None

    try:
        result = {
            "regest_id": regest_id,
            "header": regest.header,
            "subentry": regest.subentries[subentry_index]
        }
        logger.info(f"Successfully retrieved header and subentry {subentry_index} for regest {regest_id}")
        return result
    except Exception as e:
        logger.error(
            f"Error retrieving header and subentry for regest '{regest_id}': {e}", exc_info=True,
        )
        return None


async def update_regest_raw(mongo_id: str, updates: dict[str, Any]) -> bool:
    """
    Updates an existing raw Regest entry.

    Args:
        mongo_id (str): The MongoDB ObjectId (as a string) of the Regest entry to update.
        updates (Dict[str, Any]): A dictionary containing the fields to update.

    Returns:
        bool: True if the entry was updated successfully, False otherwise.
    """
    if not ObjectId.is_valid(mongo_id):
        logger.error(f"Invalid ObjectId format for mongo_id: {mongo_id}")
        return False
    if not updates:
        logger.warning(f"No updates provided for Regest raw with mongo_id: {mongo_id}")
        return False

    collection = await get_collection(RG_RAW_DB_NAME, RG_RAW_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"Failed to get collection '{RG_RAW_COLLECTION_NAME}' for update."
        )
        return False

    object_id = ObjectId(mongo_id)
    update_doc = {"$set": {}}

    existing_regest = await get_regest_raw_by_mongo_id(mongo_id)
    if not existing_regest:
        logger.warning(
            f"Regest raw with _id '{mongo_id}' not found for update validation."
        )
        return False

    merged_data = existing_regest.model_dump(by_alias=False, exclude_none=True)

    if "id" in updates and updates["id"] != merged_data["id"]:
        logger.warning(
            f"Attempted to change immutable 'id' field for Regest {mongo_id}. Ignoring change for 'id'."
        )
        updates.pop("id", None)
    merged_data.update(updates)

    try:
        RegestRawCreate(
            **{
                k: v
                for k, v in merged_data.items()
                if k in RegestRawCreate.model_fields
            }
        )
    except ValueError as ve:
        logger.error(f"Validation error for Regest raw update: {ve}")
        raise

    for key, value in updates.items():
        if key == "id":
            continue
        update_doc["$set"][key] = value

    if not update_doc["$set"]:
        logger.warning(
            f"No valid fields to update provided for Regest raw with mongo_id: {mongo_id}"
        )
        return False

    try:
        result = await collection.update_one({"_id": object_id}, update_doc)
        if result.matched_count == 0:
            logger.warning(f"Regest raw with _id '{mongo_id}' not found for update.")
            return False
        if result.modified_count > 0:
            logger.info(f"Regest raw entry '{mongo_id}' updated successfully.")
            return True
        else:
            logger.info(
                f"Regest raw entry '{mongo_id}' found but no changes applied (modified_count=0)."
            )
            return False
    except Exception as e:
        logger.error(
            f"Error updating Regest raw entry '{mongo_id}': {e}", exc_info=True
        )
        return False


async def delete_regest_raw(mongo_id: str) -> bool:
    """
    Deletes a raw Regest entry from the database.

    Args:
        mongo_id (str): The MongoDB ObjectId (as a string) of the entry to delete.

    Returns:
        bool: True if the entry was deleted successfully, False otherwise.
    """
    if not ObjectId.is_valid(mongo_id):
        logger.error(f"Invalid ObjectId format for mongo_id: {mongo_id}")
        return False

    collection = await get_collection(RG_RAW_DB_NAME, RG_RAW_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"Failed to get collection '{RG_RAW_COLLECTION_NAME}' for deletion."
        )
        return False

    object_id = ObjectId(mongo_id)
    try:
        result = await collection.delete_one({"_id": object_id})
        if result.deleted_count > 0:
            logger.info(f"Regest raw entry '{mongo_id}' deleted successfully.")
            return True
        else:
            logger.warning(
                f"Regest raw entry with _id '{mongo_id}' not found for deletion."
            )
            return False
    except Exception as e:
        logger.error(
            f"Error deleting Regest raw entry '{mongo_id}': {e}", exc_info=True
        )
        return False


if __name__ == "__main__":
    import asyncio

    async def main():

        result = await get_regest_header_and_subentry("10300057", 1)
        if result:
            print(result)

    asyncio.run(main())