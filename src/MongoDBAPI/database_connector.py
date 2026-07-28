import asyncio
import logging
import os
from typing import Any

from dotenv import load_dotenv
from pymongo import AsyncMongoClient

load_dotenv()

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")

_mongo_client: AsyncMongoClient | None = None
_db_cache: dict[str, Any] = {}
_current_loop_id = None


async def get_mongo_client() -> AsyncMongoClient:
    """
    Returns a global AsyncMongoClient instance. Creates a new one if needed or if
    the current event loop is different from when the client was created.
    """
    global _mongo_client, _current_loop_id

    try:
        current_loop = asyncio.get_running_loop()
        current_loop_id = id(current_loop)

        # Check if we need a new client (no client exists or different event loop)
        if _mongo_client is None or _current_loop_id != current_loop_id:
            # Close existing client if it exists
            if _mongo_client is not None:
                try:
                    await _mongo_client.close()
                # !! Driver shutdown can surface backend-specific exceptions.
                except Exception as error:  # noqa: BLE001
                    logger.warning(
                        "Error closing previous MongoDB client (%s).",
                        type(error).__name__,
                    )

            # Clear the database cache since we're creating a new client
            _db_cache.clear()

            logger.info("Attempting to connect to MongoDB.")
            mongo_client = AsyncMongoClient(
                MONGO_URI, serverSelectionTimeoutMS=5000, maxPoolSize=10, minPoolSize=1
            )
            _mongo_client = mongo_client
            _current_loop_id = current_loop_id

            # Test the connection
            await mongo_client.admin.command("ping")
            logger.info("Successfully connected to MongoDB.")

    # !! Connection setup can surface backend-specific driver exceptions.
    except Exception as error:  # noqa: BLE001
        logger.error(
            "Failed to connect to MongoDB (%s).",
            type(error).__name__,
        )
        if _mongo_client:
            try:
                await _mongo_client.close()
            # !! Driver shutdown can surface backend-specific exceptions.
            except Exception as close_error:  # noqa: BLE001
                logger.warning(
                    "Error closing failed MongoDB client (%s).",
                    type(close_error).__name__,
                )
            finally:
                _mongo_client = None
                _current_loop_id = None
        raise RuntimeError("Failed to connect to MongoDB.") from None

    return _mongo_client


async def get_db(db_name: str) -> Any:
    """
    Returns a MongoDB database instance with caching per event loop.
    """
    current_loop_id = id(asyncio.get_running_loop())
    cache_key = f"{current_loop_id}_{db_name}"

    if cache_key not in _db_cache:
        client = await get_mongo_client()
        _db_cache[cache_key] = client[db_name]
        logger.info(
            f"Created database connection for '{db_name}' in event loop {current_loop_id}"
        )

    return _db_cache[cache_key]


async def get_collection(db_name: str, collection_name: str) -> Any:
    """
    Returns a MongoDB collection instance.
    """
    try:
        db = await get_db(db_name)
        collection = db[collection_name]
        logger.debug(
            f"Retrieved collection '{collection_name}' from database '{db_name}'"
        )
        return collection
    # !! Collection access can surface backend-specific driver exceptions.
    except Exception as error:  # noqa: BLE001
        logger.error(
            "Failed to get collection '%s' from database '%s' (%s).",
            collection_name,
            db_name,
            type(error).__name__,
        )
        return None


async def close_mongo_client():
    """
    Closes the global MongoDB client instance.
    """
    global _mongo_client, _current_loop_id

    if _mongo_client is not None:
        try:
            await _mongo_client.close()
            logger.info("MongoDB client closed.")
        # !! Driver shutdown can surface backend-specific exceptions.
        except Exception as error:  # noqa: BLE001
            logger.warning(
                "Error closing MongoDB client (%s).",
                type(error).__name__,
            )
        finally:
            _mongo_client = None
            _current_loop_id = None
            _db_cache.clear()


if __name__ == "__main__":

    async def test_connection():
        try:
            await get_mongo_client()
            logger.info("MongoDB client initialized.")
            db = await get_db("UserData")
            logger.info(f"Test database: {db.name}")
            collection = await get_collection("UserData", "flask_mongo")
            logger.info(f"Test collection: {collection.name}")
        except RuntimeError as e:
            logger.error(f"Test failed: {e}")
        finally:
            await close_mongo_client()

    asyncio.run(test_connection())
