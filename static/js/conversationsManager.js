/**
 * Conversations Manager (New Architecture)
 * Handles API calls to conversations, sessions, and messages endpoints
 */
class ConversationsAPI {
    constructor() {
        this.baseUrl = '/api';
    }

    // ============ CONVERSATIONS ============

    /**
     * Get all conversations
     */
    async getConversations(limit = 100) {
        try {
            const response = await fetch(`${this.baseUrl}/conversations?limit=${limit}`);
            const data = await response.json();
            if (data.success) {
                return data.conversations;
            }
            throw new Error(data.error || 'Failed to fetch conversations');
        } catch (error) {
            console.error('Error fetching conversations:', error);
            throw error;
        }
    }

    /**
     * Create a new conversation
     */
    async createConversation(title = 'New Conversation') {
        try {
            const response = await fetch(`${this.baseUrl}/conversations`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ title })
            });
            const data = await response.json();
            if (data.success) {
                return data.conversation;
            }
            throw new Error(data.error || 'Failed to create conversation');
        } catch (error) {
            console.error('Error creating conversation:', error);
            throw error;
        }
    }

    /**
     * Get a conversation with all its sessions
     */
    async getConversation(conversationId) {
        try {
            const response = await fetch(`${this.baseUrl}/conversations/${conversationId}`);
            const data = await response.json();
            if (data.success) {
                return data;
            }
            throw new Error(data.error || 'Failed to fetch conversation');
        } catch (error) {
            console.error('Error fetching conversation:', error);
            throw error;
        }
    }

    /**
     * Update a conversation (e.g., title)
     */
    async updateConversation(conversationId, title) {
        try {
            const response = await fetch(`${this.baseUrl}/conversations/${conversationId}`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ title })
            });
            const data = await response.json();
            if (data.success) {
                return data.conversation;
            }
            throw new Error(data.error || 'Failed to update conversation');
        } catch (error) {
            console.error('Error updating conversation:', error);
            throw error;
        }
    }

    /**
     * Delete a conversation
     */
    async deleteConversation(conversationId) {
        try {
            const response = await fetch(`${this.baseUrl}/conversations/${conversationId}`, {
                method: 'DELETE'
            });
            const data = await response.json();
            if (data.success) {
                return true;
            }
            throw new Error(data.error || 'Failed to delete conversation');
        } catch (error) {
            console.error('Error deleting conversation:', error);
            throw error;
        }
    }

    // ============ SESSIONS ============

    /**
     * Create a new session within a conversation
     */
    async createSession(conversationId, sessionNumber = 1) {
        try {
            const response = await fetch(`${this.baseUrl}/sessions`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    conversation_id: conversationId,
                    session_number: sessionNumber
                })
            });
            const data = await response.json();
            if (data.success) {
                return data.session;
            }
            throw new Error(data.error || 'Failed to create session');
        } catch (error) {
            console.error('Error creating session:', error);
            throw error;
        }
    }

    /**
     * Get a session with all its messages
     */
    async getSession(sessionId) {
        try {
            const response = await fetch(`${this.baseUrl}/sessions/${sessionId}`);
            const data = await response.json();
            if (data.success) {
                return data;
            }
            throw new Error(data.error || 'Failed to fetch session');
        } catch (error) {
            console.error('Error fetching session:', error);
            throw error;
        }
    }

    /**
     * Get all messages for a session
     */
    async getSessionMessages(sessionId) {
        try {
            const response = await fetch(`${this.baseUrl}/sessions/${sessionId}/messages`);
            const data = await response.json();
            if (data.success) {
                return data.messages;
            }
            throw new Error(data.error || 'Failed to fetch messages');
        } catch (error) {
            console.error('Error fetching messages:', error);
            throw error;
        }
    }

    /**
     * Delete a session
     */
    async deleteSession(sessionId) {
        try {
            const response = await fetch(`${this.baseUrl}/sessions/${sessionId}`, {
                method: 'DELETE'
            });
            const data = await response.json();
            if (data.success) {
                return true;
            }
            throw new Error(data.error || 'Failed to delete session');
        } catch (error) {
            console.error('Error deleting session:', error);
            throw error;
        }
    }

    /**
     * End a session (mark as completed)
     */
    async endSession(sessionId) {
        try {
            const response = await fetch(`${this.baseUrl}/sessions/${sessionId}/end`, {
                method: 'POST'
            });
            const data = await response.json();
            if (data.success) {
                return data.session;
            }
            throw new Error(data.error || 'Failed to end session');
        } catch (error) {
            console.error('Error ending session:', error);
            throw error;
        }
    }

    // ============ MESSAGES ============

    /**
     * Add a message to a session
     */
    async addMessage(conversationId, sessionId, senderType, messageText) {
        try {
            const response = await fetch(`${this.baseUrl}/messages`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    conversation_id: conversationId,
                    session_id: sessionId,
                    sender_type: senderType,
                    message_text: messageText
                })
            });
            const data = await response.json();
            if (data.success) {
                return data.message_id;
            }
            throw new Error(data.error || 'Failed to add message');
        } catch (error) {
            console.error('Error adding message:', error);
            throw error;
        }
    }
}

// Initialize global conversations API
window.conversationsAPI = new ConversationsAPI();
