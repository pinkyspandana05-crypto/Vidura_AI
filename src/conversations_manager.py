"""
Conversations Manager for New Database Architecture
Handles conversations, sessions, and messages using PostgreSQL
"""
import logging
import os
from typing import List, Optional, Dict, Any
from uuid import UUID
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
import psycopg

logger = logging.getLogger(__name__)

# Load environment variables
env_path = Path(__file__).parent.parent / ".env"
load_dotenv(env_path, override=True)


class ConversationsManager:
    """
    Manages conversations, sessions, and messages using the new database schema:
    - conversations (conversation_id, title, created_at, updated_at)
    - sessions (session_id, conversation_id, session_number, started_at, ended_at)
    - messages (message_id, conversation_id, session_id, sender_type, message_text, sent_at)
    """

    def __init__(self, connection_string: Optional[str] = None):
        """Initialize Conversations Manager."""
        env_conn_string = os.getenv("POSTGRES_CONNECTION_STRING")
        self.connection_string = connection_string or env_conn_string or "postgresql://postgres:postgres@localhost:5433/New_vidura"
        
        masked_conn = self.connection_string.replace(
            self.connection_string.split("://")[1].split("@")[0],
            "****:****"
        ) if "://" in self.connection_string else self.connection_string
        logger.info(f"[ConversationsManager] Using connection string: {masked_conn}")

    def create_conversation(self, title: str) -> str:
        """Create a new conversation and return its ID."""
        try:
            with psycopg.connect(self.connection_string) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO conversations (title, created_at, updated_at) VALUES (%s, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP) RETURNING conversation_id::text",
                        (title,)
                    )
                    conversation_id = cur.fetchone()[0]
                    conn.commit()
            logger.info(f"[ConversationsManager] Created conversation: {conversation_id}")
            return conversation_id
        except Exception as e:
            logger.error(f"[ConversationsManager] Failed to create conversation: {e}")
            raise

    def create_session(self, conversation_id: str, session_number: int = 1) -> str:
        """Create a new session for a conversation and return its ID."""
        try:
            with psycopg.connect(self.connection_string) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO sessions (conversation_id, session_number, started_at) VALUES (%s::uuid, %s, CURRENT_TIMESTAMP) RETURNING session_id::text",
                        (conversation_id, session_number)
                    )
                    session_id = cur.fetchone()[0]
                    conn.commit()
            logger.info(f"[ConversationsManager] Created session: {session_id}")
            return session_id
        except Exception as e:
            logger.error(f"[ConversationsManager] Failed to create session: {e}")
            raise

    def add_message(self, conversation_id: str, session_id: str, sender_type: str, message_text: str) -> str:
        """Add a message to a session. Handles foreign key validation."""
        conn = None
        try:
            conn = psycopg.connect(self.connection_string)
            with conn.cursor() as cur:
                # Verify conversation exists
                cur.execute("SELECT 1 FROM conversations WHERE conversation_id = %s::uuid", (conversation_id,))
                if not cur.fetchone():
                    logger.warning(f"[ConversationsManager] Conversation {conversation_id} not found, creating...")
                    cur.execute(
                        "INSERT INTO conversations (conversation_id, title, created_at, updated_at) VALUES (%s::uuid, %s, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
                        (conversation_id, "Chat Session")
                    )
                
                # Verify session exists
                cur.execute("SELECT 1 FROM sessions WHERE session_id = %s::uuid", (session_id,))
                if not cur.fetchone():
                    logger.warning(f"[ConversationsManager] Session {session_id} not found, creating...")
                    cur.execute(
                        "INSERT INTO sessions (session_id, conversation_id, session_number, started_at) VALUES (%s::uuid, %s::uuid, 1, CURRENT_TIMESTAMP)",
                        (session_id, conversation_id)
                    )
                
                # Now add the message
                cur.execute(
                    "INSERT INTO messages (conversation_id, session_id, sender_type, message_text, sent_at) VALUES (%s::uuid, %s::uuid, %s, %s, CURRENT_TIMESTAMP) RETURNING message_id::text",
                    (conversation_id, session_id, sender_type, message_text)
                )
                message_id = cur.fetchone()[0]
                conn.commit()
                
            logger.info(f"[ConversationsManager] Added {sender_type} message to session {session_id}")
            return message_id
        except Exception as e:
            if conn:
                conn.rollback()
            logger.error(f"[ConversationsManager] Failed to add message: {e}")
            raise
        finally:
            if conn:
                conn.close()

    def get_conversation(self, conversation_id: str) -> Optional[Dict[str, Any]]:
        """Get a conversation by ID."""
        try:
            with psycopg.connect(self.connection_string) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT conversation_id::text, title, created_at, updated_at FROM conversations WHERE conversation_id = %s::uuid",
                        (conversation_id,)
                    )
                    row = cur.fetchone()
                    if row:
                        return {
                            "id": row[0],
                            "title": row[1],
                            "created_at": row[2].isoformat() if row[2] else None,
                            "updated_at": row[3].isoformat() if row[3] else None
                        }
            return None
        except Exception as e:
            logger.error(f"[ConversationsManager] Failed to get conversation: {e}")
            raise

    def get_all_conversations(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Get all conversations."""
        try:
            with psycopg.connect(self.connection_string) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT conversation_id::text, title, created_at, updated_at FROM conversations ORDER BY updated_at DESC LIMIT %s",
                        (limit,)
                    )
                    rows = cur.fetchall()
                    conversations = []
                    for row in rows:
                        conversations.append({
                            "id": row[0],
                            "title": row[1],
                            "created_at": row[2].isoformat() if row[2] else None,
                            "updated_at": row[3].isoformat() if row[3] else None
                        })
            return conversations
        except Exception as e:
            logger.error(f"[ConversationsManager] Failed to get conversations: {e}")
            raise

    def get_conversation_sessions(self, conversation_id: str) -> List[Dict[str, Any]]:
        """Get all sessions for a conversation."""
        try:
            with psycopg.connect(self.connection_string) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT session_id::text, conversation_id::text, session_number, started_at, ended_at FROM sessions WHERE conversation_id = %s::uuid ORDER BY session_number DESC",
                        (conversation_id,)
                    )
                    rows = cur.fetchall()
                    sessions = []
                    for row in rows:
                        sessions.append({
                            "id": row[0],
                            "conversation_id": row[1],
                            "session_number": row[2],
                            "started_at": row[3].isoformat() if row[3] else None,
                            "ended_at": row[4].isoformat() if row[4] else None
                        })
            return sessions
        except Exception as e:
            logger.error(f"[ConversationsManager] Failed to get sessions: {e}")
            raise

    def get_session_messages(self, session_id: str) -> List[Dict[str, Any]]:
        """Get all messages for a session."""
        try:
            with psycopg.connect(self.connection_string) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT message_id::text, conversation_id::text, session_id::text, sender_type, message_text, sent_at FROM messages WHERE session_id = %s::uuid ORDER BY sent_at ASC",
                        (session_id,)
                    )
                    rows = cur.fetchall()
                    messages = []
                    for row in rows:
                        messages.append({
                            "id": row[0],
                            "conversation_id": row[1],
                            "session_id": row[2],
                            "sender_type": row[3],
                            "message_text": row[4],
                            "sent_at": row[5].isoformat() if row[5] else None
                        })
            return messages
        except Exception as e:
            logger.error(f"[ConversationsManager] Failed to get messages: {e}")
            raise

    def get_conversation_messages(self, conversation_id: str, limit: int = 1000) -> List[Dict[str, Any]]:
        """Get all messages for a conversation across all sessions."""
        try:
            with psycopg.connect(self.connection_string) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT message_id::text, conversation_id::text, session_id::text, sender_type, message_text, sent_at FROM messages WHERE conversation_id = %s::uuid ORDER BY sent_at ASC LIMIT %s",
                        (conversation_id, limit)
                    )
                    rows = cur.fetchall()
                    messages = []
                    for row in rows:
                        messages.append({
                            "id": row[0],
                            "conversation_id": row[1],
                            "session_id": row[2],
                            "sender_type": row[3],
                            "message_text": row[4],
                            "sent_at": row[5].isoformat() if row[5] else None
                        })
            return messages
        except Exception as e:
            logger.error(f"[ConversationsManager] Failed to get conversation messages: {e}")
            raise

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        """Get a session by ID."""
        try:
            with psycopg.connect(self.connection_string) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT session_id::text, conversation_id::text, session_number, started_at, ended_at FROM sessions WHERE session_id = %s::uuid",
                        (session_id,)
                    )
                    row = cur.fetchone()
                    if row:
                        return {
                            "id": row[0],
                            "conversation_id": row[1],
                            "session_number": row[2],
                            "started_at": row[3].isoformat() if row[3] else None,
                            "ended_at": row[4].isoformat() if row[4] else None
                        }
            return None
        except Exception as e:
            logger.error(f"[ConversationsManager] Failed to get session: {e}")
            raise

    def update_conversation_title(self, conversation_id: str, title: str) -> bool:
        """Update a conversation title."""
        try:
            with psycopg.connect(self.connection_string) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE conversations SET title = %s, updated_at = CURRENT_TIMESTAMP WHERE conversation_id = %s::uuid",
                        (title, conversation_id)
                    )
                    conn.commit()
            logger.info(f"[ConversationsManager] Updated conversation {conversation_id} title")
            return True
        except Exception as e:
            logger.error(f"[ConversationsManager] Failed to update conversation: {e}")
            raise

    def end_session(self, session_id: str) -> bool:
        """End a session."""
        try:
            with psycopg.connect(self.connection_string) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE sessions SET ended_at = CURRENT_TIMESTAMP WHERE session_id = %s::uuid",
                        (session_id,)
                    )
                    conn.commit()
            logger.info(f"[ConversationsManager] Ended session {session_id}")
            return True
        except Exception as e:
            logger.error(f"[ConversationsManager] Failed to end session: {e}")
            raise

    def delete_conversation(self, conversation_id: str) -> bool:
        """Delete a conversation and all its sessions and messages."""
        try:
            with psycopg.connect(self.connection_string) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "DELETE FROM conversations WHERE conversation_id = %s::uuid",
                        (conversation_id,)
                    )
                    conn.commit()
            logger.info(f"[ConversationsManager] Deleted conversation {conversation_id}")
            return True
        except Exception as e:
            logger.error(f"[ConversationsManager] Failed to delete conversation: {e}")
            raise

    def delete_session(self, session_id: str) -> bool:
        """Delete a session and all its messages."""
        try:
            with psycopg.connect(self.connection_string) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "DELETE FROM sessions WHERE session_id = %s::uuid",
                        (session_id,)
                    )
                    conn.commit()
            logger.info(f"[ConversationsManager] Deleted session {session_id}")
            return True
        except Exception as e:
            logger.error(f"[ConversationsManager] Failed to delete session: {e}")
            raise

    def ensure_conversation_and_session(self, conversation_id: str, session_id: str, title: str = "Chat Session") -> tuple:
        """Ensure both conversation and session exist, creating if necessary."""
        try:
            with psycopg.connect(self.connection_string) as conn:
                with conn.cursor() as cur:
                    # Check and create conversation
                    cur.execute("SELECT 1 FROM conversations WHERE conversation_id = %s::uuid", (conversation_id,))
                    if not cur.fetchone():
                        logger.info(f"[ConversationsManager] Creating conversation {conversation_id}")
                        cur.execute(
                            "INSERT INTO conversations (conversation_id, title, created_at, updated_at) VALUES (%s::uuid, %s, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
                            (conversation_id, title)
                        )
                    
                    # Check and create session
                    cur.execute("SELECT 1 FROM sessions WHERE session_id = %s::uuid", (session_id,))
                    if not cur.fetchone():
                        logger.info(f"[ConversationsManager] Creating session {session_id}")
                        cur.execute(
                            "INSERT INTO sessions (session_id, conversation_id, session_number, started_at) VALUES (%s::uuid, %s::uuid, 1, CURRENT_TIMESTAMP)",
                            (session_id, conversation_id)
                        )
                    
                    conn.commit()
            
            logger.info(f"[ConversationsManager] Ensured conversation {conversation_id} and session {session_id} exist")
            return (conversation_id, session_id)
        except Exception as e:
            logger.error(f"[ConversationsManager] Failed to ensure conversation/session: {e}")
            raise
