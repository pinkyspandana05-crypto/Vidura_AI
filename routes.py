# routes.py - FINAL CORRECTED VERSION (STRICT RAG POLICY) (patched - enhanced verification)
import time
import logging
import uuid
import re
import datetime
from difflib import SequenceMatcher
from flask import Blueprint, request, jsonify, Response
from src.general_engine import generate_stream as general_stream, SYSTEM_PROMPT as GENERAL_SYSTEM_PROMPT
from src.llama_engine import generate_stream as llama_stream, SYSTEM_PROMPT as DOCUMENT_SYSTEM_PROMPT
from src.retriever import Retriever
from src.memory_manager import MemoryManager
from src.conversations_manager import ConversationsManager
from pathlib import Path
from typing import Final, List, Dict

logger = logging.getLogger(__name__)
routes = Blueprint('routes', __name__)

# Initialize components
retriever = Retriever()
memory_manager = MemoryManager()
conversations_manager = ConversationsManager()

# Keep threshold for potential future logging/metrics, but it no longer controls flow
CONFIDENCE_THRESHOLD = 0.50 

def route_request(mode: str) -> str:
    """Determine routing strategy based on mode"""
    return "two_step_rag" if mode == "document" else "general"

def format_chat_history_for_prompt(history: List[Dict[str, str]], max_messages: int = 5) -> str:
    """
    Format recent chat history into a string for context.
    """
    if not history:
        return ""
    
    # Get recent messages (excluding the current one which will be added separately)
    recent = history[-max_messages:] if len(history) > max_messages else history
    
    formatted_lines = []
    for msg in recent:
        role = "User" if msg["role"] == "user" else "Assistant"
        formatted_lines.append(f"{role}: {msg['content']}")
    
    return "\n".join(formatted_lines)

@routes.route('/chat', methods=['POST'])
def chat():
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "No JSON data provided"}), 400

        # Extract parameters
        question = data.get("message") or data.get("question") or ""
        mode = data.get("mode", "general")
        max_tokens = min(int(data.get("max_tokens", 2048)), 2048)  # Allow up to 2048 tokens for comprehensive responses
        session_id = data.get("session_id", None)
        conversation_id = data.get("conversation_id", None)

        # Require valid session_id - don't silently generate new ones
        if not session_id:
            return jsonify({"error": "session_id is required"}), 400
        
        # Validate session_id is a valid UUID
        try:
            uuid.UUID(session_id)
        except ValueError:
            return jsonify({"error": f"Invalid session_id format (must be UUID): {session_id}"}), 400

        if not question.strip():
            return jsonify({"error": "Question cannot be empty"}), 400

        logger.info(f"[chat] Processing question: {question[:100]}... [mode: {mode}, session: {session_id}]")

        # If conversation_id not provided, try to get it from session or create one
        if not conversation_id:
            try:
                session_data = conversations_manager.get_session(session_id)
                if session_data:
                    conversation_id = session_data.get('conversation_id')
                    logger.info(f"[chat] Found existing conversation {conversation_id} for session")
                else:
                    # Create a new conversation with this session
                    conversation_id = session_id  # Use session_id as conversation_id for simplicity
                    logger.info(f"[chat] Creating new conversation {conversation_id} for session {session_id}")
            except Exception as e:
                logger.warning(f"[chat] Could not get existing conversation: {e}. Creating new one.")
                conversation_id = session_id  # Use session_id as conversation_id

        # Ensure both conversation and session exist in database
        try:
            conversations_manager.ensure_conversation_and_session(conversation_id, session_id, "Chat Session")
            logger.info(f"[chat] Ensured conversation {conversation_id} and session {session_id} exist")
        except Exception as e:
            logger.error(f"[chat] Failed to ensure conversation/session exist: {e}")

        # Save user message FIRST (before any processing)
        try:
            # Save to new conversations architecture
            if conversation_id:
                conversations_manager.add_message(conversation_id, session_id, 'HUMAN', question)
                logger.info(f"[chat] User message saved to conversations table")
            # Also save to old memory manager for backward compatibility
            memory_manager.add_message(session_id, question, is_user=True)
            logger.info(f"[chat] User message saved to DB for session {session_id}")
        except Exception as e:
            logger.error(f"[chat] Failed to save user message: {e}")

        engine_route = route_request(mode)

        # Get conversation history from memory
        # We will ONLY use this for GENERAL mode, not for DOCUMENT (RAG) mode.
        try:
            chat_history = memory_manager.get_formatted_history(session_id, limit=5)
            history_context = format_chat_history_for_prompt(chat_history)
            logger.info(f"[chat] Retrieved {len(chat_history)} messages from history")
        except Exception as e:
            logger.warning(f"[chat] Failed to retrieve history: {e}. Proceeding without history.")
            chat_history = []
            history_context = ""

        # --- Document Mode (two-step RAG with STRICT doc-only behavior) ---
        if engine_route == "two_step_rag":
            logger.info("[chat] Starting two-step RAG process with memory (Doc -> LLaMA)")
            start_time = time.time()

            # IMPORTANT CHANGE: ignore chat history for document mode
            # We want answers STRICTLY from the documents, not from prior turns.
            history_context = ""  # 🔥 This line disables history influence in document mode

            # Check if documents are available
            stats = retriever.get_stats()
            if stats.get("total_documents", 0) == 0:
                response_text = "I don't have any documents to search through. Please set up documents first."
                
                # Save AI response
                memory_manager.add_message(session_id, response_text, is_user=False)
                
                return Response(response_text, mimetype="text/plain; charset=utf-8")

            # Retrieval Step
            retrieval_start = time.time()
            try:
                # Top_k is set to 12 for comprehensive retrieval while maintaining speed
                relevant_chunks_with_scores = retriever.get_relevant_chunks_with_scores(question, top_k=12)
            except Exception as e:
                logger.error(f"[chat] Error during chunk retrieval: {e}")
                relevant_chunks_with_scores = []  # Fallback to empty list

            retrieval_time = time.time() - retrieval_start
            logger.info(f"[chat] Retrieval completed in {retrieval_time:.2f}s with {len(relevant_chunks_with_scores)} chunks")

            # --- STRICT RAG POLICY ---
            if not relevant_chunks_with_scores:
                logger.warning("[chat] No relevant chunks retrieved (empty list). Executing strict rejection policy via LLaMA.")

                context = "No documents were found relevant to the query."
                
                strict_instruction = (
                    """
                    You are an expert document Q&A system. Answer STRICTLY using ONLY the 'Relevant document context' below.
                    • If the context does NOT contain the answer, reply with EXACTLY: "I apologize, but the information required to answer that question is not present in the documents I have access to."
                    • Do not guess or use outside knowledge. Structure your response clearly (bullets, steps, or short sections) when it helps answer the user's query.
                    """
                )

                confidence_score = 0.0
            else:
                # Build context including source metadata for each chunk
                # Sort chunks by document and then by chunk_id to maintain continuity
                sorted_chunks = sorted(relevant_chunks_with_scores, 
                                     key=lambda x: (x[0].metadata.get('file_name', ''), 
                                                   x[0].metadata.get('chunk_id', 0)))
                
                context = "\n\n".join(
                    f"[Source: {chunk.metadata.get('file_name', 'unknown')}]\n{chunk.page_content}"
                    for chunk, score in sorted_chunks
                )

                # Use top reranked score as "confidence"
                confidence_score = relevant_chunks_with_scores[0][1]

                # Instruction: strictly from docs, intelligent and structured answer as per user query
                strict_instruction = """
                    You are an expert document Q&A system. Answer using ONLY the 'Relevant document context' below—every fact must come from it.
                    • Address the user's query directly: rephrase and organize information from the context so your answer clearly matches what they asked.
                    • Use clear structure: bullet points, numbered steps, or short sections as appropriate to the question.
                    • If the context has no relevant information, reply only with: "I apologize, but the information required to answer that question is not present in the documents I have access to."
                    • Do not guess, infer, or add information from outside the context. Be concise and professional.
                """.strip()

            # --- END STRICT RAG POLICY ---

            # 🔥 CHANGED: We NO LONGER include 'Previous conversation' for document mode.
            doc_prompt = f"""{strict_instruction}

Relevant document context:
{context}

Question: {question}"""

            doc_messages = [
                {"role": "system", "content": DOCUMENT_SYSTEM_PROMPT}, 
                {"role": "user", "content": doc_prompt}
            ]   
            logger.info(
                "\n\n===== RAG CONTEXT SENT TO LLM =====\n"
                + context[:3000] +
                "\n===== END CONTEXT =====\n"
            )

            logger.info("[chat] Generating response from LLaMA (Document Engine with STRICT doc-only prompt)")
            
            # Save AI response to DB after generation
            # For streaming, we need to collect the response
            accumulated_response = ""
            generation_start = time.time()
            def stream_and_collect():
                nonlocal accumulated_response
                try:
                    for token in llama_stream(doc_messages, max_tokens=max_tokens):
                        accumulated_response += token
                        yield token
                finally:
                    # Save after streaming completes (in finally block)
                    if accumulated_response.strip():
                        try:
                            # Save to new conversations architecture
                            if conversation_id:
                                conversations_manager.add_message(conversation_id, session_id, 'AI', accumulated_response)
                                logger.info(f"[chat] Doc-mode AI response saved to conversations table")
                            # Also save to old memory manager for backward compatibility
                            memory_manager.add_message(session_id, accumulated_response, is_user=False)
                            logger.info(f"[chat] Doc-mode AI response saved for session {session_id}")
                        except Exception as e:
                            logger.error(f"[chat] Failed to save doc-mode response: {e}")
            
            response = Response(stream_and_collect(), mimetype='text/plain; charset=utf-8')
            
            # Log total time after response is sent
            total_time = time.time() - start_time
            generation_time = time.time() - generation_start
            logger.info(f"[chat] Response generated in {generation_time:.2f}s (retrieval: {retrieval_time:.2f}s, total: {total_time:.2f}s)")
            
            return response

        # --- General Mode (with memory) ---
        else:
            logger.info("[chat] Routing directly to general_engine with memory")

            # General chat CAN use conversation history
            if history_context:
                enhanced_question = f"""Previous conversation:
{history_context}

Current question: {question}

Please answer the current question considering the conversation history for context."""
            else:
                enhanced_question = question

            general_messages = [
                {"role": "system", "content": GENERAL_SYSTEM_PROMPT},
                {"role": "user", "content": enhanced_question},
            ]

            logger.info("[chat] Generating response from General Engine with memory")
            
            # Save AI response to DB after generation
            accumulated_response = ""
            def stream_and_collect():
                nonlocal accumulated_response
                for token in general_stream(general_messages, max_tokens=max_tokens):
                    accumulated_response += token
                    yield token
                # After streaming, save to DB
                try:
                    # Save to new conversations architecture
                    if conversation_id:
                        conversations_manager.add_message(conversation_id, session_id, 'AI', accumulated_response)
                        logger.info(f"[chat] AI response saved to conversations table")
                    # Also save to old memory manager for backward compatibility
                    memory_manager.add_message(session_id, accumulated_response, is_user=False)
                    logger.info(f"[chat] AI response saved to DB for session {session_id}")
                except Exception as e:
                    logger.error(f"[chat] Failed to save AI response: {e}")
            
            return Response(stream_and_collect(), mimetype='text/plain; charset=utf-8')

    except Exception as e:
        logger.error(f"[chat] Unexpected error: {e}")
        return jsonify({"error": f"Internal server error: {str(e)}"}), 500

    
@routes.route("/memory/history/<session_id>", methods=["GET"])
def get_chat_history(session_id):
    """Retrieve chat history for a session from the database"""
    try:
        if not session_id:
            return jsonify({"error": "session_id is required"}), 400
        
        # Get formatted history from memory manager (returns list of dicts)
        history = memory_manager.get_formatted_history(session_id, limit=100)
        
        # history is already in the correct format: [{"role": "user/assistant", "content": "..."}, ...]
        return jsonify({
            "success": True,
            "session_id": session_id,
            "messages": history,
            "count": len(history)
        }), 200

    except Exception as e:
        logger.error(f"[get_chat_history] Error retrieving history for session {session_id}: {e}")
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500


@routes.route("/memory/sessions", methods=["GET"])
def get_all_sessions():
    """Retrieve all sessions for the current user from the database"""
    try:
        # Get user_id from request (default to 'default_user')
        user_id = request.args.get('user_id', 'default_user')
        
        # Use MemoryManager to get all sessions
        result = memory_manager.get_all_sessions(user_id=user_id, limit=100)
        
        return jsonify(result), 200

    except Exception as e:
        logger.error(f"[get_all_sessions] Error retrieving sessions: {e}")
        return jsonify({
            "success": False,
            "error": str(e),
            "sessions": [],
            "count": 0
        }), 200


@routes.route("/memory/delete/<session_id>", methods=["DELETE"])
def delete_memory_session(session_id):
    try:
        deleted = memory_manager.delete_session(session_id)

        return jsonify({
            "success": True,
            "session_id": session_id,
            "message": "Session deleted successfully." if deleted
                       else "Session did not exist or was already deleted."
        }), 200

    except Exception as e:
        logger.error(f"[delete_memory_session] Error deleting session {session_id}: {e}")
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500


@routes.route("/memory/sync", methods=["GET"])
def sync_all_sessions():
    """
    Comprehensive sync endpoint for cross-browser session synchronization.
    Returns all sessions with their full chat history for a given user.
    This allows users to access their chat history on any browser/device.
    """
    try:
        # Get user_id from request (default to 'default_user' for single-user setup)
        user_id = request.args.get('user_id', 'default_user')
        limit = min(int(request.args.get('limit', 100)), 100)
        
        logger.info(f"[sync_all_sessions] Syncing sessions for user: {user_id}")
        
        # Get all sessions for this user
        sessions_result = memory_manager.get_all_sessions(user_id=user_id, limit=limit)
        
        if not sessions_result.get("success"):
            return jsonify({
                "success": False,
                "error": sessions_result.get("error", "Failed to retrieve sessions"),
                "sessions": []
            }), 500
        
        sessions = sessions_result.get("sessions", [])
        
        # Enrich each session with its full chat history
        enriched_sessions = []
        for session in sessions:
            session_id = session.get("id")
            try:
                # Get full chat history for this session
                history = memory_manager.get_formatted_history(session_id, limit=1000)
                
                enriched_session = {
                    "id": session.get("id"),
                    "title": session.get("title", "Chat"),
                    "createdAt": session.get("createdAt"),
                    "updatedAt": session.get("updatedAt"),
                    "messageCount": session.get("messageCount", 0),
                    "messages": history
                }
                enriched_sessions.append(enriched_session)
                
            except Exception as e:
                logger.warning(f"[sync_all_sessions] Failed to get history for session {session_id}: {e}")
                # Still include session metadata even if history fails
                enriched_sessions.append({
                    "id": session.get("id"),
                    "title": session.get("title", "Chat"),
                    "createdAt": session.get("createdAt"),
                    "updatedAt": session.get("updatedAt"),
                    "messageCount": session.get("messageCount", 0),
                    "messages": []
                })
        
        logger.info(f"[sync_all_sessions] Returning {len(enriched_sessions)} sessions with full history for user {user_id}")
        
        return jsonify({
            "success": True,
            "user_id": user_id,
            "sessions": enriched_sessions,
            "count": len(enriched_sessions),
            "timestamp": datetime.datetime.now().isoformat()
        }), 200

    except Exception as e:
        logger.error(f"[sync_all_sessions] Unexpected error: {e}")
        return jsonify({
            "success": False,
            "error": str(e),
            "sessions": []
        }), 500


# ============================================================================
# NEW CONVERSATION ARCHITECTURE ENDPOINTS (conversations, sessions, messages)
# ============================================================================

@routes.route("/api/conversations/new", methods=["POST"])
def create_new_conversation():
    """Create a new conversation and return its ID (server-generated)."""
    try:
        data = request.get_json() or {}
        title = data.get("title", "New Conversation")
        
        conversation_id = conversations_manager.create_conversation(title)
        conversation = conversations_manager.get_conversation(conversation_id)
        
        logger.info(f"[create_new_conversation] Created conversation {conversation_id}")
        
        return jsonify({
            "success": True,
            "conversation": conversation,
            "conversation_id": conversation_id
        }), 201
    except Exception as e:
        logger.error(f"[create_new_conversation] Error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@routes.route("/api/conversations", methods=["GET"])
def get_conversations():
    """Get all conversations."""
    try:
        limit = min(int(request.args.get('limit', 100)), 100)
        conversations = conversations_manager.get_all_conversations(limit=limit)
        
        return jsonify({
            "success": True,
            "conversations": conversations,
            "count": len(conversations)
        }), 200
    except Exception as e:
        logger.error(f"[get_conversations] Error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@routes.route("/api/conversations", methods=["POST"])
def create_conversation():
    """Create a new conversation."""
    try:
        data = request.get_json()
        title = data.get("title", "New Conversation")
        
        conversation_id = conversations_manager.create_conversation(title)
        conversation = conversations_manager.get_conversation(conversation_id)
        
        return jsonify({
            "success": True,
            "conversation": conversation
        }), 201
    except Exception as e:
        logger.error(f"[create_conversation] Error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@routes.route("/api/conversations/<conversation_id>", methods=["GET"])
def get_conversation_detail(conversation_id):
    """Get a specific conversation with all its sessions."""
    try:
        conversation = conversations_manager.get_conversation(conversation_id)
        if not conversation:
            return jsonify({"success": False, "error": "Conversation not found"}), 404
        
        sessions = conversations_manager.get_conversation_sessions(conversation_id)
        
        return jsonify({
            "success": True,
            "conversation": conversation,
            "sessions": sessions
        }), 200
    except Exception as e:
        logger.error(f"[get_conversation_detail] Error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@routes.route("/api/conversations/<conversation_id>", methods=["PUT"])
def update_conversation(conversation_id):
    """Update a conversation (e.g., title)."""
    try:
        data = request.get_json()
        title = data.get("title")
        
        if not title:
            return jsonify({"success": False, "error": "Title is required"}), 400
        
        conversations_manager.update_conversation_title(conversation_id, title)
        conversation = conversations_manager.get_conversation(conversation_id)
        
        return jsonify({
            "success": True,
            "conversation": conversation
        }), 200
    except Exception as e:
        logger.error(f"[update_conversation] Error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@routes.route("/api/conversations/<conversation_id>", methods=["DELETE"])
def delete_conversation(conversation_id):
    """Delete a conversation and all its sessions/messages."""
    try:
        conversations_manager.delete_conversation(conversation_id)
        
        return jsonify({
            "success": True,
            "message": "Conversation deleted successfully"
        }), 200
    except Exception as e:
        logger.error(f"[delete_conversation] Error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@routes.route("/api/conversations/<conversation_id>/messages", methods=["GET"])
def get_conversation_messages(conversation_id):
    """Get all messages for a conversation."""
    try:
        limit = min(int(request.args.get('limit', 1000)), 1000)
        messages = conversations_manager.get_conversation_messages(conversation_id, limit=limit)
        
        return jsonify({
            "success": True,
            "messages": messages,
            "count": len(messages)
        }), 200
    except Exception as e:
        logger.error(f"[get_conversation_messages] Error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@routes.route("/api/sessions", methods=["POST"])
def create_session():
    """Create a new session within a conversation."""
    try:
        data = request.get_json()
        conversation_id = data.get("conversation_id")
        session_number = data.get("session_number", 1)
        
        if not conversation_id:
            return jsonify({"success": False, "error": "conversation_id is required"}), 400
        
        session_id = conversations_manager.create_session(conversation_id, session_number)
        session = conversations_manager.get_session(session_id)
        
        return jsonify({
            "success": True,
            "session": session
        }), 201
    except Exception as e:
        logger.error(f"[create_session] Error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@routes.route("/api/sessions/<session_id>", methods=["GET"])
def get_session_detail(session_id):
    """Get a session with all its messages."""
    try:
        session = conversations_manager.get_session(session_id)
        if not session:
            return jsonify({"success": False, "error": "Session not found"}), 404
        
        messages = conversations_manager.get_session_messages(session_id)
        
        return jsonify({
            "success": True,
            "session": session,
            "messages": messages
        }), 200
    except Exception as e:
        logger.error(f"[get_session_detail] Error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@routes.route("/api/sessions/<session_id>", methods=["DELETE"])
def delete_session(session_id):
    """Delete a session and all its messages."""
    try:
        conversations_manager.delete_session(session_id)
        
        return jsonify({
            "success": True,
            "message": "Session deleted successfully"
        }), 200
    except Exception as e:
        logger.error(f"[delete_session] Error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@routes.route("/api/messages", methods=["POST"])
def add_message():
    """Add a message to a session."""
    try:
        data = request.get_json()
        conversation_id = data.get("conversation_id")
        session_id = data.get("session_id")
        sender_type = data.get("sender_type")  # 'HUMAN' or 'AI'
        message_text = data.get("message_text")
        
        if not all([conversation_id, session_id, sender_type, message_text]):
            return jsonify({"success": False, "error": "Missing required fields"}), 400
        
        if sender_type not in ['HUMAN', 'AI']:
            return jsonify({"success": False, "error": "sender_type must be 'HUMAN' or 'AI'"}), 400
        
        message_id = conversations_manager.add_message(
            conversation_id, session_id, sender_type, message_text
        )
        
        return jsonify({
            "success": True,
            "message_id": message_id
        }), 201
    except Exception as e:
        logger.error(f"[add_message] Error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@routes.route("/api/sessions/<session_id>/messages", methods=["GET"])
def get_session_messages(session_id):
    """Get all messages for a session."""
    try:
        messages = conversations_manager.get_session_messages(session_id)
        
        return jsonify({
            "success": True,
            "session_id": session_id,
            "messages": messages,
            "count": len(messages)
        }), 200
    except Exception as e:
        logger.error(f"[get_session_messages] Error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@routes.route("/api/sessions/<session_id>/end", methods=["POST"])
def end_session_endpoint(session_id):
    """End a session (mark it as completed)."""
    try:
        conversations_manager.end_session(session_id)
        session = conversations_manager.get_session(session_id)
        
        return jsonify({
            "success": True,
            "session": session
        }), 200
    except Exception as e:
        logger.error(f"[end_session_endpoint] Error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500
# ... (Omitted other unchanged routes) ...
