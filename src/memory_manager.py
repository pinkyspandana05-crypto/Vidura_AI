"""
Memory Manager for RAG Pipeline with PostgreSQL
Handles conversation history storage and retrieval using LangChain
"""
from __future__ import annotations
import logging
from typing import List, Optional, Dict, Any
import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_postgres import PostgresChatMessageHistory
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage
from langchain_core.chat_history import BaseChatMessageHistory
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool
import psycopg
from uuid import UUID

# Load environment variables from .env file
# Use override=True to replace any existing env vars with .env values
env_path = Path(__file__).parent.parent / ".env"
load_dotenv(env_path, override=True)


logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)


class MemoryManager:
    """
    Manages conversation memory using PostgreSQL backend.
    Provides session-based chat history with context window management.
    """

    def __init__(
        self,
        connection_string: Optional[str] = None,
        table_name: str = "chat_history",
        max_token_limit: int = 2000
    ):
        """Initialize Memory Manager."""
        # Try to get connection string from environment first
        env_conn_string = os.getenv("POSTGRES_CONNECTION_STRING")
        
        # Use provided connection string, or environment variable, or default
        self.connection_string = connection_string or env_conn_string or "postgresql://postgres:postgres@localhost:5433/New_vidura"
        
        # Log the connection string (with password masked for security)
        masked_conn = self.connection_string.replace(
            self.connection_string.split("://")[1].split("@")[0],
            "****:****"
        ) if "://" in self.connection_string else self.connection_string
        logger.info(f"[MemoryManager] Using connection string: {masked_conn}")
        
        self.table_name = table_name
        self.max_token_limit = max_token_limit
        self.db_available = self._setup_database()
        logger.info(f"[MemoryManager] Initialized with table: {table_name}, DB available: {self.db_available}")

    def _setup_database(self) -> bool:
        """Setup database and create tables if they don't exist."""
        try:
            # Use SQLAlchemy for metadata table setup
            engine = create_engine(self.connection_string, poolclass=NullPool, echo=False)
            with engine.connect() as conn:
                conn.execute(text("""
                    CREATE TABLE IF NOT EXISTS session_metadata (
                        session_id TEXT PRIMARY KEY,
                        user_id TEXT DEFAULT 'default_user',
                        title TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        message_count INTEGER DEFAULT 0,
                        metadata JSONB
                    );
                """))
                conn.commit()
            engine.dispose()
            
            # Create chat history table using PostgresChatMessageHistory
            with psycopg.connect(self.connection_string) as conn:
                PostgresChatMessageHistory.create_tables(conn, self.table_name)
            
            logger.info("[MemoryManager] Database setup completed")
            return True
        except Exception as e:
            logger.error(f"[MemoryManager] Database setup failed: {e}")
            return False

    def get_memory_for_session(self, session_id: str, user_id: str = "default_user") -> BaseChatMessageHistory:
        """Get or create a memory instance for a specific session."""
        if not self.db_available:
            logger.warning(f"[MemoryManager] Database not available for session: {session_id}")
            # Return a simple in-memory chat history as fallback
            from langchain_community.chat_message_histories import ChatMessageHistory
            return ChatMessageHistory()
        
        try:
            # Create connection for PostgresChatMessageHistory
            conn = psycopg.connect(self.connection_string)
            chat_history = PostgresChatMessageHistory(
                self.table_name,
                session_id,
                sync_connection=conn
            )
            
            # Ensure session exists in metadata
            self._ensure_session_exists(session_id, user_id)
            
            logger.info(f"[MemoryManager] Retrieved memory for session: {session_id}, user: {user_id}")
            return chat_history
        except Exception as e:
            logger.error(f"[MemoryManager] Failed to get memory for session {session_id}: {e}")
            raise

    def _ensure_session_exists(self, session_id: str, user_id: str = "default_user") -> None:
        """Ensure session exists in metadata table."""
        try:
            engine = create_engine(self.connection_string, poolclass=NullPool)
            with engine.connect() as conn:
                conn.execute(
                    text("""INSERT INTO session_metadata (session_id, user_id, message_count, created_at, updated_at)
                            VALUES (:session_id, :user_id, 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                            ON CONFLICT (session_id) DO NOTHING"""),
                    {"session_id": session_id, "user_id": user_id}
                )
                conn.commit()
            engine.dispose()
        except Exception as e:
            logger.warning(f"[MemoryManager] Failed to ensure session exists: {e}")

    def add_message(self, session_id: str, message: str, is_user: bool = True) -> None:
        """Add a message to the conversation history."""
        conn = None
        try:
            # Create connection WITHOUT autocommit
            conn = psycopg.connect(self.connection_string)
            
            chat_history = PostgresChatMessageHistory(
                self.table_name,
                session_id,
                sync_connection=conn
            )
            
            if is_user:
                chat_history.add_user_message(message)
            else:
                chat_history.add_ai_message(message)
            
            # CRITICAL: Explicit commit
            conn.commit()
            
            logger.info(f"[MemoryManager] {'User' if is_user else 'AI'} message committed to DB for session {session_id}")
            
            self._update_session_metadata(session_id)
            
        except Exception as e:
            if conn:
                conn.rollback()
                logger.error(f"[MemoryManager] Transaction rolled back due to error: {e}")
            raise
        finally:
            if conn:
                conn.close()

    def get_conversation_history(self, session_id: str, limit: Optional[int] = None) -> List[BaseMessage]:
        """Retrieve conversation history for a session."""
        conn = None
        try:
            conn = psycopg.connect(self.connection_string)
            
            chat_history = PostgresChatMessageHistory(
                self.table_name,
                session_id,
                sync_connection=conn
            )
            messages = chat_history.messages
            
            if limit:
                messages = messages[-limit:]
            
            logger.info(f"[MemoryManager] Retrieved {len(messages)} messages for {session_id}")
            return messages
            
        except Exception as e:
            logger.error(f"[MemoryManager] Failed to get history: {e}")
            raise
        finally:
            if conn:
                conn.close()

    def get_formatted_history(self, session_id: str, limit: Optional[int] = 10) -> List[Dict[str, str]]:
        """Get conversation history in a formatted dictionary structure."""
        messages = self.get_conversation_history(session_id, limit)
        formatted = []
        for msg in messages:
            if isinstance(msg, HumanMessage):
                formatted.append({"role": "user", "content": msg.content})
            elif isinstance(msg, AIMessage):
                formatted.append({"role": "assistant", "content": msg.content})
        return formatted

    def clear_session_history(self, session_id: str) -> None:
        """Clear all messages for a specific session."""
        conn = None
        try:
            conn = psycopg.connect(self.connection_string)
            
            chat_history = PostgresChatMessageHistory(
                self.table_name,
                session_id,
                sync_connection=conn
            )
            chat_history.clear()
            
            # Explicit commit
            conn.commit()
            
            engine = create_engine(self.connection_string, poolclass=NullPool)
            with engine.connect() as db_conn:
                db_conn.execute(
                    text("""UPDATE session_metadata 
                            SET message_count = 0, updated_at = CURRENT_TIMESTAMP
                            WHERE session_id = :session_id"""),
                    {"session_id": session_id}
                )
                db_conn.commit()
            engine.dispose()
            
            logger.info(f"[MemoryManager] Cleared history for session: {session_id}")
            
        except Exception as e:
            if conn:
                conn.rollback()
            logger.error(f"[MemoryManager] Failed to clear history: {e}")
            raise
        finally:
            if conn:
                conn.close()

    def delete_session(self, session_id: str) -> bool:
        """Completely delete a session and all its data.
        Returns True if something was deleted, False otherwise.
        """
        try:
            engine = create_engine(self.connection_string, poolclass=NullPool)

            with engine.begin() as conn:
            # Delete messages for the session
                result1 = conn.execute(
                    text(f"DELETE FROM {self.table_name} WHERE session_id::text = :session_id"),
                    {"session_id": str(session_id)}
                )

            # Delete metadata row for the session
                result2 = conn.execute(
                    text("DELETE FROM session_metadata WHERE session_id::text = :session_id"),
                    {"session_id": str(session_id)}
                )

            engine.dispose()

            rows_affected = (result1.rowcount or 0) + (result2.rowcount or 0)
            logger.info(f"[MemoryManager] Deleted {rows_affected} rows for session {session_id}")

            return rows_affected > 0   # True if something was deleted

        except Exception as e:
            logger.error(f"[MemoryManager] Failed to delete session {session_id}: {e}")
            return False




    def _update_session_metadata(self, session_id: str) -> None:
        """Update session metadata after adding messages."""
        try:
            engine = create_engine(self.connection_string, poolclass=NullPool)
            with engine.connect() as conn:
                conn.execute(
                    text("""INSERT INTO session_metadata (session_id, user_id, message_count, updated_at)
                            VALUES (:session_id, 'default_user', 1, CURRENT_TIMESTAMP)
                            ON CONFLICT (session_id) 
                            DO UPDATE SET message_count = session_metadata.message_count + 1,
                                          updated_at = CURRENT_TIMESTAMP"""),
                    {"session_id": session_id}
                )
                conn.commit()
            engine.dispose()
        except Exception as e:
            logger.warning(f"[MemoryManager] Failed to update metadata: {e}")

    def get_session_stats(self, session_id: str) -> Dict[str, Any]:
        """Get statistics for a specific session."""
        try:
            engine = create_engine(self.connection_string, poolclass=NullPool)
            with engine.connect() as conn:
                result = conn.execute(
                    text("""SELECT message_count, created_at, updated_at, metadata
                            FROM session_metadata
                            WHERE session_id = :session_id"""),
                    {"session_id": session_id}
                ).fetchone()
                if result:
                    return {
                        "session_id": session_id,
                        "message_count": result[0],
                        "created_at": result[1].isoformat() if result[1] else None,
                        "updated_at": result[2].isoformat() if result[2] else None,
                        "metadata": result[3] or {}
                    }
            engine.dispose()
            return {"session_id": session_id, "message_count": 0}
        except Exception as e:
            logger.error(f"[MemoryManager] Failed to get session stats: {e}")
            return {"session_id": session_id, "error": str(e)}

    def get_all_sessions(self, user_id: str = "default_user", limit: int = 100) -> Dict[str, Any]:
        """Get all sessions for a user, ordered by most recent first."""
        try:
            engine = create_engine(self.connection_string, poolclass=NullPool)
            with engine.connect() as conn:
                result = conn.execute(
                    text("""
                        SELECT session_id, title, created_at, updated_at, message_count 
                        FROM session_metadata 
                        WHERE user_id = :user_id
                        ORDER BY updated_at DESC
                        LIMIT :limit
                    """),
                    {"user_id": user_id, "limit": limit}
                )
                
                sessions = []
                for row in result:
                    sessions.append({
                        "id": row[0],
                        "title": row[1] or "Chat",
                        "createdAt": row[2].isoformat() if row[2] else None,
                        "updatedAt": row[3].isoformat() if row[3] else None,
                        "messageCount": row[4] or 0
                    })
            engine.dispose()
            
            logger.info(f"[MemoryManager] Retrieved {len(sessions)} sessions for user: {user_id}")
            return {
                "success": True,
                "sessions": sessions,
                "count": len(sessions),
                "user_id": user_id
            }
        except Exception as e:
            logger.error(f"[MemoryManager] Failed to get all sessions: {e}")
            return {
                "success": False,
                "error": str(e),
                "sessions": [],
                "count": 0
            }