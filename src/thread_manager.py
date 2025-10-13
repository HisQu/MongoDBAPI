import logging
from datetime import datetime, timezone
import time
from typing import List, Optional, Dict, Any
from bson import ObjectId
from pydantic import BaseModel, Field, ConfigDict
import os
import sys
import json
import asyncio

script_dir = os.path.dirname(__file__)
project_root = os.path.abspath(os.path.join(script_dir, ".."))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from src.database_connector import get_collection, close_mongo_client
from src import flask_mongo

logger = logging.getLogger(__name__)

THREAD_DB_NAME = os.getenv("MONGO_DB", "UserData")
THREAD_COLLECTION_NAME = os.getenv("THREAD_COLLECTION", "threads")


class Metainfo(BaseModel):
    userID: str = Field(...)
    registerID: str = Field(...)
    state: str = Field(...)  # "initial", "curated", "error"
    model: str = Field(...)
    created_at: datetime = Field(...)


class Thread(BaseModel):
    metainfo: Metainfo
    chat_content: Dict[str, Dict[str, str]] = Field(...)  # time and message


async def createThread(userID: str, registerID: str, model) -> Optional[str]:
    collection = await get_collection(THREAD_DB_NAME, THREAD_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"Failed to get collection '{THREAD_COLLECTION_NAME}' for Thread creation."
        )
        return None

    try:
        metainfo = Metainfo(
            userID=userID,
            registerID=registerID,
            state="initial",
            model=model,
            created_at=datetime.now(timezone.utc),
        )
        thread = Thread(metainfo=metainfo, chat_content={})

        result = await collection.insert_one(thread.model_dump())
        if result.inserted_id:
            logger.info(f"Thread entry created with ID: {result.inserted_id}")
            return str(result.inserted_id)
        else:
            logger.error("Thread entry creation failed, no ID returned.")
            return None
    except Exception as e:
        logger.error(f"Error creating Thread entry: {e}", exc_info=True)
        return None


async def get_thread_by_id(mongo_id: str) -> Optional[Dict]:
    if not mongo_id:
        logger.warning("Attempted to get thread with empty mongo_id.")
        return None

    collection = await get_collection(THREAD_DB_NAME, THREAD_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"Failed to get collection '{THREAD_COLLECTION_NAME}' for retrieval."
        )
        return None

    try:
        if not ObjectId.is_valid(mongo_id):
            logger.error(f"Invalid ObjectId format for mongo_id: {mongo_id}")
            return None

        object_id = ObjectId(mongo_id)
        thread_data = await collection.find_one({"_id": object_id})
        if thread_data:
            logger.info(f"Entry for _id: {mongo_id} found.")
            return thread_data
    except Exception as e:
        logger.error(
            f"Error retrieving thread entry by _id '{mongo_id}': {e}",
            exc_info=True,
        )
        return None


async def add_message(mongo_id: str, agent: str, message: str):
    if not mongo_id:
        logger.warning("Attempted to get thread with empty mongo_id.")
        return None
    collection = await get_collection(THREAD_DB_NAME, THREAD_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"Failed to get collection '{THREAD_COLLECTION_NAME}' for Thread creation."
        )
        return None

    try:
        if not ObjectId.is_valid(mongo_id):
            logger.error(f"Invalid ObjectId format for mongo_id: {mongo_id}")
            return None

        object_id = ObjectId(mongo_id)
        result = await collection.update_one(
            {"_id": object_id},
            {
                "$set": {
                    f"chat_content.{datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")}": {
                        agent: message
                    }
                }
            },
        )

        if result.modified_count == 1:
            logger.info(f"Successfully added message to thread {mongo_id}.")
            return True
        else:
            logger.warning(f"Could not find or update thread with _id: {mongo_id}.")
            return False
    except Exception as e:
        logger.error(
            f"Error adding message to thread entry by _id '{mongo_id}': {e}",
            exc_info=True,
        )
        return None


async def update_state(mongo_id, new_state):
    if not mongo_id:
        logger.warning("Attempted to get thread with empty mongo_id.")
        return None
    collection = await get_collection(THREAD_DB_NAME, THREAD_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"Failed to get collection '{THREAD_COLLECTION_NAME}' for Thread creation."
        )
        return None

    if new_state == "initial" or new_state == "curated" or new_state == "error":
        try:
            if not ObjectId.is_valid(mongo_id):
                logger.error(f"Invalid ObjectId format for mongo_id: {mongo_id}")
                return None

            object_id = ObjectId(mongo_id)
            result = await collection.update_one(
                {"_id": object_id}, {"$set": {"state": new_state}}
            )
            if result.modified_count == 1:
                logger.info(f"Successfully updated thread state to thread {mongo_id}.")
                return True
            else:
                logger.warning(f"Could not find or update thread with _id: {mongo_id}.")
                return False

        except Exception as e:
            logger.error(
                f"Error updating state to thread entry by _id '{mongo_id}': {e}",
                exc_info=True,
            )
            return None
    else:
        raise ValueError(
            "New state to update not valid. Must either be 'inital', 'curated' or 'error'"
        )


async def delete_thread(mongo_id):
    if not mongo_id:
        logger.warning("Attempted to get thread with empty mongo_id.")
        return None
    collection = await get_collection(THREAD_DB_NAME, THREAD_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"Failed to get collection '{THREAD_COLLECTION_NAME}' for Thread creation."
        )
        return None
    
    try:
        if not ObjectId.is_valid(mongo_id):
            logger.error(f"Invalid ObjectId format for mongo_id: {mongo_id}")
            return None

        object_id = ObjectId(mongo_id)
        result = await collection.delete_one({'_id': object_id})

        if result.deleted_count == 1:
            logger.info(f"Successfully deleted thread {mongo_id}.")
            return True
        else:
            logger.warning(f"Could not find or update thread with _id: {mongo_id}.")
            return False
    
    except Exception as e:
            logger.error(
                f"Error deleting thread entry by _id '{mongo_id}': {e}",
                exc_info=True,
            )
            return None



async def main():
    """Main method to run the test operations."""
    thread_id = None
    try:
        # 1. Create a new thread
        print("\n--- 1. Testing Thread Creation ---")
        thread_id = await createThread(userID="user_test_123", registerID="reg_abc_456", model="gpt-4-turbo")
        if not thread_id:
            logger.error("Failed to create thread. Aborting test.")
            return

        print(f"Thread created with ID: {thread_id}")

        # 2. Add a couple of messages
        print("\n--- 2. Testing Message Addition ---")
        await add_message(thread_id, agent="user", message="Hello, this is my first message.")
        await asyncio.sleep(1) # Wait a second to ensure a different timestamp
        await add_message(thread_id, agent="assistant", message="Hello! This is a response.")
        
        # 3. Retrieve the thread to verify the content
        print("\n--- 3. Testing Thread Retrieval ---")
        final_thread = await get_thread_by_id(thread_id)
        if final_thread:
            print("Thread retrieved successfully. Final content:")
            print(final_thread)
        else:
            logger.error("Failed to retrieve the final thread.")
            
    finally:
        # 4. Clean up the created thread
        if thread_id:
            print("\n--- 4. Cleaning Up ---")
            await delete_thread(thread_id)
        
        # Close the database connection
        await close_mongo_client()

if __name__ == "__main__":
    asyncio.run(main())