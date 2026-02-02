/**
 * Session Manager
 * Handles chat session creation, storage, and management
 * Cross-browser synchronization enabled via persistent user ID
 */
class SessionManager {
    constructor() {
        this.sessions = new Map();
        this.storageKey = 'chatbot_sessions';
        this.persistentUserIdKey = 'chatbot_persistent_user_id';
        this.initPersistentUserId();
        // Note: We still load local sessions as fallback, but server sync takes precedence
        this.loadSessions();
    }

    /**
     * Initialize or retrieve persistent user ID for cross-browser sync
     */
    initPersistentUserId() {
        // Try to get existing persistent user ID
        let userId = localStorage.getItem(this.persistentUserIdKey);
        
        if (!userId) {
            // Generate new persistent user ID for first-time users
            userId = this.generateSessionId();
            localStorage.setItem(this.persistentUserIdKey, userId);
            console.log(`🆔 Generated new persistent user ID: ${userId}`);
        } else {
            console.log(`🔄 Using existing persistent user ID: ${userId}`);
        }
        
        this.persistentUserId = userId;
    }

    /**
     * Get persistent user ID for cross-browser synchronization
     */
    getPersistentUserId() {
        return this.persistentUserId || 'default_user';
    }

    /**
     * Generate a unique session ID
     */
    generateSessionId() {
        // Browser-compatible UUID v4 generator
        return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, function(c) {
            const r = Math.random() * 16 | 0;
            const v = c == 'x' ? r : (r & 0x3 | 0x8);
            return v.toString(16);
        });
    }

    /**
     * Validate if a string is a UUID
     */
    isValidUUID(str) {
        const uuidRegex = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
        return uuidRegex.test(str);
    }

    /**
     * Create a new session with server-generated conversation ID
     */
    async createSession(title = null) {
        const sessionId = this.generateSessionId();
        let conversationId = null;
        
        // Get conversation ID from backend
        try {
            const response = await fetch('/api/conversations/new', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ 
                    title: title || this.generateSessionTitle()
                })
            });
            const data = await response.json();
            if (data.success) {
                conversationId = data.conversation_id;
                console.log('🆔 Generated server-side conversation ID:', conversationId);
            } else {
                console.warn('⚠️ Failed to get conversation ID from server, using session ID:', sessionId);
                conversationId = sessionId;
            }
        } catch (error) {
            console.warn('⚠️ Error getting conversation ID from server:', error);
            conversationId = sessionId;
        }
        
        const session = {
            id: sessionId,
            conversationId: conversationId,
            title: title || this.generateSessionTitle(),
            messages: [],
            createdAt: new Date().toISOString(),
            updatedAt: new Date().toISOString(),
            metadata: {
                messageCount: 0,
                lastActivity: new Date().toISOString()
            }
        };

        this.sessions.set(sessionId, session);
        this.saveSessions();
        
        console.log('Created new session:', sessionId);
        return session;
    }

    /**
     * Generate a session title based on content or timestamp
     */
    generateSessionTitle() {
        const now = new Date();
        const timeString = now.toLocaleTimeString('en-US', { 
            hour: 'numeric', 
            minute: '2-digit',
            hour12: true 
        });
        const dateString = now.toLocaleDateString('en-US', { 
            month: 'short', 
            day: 'numeric' 
        });
        
        return `Chat ${dateString} ${timeString}`;
    }

    /**
     * Get a session by ID
     */
    getSession(sessionId) {
        return this.sessions.get(sessionId);
    }

    /**
     * Get all sessions as an array
     */
    getAllSessions() {
        return Array.from(this.sessions.values());
    }

    /**
     * Update an existing session
     */
    updateSession(sessionId, updates) {
        const session = this.sessions.get(sessionId);
        if (!session) {
            console.warn('Session not found:', sessionId);
            return null;
        }

        // Update session with new data
        Object.assign(session, updates);
        session.updatedAt = new Date().toISOString();
        session.metadata.lastActivity = new Date().toISOString();
        
        // Update message count
        if (session.messages) {
            session.metadata.messageCount = session.messages.length;
        }

        // Update title if it's auto-generated and we have messages
        if (session.messages && session.messages.length > 0 && session.title.startsWith('Chat ')) {
            const firstUserMessage = session.messages.find(msg => msg.sender === 'user');
            if (firstUserMessage) {
                session.title = this.generateTitleFromMessage(firstUserMessage.content);
            }
        }

        this.sessions.set(sessionId, session);
        this.saveSessions();
        
        return session;
    }

    /**
     * Generate a title from the first user message
     */
    generateTitleFromMessage(message) {
        // Clean and truncate the message for title
        const cleaned = message.replace(/[^\w\s]/g, '').trim();
        const words = cleaned.split(/\s+/).slice(0, 4); // Take first 4 words
        let title = words.join(' ');
        
        if (title.length > 30) {
            title = title.substring(0, 27) + '...';
        }
        
        return title || 'New Chat';
    }

    /**
     * Delete a session
     */
    deleteSession(sessionId) {
        const deleted = this.sessions.delete(sessionId);
        if (deleted) {
            this.saveSessions();
            console.log('Deleted session:', sessionId);
        }
        return deleted;
    }

    /**
     * Add a message to a session
     */
    addMessageToSession(sessionId, message) {
        const session = this.sessions.get(sessionId);
        if (!session) {
            console.warn('Session not found:', sessionId);
            return null;
        }

        session.messages.push(message);
        session.updatedAt = new Date().toISOString();
        session.metadata.messageCount = session.messages.length;
        session.metadata.lastActivity = new Date().toISOString();

        this.sessions.set(sessionId, session);
        this.saveSessions();
        
        return message;
    }

    /**
     * Get session statistics
     */
    getSessionStats(sessionId) {
        const session = this.sessions.get(sessionId);
        if (!session) return null;

        const messages = session.messages || [];
        const userMessages = messages.filter(msg => msg.sender === 'user');
        const botMessages = messages.filter(msg => msg.sender === 'bot');

        return {
            totalMessages: messages.length,
            userMessages: userMessages.length,
            botMessages: botMessages.length,
            createdAt: session.createdAt,
            updatedAt: session.updatedAt,
            duration: new Date(session.updatedAt) - new Date(session.createdAt)
        };
    }

    /**
     * Convert session to plain text format
     */
    sessionToText(session) {
        let text = `Chat Session: ${session.title}\n`;
        text += `Created: ${new Date(session.createdAt).toLocaleString()}\n`;
        text += `Updated: ${new Date(session.updatedAt).toLocaleString()}\n`;
        text += `Messages: ${session.messages.length}\n\n`;
        text += '---\n\n';

        session.messages.forEach(message => {
            const timestamp = new Date(message.timestamp).toLocaleTimeString();
            const sender = message.sender === 'user' ? 'You' : 'Bot';
            text += `[${timestamp}] ${sender}: ${message.content}\n\n`;
        });

        return text;
    }

    /**
     * Convert session to markdown format
     */
    sessionToMarkdown(session) {
        let markdown = `# ${session.title}\n\n`;
        markdown += `**Created:** ${new Date(session.createdAt).toLocaleString()}\n`;
        markdown += `**Updated:** ${new Date(session.updatedAt).toLocaleString()}\n`;
        markdown += `**Messages:** ${session.messages.length}\n\n`;
        markdown += '---\n\n';

        session.messages.forEach(message => {
            const timestamp = new Date(message.timestamp).toLocaleTimeString();
            const sender = message.sender === 'user' ? '**You**' : '**Bot**';
            markdown += `### ${sender} *(${timestamp})*\n\n${message.content}\n\n`;
        });

        return markdown;
    }

    /**
     * Load sessions from localStorage (fallback/cache only)
     * Primary source is now server via /memory/sync endpoint for cross-browser sync
     */
    loadSessions() {
        try {
            const stored = localStorage.getItem(this.storageKey);
            if (stored) {
                const data = JSON.parse(stored);
                
                if (Array.isArray(data)) {
                    // Handle legacy format
                    data.forEach(session => {
                        if (!this.isValidUUID(session.id)) {
                            session.id = this.generateSessionId(); // Assign new UUID for legacy sessions
                        }
                        this.sessions.set(session.id, session);
                    });
                } else if (data.sessions) {
                    // Handle new format
                    data.sessions.forEach(session => {
                        if (!this.isValidUUID(session.id)) {
                            session.id = this.generateSessionId(); // Assign new UUID for legacy sessions
                        }
                        this.sessions.set(session.id, session);
                    });
                }
                
                console.log(`Loaded ${this.sessions.size} sessions from storage`);
            }
        } catch (error) {
            console.error('Failed to load sessions:', error);
        }
    }

    /**
     * Save sessions to localStorage
     */
    saveSessions() {
        try {
            const data = {
                version: '1.0',
                savedAt: new Date().toISOString(),
                sessions: Array.from(this.sessions.values())
            };
            
            localStorage.setItem(this.storageKey, JSON.stringify(data));
        } catch (error) {
            console.error('Failed to save sessions:', error);
            
            // If storage is full, try to clean up old sessions
            if (error.name === 'QuotaExceededError') {
                this.cleanupOldSessions(20);
                // Try saving again
                try {
                    const data = {
                        version: '1.0',
                        savedAt: new Date().toISOString(),
                        sessions: Array.from(this.sessions.values())
                    };
                    localStorage.setItem(this.storageKey, JSON.stringify(data));
                } catch (retryError) {
                    console.error('Failed to save sessions after cleanup:', retryError);
                }
            }
        }
    }

    /**
     * Clean up old sessions (keep only recent ones)
     */
    cleanupOldSessions(maxSessions = 50) {
        const allSessions = this.getAllSessions();
        
        if (allSessions.length <= maxSessions) return;

        // Sort by update time, keep most recent
        allSessions.sort((a, b) => new Date(b.updatedAt) - new Date(a.updatedAt));
        
        const sessionsToDelete = allSessions.slice(maxSessions);
        let deletedCount = 0;

        sessionsToDelete.forEach(session => {
            if (this.sessions.delete(session.id)) {
                deletedCount++;
            }
        });

        if (deletedCount > 0) {
            this.saveSessions();
            console.log(`Cleaned up ${deletedCount} old sessions`);
        }

        return deletedCount;
    }

    /**
     * Save all sessions (called on page unload)
     */
    saveAllSessions() {
        this.saveSessions();
    }
}

// Make SessionManager available globally and initialize it
window.SessionManager = SessionManager;
window.sessionManager = new SessionManager();