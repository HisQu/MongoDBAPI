# flask_mongo.py
import logging
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Dict, Any, Union
from bson import ObjectId
from pydantic import BaseModel, Field, EmailStr, field_validator, ConfigDict
from werkzeug.security import generate_password_hash, check_password_hash
from jose import jwt, JWTError
import os
import sys
from dotenv import load_dotenv

script_dir = os.path.dirname(__file__)
project_root = os.path.abspath(os.path.join(script_dir, ".."))
sys.path.insert(0, project_root)
from .database_connector import get_collection

load_dotenv()

logger = logging.getLogger(__name__)

JWT_SECRET = os.getenv("JWT_SECRET", "please-change-me")
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRES = timedelta(minutes=30)
REFRESH_TOKEN_EXPIRES = timedelta(days=30)
USER_DB_NAME = os.getenv("MONGO_DB", "UserData")
USER_COLLECTION_NAME = os.getenv("USER_COLLECTION", "flask_mongo")


class ChatMessage(BaseModel):
    """Pydantic model for a single chat message."""

    assistant_type: str = Field(
        ..., description="e.g., 'Ontology Designer', 'OWL Translator'"
    )
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    role: str = Field(..., description="'user' or 'assistant'")
    message: str


class UserBase(BaseModel):
    """Base Pydantic model for user data."""

    username: str = Field(min_length=3, max_length=50)
    email: EmailStr


class UserCreate(UserBase):
    """Pydantic model for creating a new user, including password."""

    password: str = Field(min_length=8)

    @field_validator("password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        """
        Validates password strength.
        Additional checks can be added here (e.g., requires digits, uppercase, symbols).
        """
        if not any(char.isdigit() for char in v):
            raise ValueError("Password must contain at least one digit.")
        if not any(char.isupper() for char in v):
            raise ValueError("Password must contain at least one uppercase letter.")
        if not any(not char.isalnum() for char in v):
            raise ValueError("Password must contain at least one special character.")
        return v


class UserLogin(BaseModel):
    """Pydantic model for user login requests."""

    identifier: str = Field(..., description="Username or Email")
    password: str


class UserInDB(UserBase):
    """Pydantic model representing a user as stored in MongoDB."""

    id: str = Field(alias="_id")
    password_hash: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_login: Optional[datetime] = None
    chat_history: List[ChatMessage] = []
    created_ontologies: List[str] = []
    created_annotations: List[str] = []

    model_config = ConfigDict(
        populate_by_name=True,
        json_encoders={ObjectId: str, datetime: lambda dt: dt.isoformat()},
        arbitrary_types_allowed=True,
    )


def create_token(
    identity: str, token_type: str, expires_delta: Optional[timedelta] = None
) -> str:
    """
    Creates a JWT token (access or refresh).

    Args:
        identity (str): The user's identifier (e.g., user ID).
        token_type (str): Type of token, e.g., "access" or "refresh".
        expires_delta (timedelta | None): Duration until token expires.

    Returns:
        str: The encoded JWT token.
    """
    to_encode: Dict[str, Any] = {"sub": identity, "type": token_type}
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + ACCESS_TOKEN_EXPIRES

    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, JWT_SECRET, algorithm=JWT_ALGORITHM)
    return encoded_jwt


async def validate_token(token: str) -> Optional[Dict[str, Any]]:
    """
    Asynchronously validates a JWT token and checks if the user exists.

    Args:
        token (str): The JWT token string.

    Returns:
        Optional[Dict[str, Any]]: The decoded token payload if valid, None otherwise.
    """
    if not token:
        logger.warning("Attempted to validate empty token.")
        return None

    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = payload.get("sub")

        if not user_id:
            logger.warning("Token decoded but 'sub' (user_id) claim is missing.")
            return None

        user_doc = await get_user_by_id(user_id)

        if user_doc and str(user_doc.id) == user_id:
            logger.info(f"✅ Token for user {user_id} is valid and user exists.")
            return payload
        else:
            logger.warning(
                f"❌ Token invalid: User ID {user_id} from token not found or mismatch in DB."
            )
            return None
    except JWTError as e:
        logger.warning(f"🔥 JWT validation failed: {e}")
        return None
    except Exception as e:
        logger.error(f"🔥 Unexpected error during token validation: {e}", exc_info=True)
        return None


async def add_user(user_data: UserCreate) -> Optional[str]:
    """
    Creates a new user in the database.
    Hashes the password before storing.

    Args:
        user_data (UserCreate): Pydantic model containing user details.

    Returns:
        Optional[str]: The MongoDB ObjectId (as a string) of the created user, or None on failure.
    """
    collection = await get_collection(USER_DB_NAME, USER_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"❌ Failed to get collection '{USER_COLLECTION_NAME}' for user creation."
        )
        return None

    existing_user = await collection.find_one(
        {"$or": [{"username": user_data.username}, {"email": user_data.email}]}
    )
    if existing_user:
        if existing_user.get("username") == user_data.username:
            logger.warning(
                f"Attempted to create user with duplicate username: {user_data.username}"
            )
            raise ValueError(f"Username '{user_data.username}' already exists.")
        if existing_user.get("email") == user_data.email:
            logger.warning(
                f"Attempted to create user with duplicate email: {user_data.email}"
            )
            raise ValueError(f"Email '{user_data.email}' already exists.")

    try:
        hashed_password = generate_password_hash(user_data.password)
        user_doc = {
            "username": user_data.username,
            "email": user_data.email,
            "password_hash": hashed_password,
            "created_at": datetime.now(timezone.utc),
            "last_login": datetime.now(timezone.utc),
            "chat_history": [],
            "created_ontologies": [],
            "created_annotations": [],
        }

        result = await collection.insert_one(user_doc)
        if result.inserted_id:
            logger.info(f"✅ User created with ID: {result.inserted_id}")
            return str(result.inserted_id)
        else:
            logger.error("❌ User creation failed, no ID returned.")
            return None
    except ValueError as ve:
        logger.error(f"Validation error during user creation: {ve}")
        raise
    except Exception as e:
        logger.error(f"🔥 Error creating user: {e}", exc_info=True)
        return None


async def get_user_by_id(user_id: str) -> Optional[UserInDB]:
    """
    Retrieves a user by their MongoDB ObjectId.

    Args:
        user_id (str): The MongoDB ObjectId (as a string) of the user.

    Returns:
        Optional[UserInDB]: The Pydantic UserInDB model if found, None otherwise.
    """
    if not user_id:
        logger.warning("Attempted to get user with empty user_id.")
        return None

    collection = await get_collection(USER_DB_NAME, USER_COLLECTION_NAME)
    if collection is None:
        logger.error("❌ Database collection not found for user ID retrieval.")
        return None

    try:
        if not ObjectId.is_valid(user_id):
            logger.error(f"❌ Invalid ObjectId format for user_id: {user_id}")
            return None

        object_id = ObjectId(user_id)
        user_data = await collection.find_one({"_id": object_id})

        if user_data:
            logger.info(f"✅ User found with ID: {user_id}")
            if "_id" in user_data and isinstance(user_data["_id"], ObjectId):
                user_data["_id"] = str(user_data["_id"])
            return UserInDB(**user_data)
        else:
            logger.info(f"🔍 User not found with ID: {user_id}")
            return None
    except Exception as e:
        logger.error(
            f"🔥 Error retrieving user with ID '{user_id}': {e}", exc_info=True
        )
        return None


async def get_user_by_username_or_email(identifier: str) -> Optional[UserInDB]:
    """
    Retrieves a user by their username or email address.

    Args:
        identifier (str): The username or email of the user.

    Returns:
        Optional[UserInDB]: The Pydantic UserInDB model if found, None otherwise.
    """
    if not identifier:
        logger.warning("Attempted to get user with empty identifier.")
        return None

    collection = await get_collection(USER_DB_NAME, USER_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"❌ Failed to get collection '{USER_COLLECTION_NAME}' for user retrieval."
        )
        return None

    try:
        user_data = await collection.find_one(
            {"$or": [{"email": identifier}, {"username": identifier}]}
        )
        if user_data:
            logger.info(f"✅ User found by identifier: {identifier}")
            if "_id" in user_data and isinstance(user_data["_id"], ObjectId):
                user_data["_id"] = str(user_data["_id"])
            return UserInDB(**user_data)
        else:
            logger.info(f"🔍 No user found with identifier: {identifier}")
            return None
    except Exception as e:
        logger.error(
            f"🔥 Error retrieving user by identifier '{identifier}': {e}",
            exc_info=True,
        )
        return None


async def update_user(user_id: str, updates: Dict[str, Any]) -> bool:
    """
    Updates an existing user's data.

    Args:
        user_id (str): The MongoDB ObjectId (as a string) of the user to update.
        updates (Dict[str, Any]): A dictionary containing the fields to update.
                                   Sensitive fields like 'password' will be hashed.

    Returns:
        bool: True if the user was updated successfully, False otherwise.
    """
    if not ObjectId.is_valid(user_id):
        logger.error(f"❌ Invalid ObjectId format for user_id: {user_id}")
        return False
    if not updates:
        logger.warning(f"No updates provided for user_id: {user_id}")
        return False

    collection = await get_collection(USER_DB_NAME, USER_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"❌ Failed to get collection '{USER_COLLECTION_NAME}' for user update."
        )
        return False

    object_id = ObjectId(user_id)
    update_doc = {"$set": {}}

    if "password" in updates:
        try:
            UserCreate(
                username="temp", email="temp@example.com", password=updates["password"]
            )
            update_doc["$set"]["password_hash"] = generate_password_hash(
                updates["password"]
            )
            logger.info(f"Password for user {user_id} will be updated and hashed.")
        except ValueError as ve:
            logger.error(
                f"Password strength validation failed for user {user_id}: {ve}"
            )
            raise
        del updates["password"]

    for key, value in updates.items():
        if key in ["username", "email", "last_login"]:
            update_doc["$set"][key] = value

    try:
        result = await collection.update_one({"_id": object_id}, update_doc)
        if result.matched_count == 0:
            logger.warning(f"🔍 User with ID '{user_id}' not found for update.")
            return False
        if result.modified_count > 0:
            logger.info(f"✅ User '{user_id}' updated successfully.")
            return True
        else:
            logger.info(
                f"User '{user_id}' found but no changes applied (modified_count=0)."
            )
            return False
    except Exception as e:
        logger.error(f"🔥 Error updating user '{user_id}': {e}", exc_info=True)
        return False


async def delete_user(user_id: str) -> bool:
    """
    Deletes a user from the database.

    Args:
        user_id (str): The MongoDB ObjectId (as a string) of the user to delete.

    Returns:
        bool: True if the user was deleted successfully, False otherwise.
    """
    if not ObjectId.is_valid(user_id):
        logger.error(f"❌ Invalid ObjectId format for user_id: {user_id}")
        return False

    collection = await get_collection(USER_DB_NAME, USER_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"❌ Failed to get collection '{USER_COLLECTION_NAME}' for user deletion."
        )
        return False

    object_id = ObjectId(user_id)
    try:
        result = await collection.delete_one({"_id": object_id})
        if result.deleted_count > 0:
            logger.info(f"✅ User '{user_id}' deleted successfully.")
            return True
        else:
            logger.warning(f"🔍 User with ID '{user_id}' not found for deletion.")
            return False
    except Exception as e:
        logger.error(f"🔥 Error deleting user '{user_id}': {e}", exc_info=True)
        return False


async def add_chat_message(user_id: str, message: ChatMessage) -> bool:
    """
    Adds a new chat message to a user's chat history.

    Args:
        user_id (str): The MongoDB ObjectId (as a string) of the user.
        message (ChatMessage): The chat message to add.

    Returns:
        bool: True if the message was added, False otherwise.
    """
    if not ObjectId.is_valid(user_id):
        logger.error(f"❌ Invalid ObjectId format for user_id: {user_id}")
        return False

    collection = await get_collection(USER_DB_NAME, USER_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"❌ Failed to get collection '{USER_COLLECTION_NAME}' to add chat message."
        )
        return False

    object_id = ObjectId(user_id)
    try:
        result = await collection.update_one(
            {"_id": object_id}, {"$push": {"chat_history": message.model_dump()}}
        )
        if result.modified_count > 0:
            logger.info(f"✅ Chat message added for user {user_id}.")
            return True
        else:
            logger.warning(f"🔍 User {user_id} not found or chat message not added.")
            return False
    except Exception as e:
        logger.error(
            f"🔥 Error adding chat message for user {user_id}: {e}", exc_info=True
        )
        return False


async def add_created_ontology_link(user_id: str, ontology_id: str) -> bool:
    """
    Adds a link to a newly created ontology in the user's document.

    Args:
        user_id (str): The MongoDB ObjectId (as a string) of the user.
        ontology_id (str): The MongoDB ObjectId (as a string) of the created ontology.

    Returns:
        bool: True if the link was added, False otherwise.
    """
    if not ObjectId.is_valid(user_id) or not ObjectId.is_valid(ontology_id):
        logger.error(
            f"❌ Invalid ObjectId format for user_id: {user_id} or ontology_id: {ontology_id}"
        )
        return False

    collection = await get_collection(USER_DB_NAME, USER_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"❌ Failed to get collection '{USER_COLLECTION_NAME}' to add ontology link."
        )
        return False

    object_id = ObjectId(user_id)
    try:
        result = await collection.update_one(
            {"_id": object_id}, {"$addToSet": {"created_ontologies": ontology_id}}
        )
        if result.matched_count == 0:
            logger.error(
                f"❌ User not found with ID '{user_id}' when trying to add ontology link."
            )
            return False

        if result.modified_count == 0:
            logger.warning(
                f"⚠️ User '{user_id}' found, but ontology list was not modified (ID '{ontology_id}' may already exist?)."
            )
            # This case is unlikely for a brand new ontology, but we'll log it.
            return False

        logger.info(
            f"✅ Successfully linked ontology '{ontology_id}' to user '{user_id}'."
        )
        return True
    except Exception as e:
        logger.error(
            f"🔥 Error adding ontology link for user {user_id}: {e}", exc_info=True
        )
        return False


async def add_created_annotation_link(user_id: str, annotation_id: str) -> bool:
    """
    Adds a link to a newly created annotation in the user's document.

    Args:
        user_id (str): The MongoDB ObjectId (as a string) of the user.
        annotation_id (str): The MongoDB ObjectId (as a string) of the created annotation.

    Returns:
        bool: True if the link was added, False otherwise.
    """
    if not ObjectId.is_valid(user_id) or not ObjectId.is_valid(annotation_id):
        logger.error(
            f"❌ Invalid ObjectId format for user_id: {user_id} or annotation_id: {annotation_id}"
        )
        return False

    collection = await get_collection(USER_DB_NAME, USER_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"❌ Failed to get collection '{USER_COLLECTION_NAME}' to add annotation link."
        )
        return False

    object_id = ObjectId(user_id)
    try:
        result = await collection.update_one(
            {"_id": object_id}, {"$addToSet": {"created_annotations": annotation_id}}
        )
        if result.modified_count > 0:
            logger.info(f"✅ Annotation link {annotation_id} added to user {user_id}.")
            return True
        else:
            logger.info(
                f"User {user_id} not found or annotation link {annotation_id} already exists."
            )
            return False
    except Exception as e:
        logger.error(
            f"🔥 Error adding annotation link for user {user_id}: {e}", exc_info=True
        )
        return False

async def update_last_login(user_id: str, last_login_time: datetime) -> None:
    """
    Updates the last_login timestamp for a user.

    Args:
        user_id (str): The MongoDB ObjectId (as a string) of the user.
        last_login_time (datetime): The datetime object representing the last login time.
    """
    if not user_id: 
        logger.warning("Update of last login not possible without userID.")
        return 

    try:
        success = await update_user(user_id, {"last_login": last_login_time})
        if success:
            logger.info(f"✅ User {user_id} last_login updated to {last_login_time.isoformat()}")
        else:
            logger.warning(f"❌ Failed to update last_login for user {user_id}.")
    except Exception as e: 
        logger.error(f"🔥 Unexpected error during last_login update for user {user_id}: {e}", exc_info=True)

async def get_chat_history_by_session_id(user_id: str, session_id: str) -> List[ChatMessage]:
    """
    Retrieves all chat messages for a specific user and conversation session.

    Args:
        user_id (str): The MongoDB ObjectId (as a string) of the user.
        session_id (str): The unique identifier for the conversation session.

    Returns:
        List[ChatMessage]: A list of ChatMessage objects for the given session, ordered by timestamp.
    """
    if not ObjectId.is_valid(user_id):
        logger.error(f"❌ Invalid ObjectId format for user_id: {user_id}")
        return []
    if not session_id:
        logger.warning("Attempted to get chat history with empty session_id.")
        return []

    collection = await get_collection(USER_DB_NAME, USER_COLLECTION_NAME)
    if collection is None:
        logger.error(
            f"❌ Failed to get collection '{USER_COLLECTION_NAME}' to retrieve chat history."
        )
        return []

    object_id = ObjectId(user_id)
    try:
        user_doc = await collection.find_one(
            {"_id": object_id},
            {"chat_history": {"$elemMatch": {"session_id": session_id}}} 
        )

        if user_doc and 'chat_history' in user_doc and user_doc['chat_history']:
            session_messages = [
                ChatMessage(**msg) for msg in user_doc['chat_history']
                if msg.get('session_id') == session_id
            ]
            session_messages.sort(key=lambda m: m.timestamp)
            logger.info(f"✅ Retrieved {len(session_messages)} chat messages for user {user_id} and session {session_id}.")
            return session_messages
        else:
            logger.info(f"🔍 No chat history found for user {user_id} with session ID {session_id}.")
            return []
    except Exception as e:
        logger.error(
            f"🔥 Error retrieving chat history for user {user_id} and session {session_id}: {e}", exc_info=True
        )
        return []


if __name__ == "__main__":
    import asyncio

    async def main():
        try:
            print("\n--- Testing User Creation ---")
            new_user_data = UserCreate(
                username="testuser",
                email="test@example.com",
                password="SecurePassword123!",
            )
            user_id = await add_user(new_user_data)
            if user_id:
                print(f"Created user with ID: {user_id}")
                print("\n--- Testing User Retrieval by ID ---")
                fetched_user = await get_user_by_id(user_id)
                if fetched_user:
                    print(f"Fetched user: {fetched_user.model_dump_json(indent=2)}")
                else:
                    print("User not found by ID.")

                print("\n--- Testing User Retrieval by Username/Email ---")
                fetched_user_by_email = await get_user_by_username_or_email(
                    "test@example.com"
                )
                if fetched_user_by_email:
                    print(f"Fetched user by email: {fetched_user_by_email.username}")

                print("\n--- Testing User Update ---")
                update_success = await update_user(
                    user_id, {"email": "updated_test@example.com"}
                )
                print(f"User update success: {update_success}")
                updated_user = await get_user_by_id(user_id)
                if updated_user:
                    print(f"Updated user email: {updated_user.email}")

                print("\n--- Testing Add Chat Message ---")
                chat_msg = ChatMessage(
                    assistant_type="Ontology Designer", role="user", message="Hello!"
                )
                msg_added = await add_chat_message(user_id, chat_msg)
                print(f"Chat message added: {msg_added}")
                fetched_user_after_chat = await get_user_by_id(user_id)
                if fetched_user_after_chat and fetched_user_after_chat.chat_history:
                    print(
                        f"User chat history: {fetched_user_after_chat.chat_history[0].message}"
                    )

                print("\n--- Testing Add Ontology Link ---")
                dummy_ontology_id = str(ObjectId())
                link_added = await add_created_ontology_link(user_id, dummy_ontology_id)
                print(f"Ontology link added: {link_added}")
                fetched_user_after_ontology_link = await get_user_by_id(user_id)
                if (
                    fetched_user_after_ontology_link
                    and fetched_user_after_ontology_link.created_ontologies
                ):
                    print(
                        f"User created ontologies: {fetched_user_after_ontology_link.created_ontologies}"
                    )

                print("\n--- Testing User Deletion ---")
                delete_success = await delete_user(user_id)
                print(f"User deletion success: {delete_success}")
                deleted_user = await get_user_by_id(user_id)
                print(
                    f"User still exists after deletion attempt: {deleted_user is not None}"
                )

            else:
                print("Failed to create user.")
        except ValueError as ve:
            print(f"Operation failed due to validation error: {ve}")
        except Exception as e:
            print(f"An unexpected error occurred: {e}")
        finally:
            from database_connector import close_mongo_client

            await close_mongo_client()

    asyncio.run(main())
