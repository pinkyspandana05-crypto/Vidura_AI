/**
 * Main Application Controller
 * Coordinates between session management and chat functionality
 */
class App {
    constructor() {
        this.sessionManager = window.sessionManager;
        this.chatManager = new ChatManager(this.sessionManager);
        this.currentSessionId = null;
        this.isMobile = window.innerWidth <= 768;
        this.isDocumentMode = false;
        this.settings = {
            maxTokens: 2048,
            userName: 'User',
            theme: 'light',
            enableSound: true,
            enableStreaming: true
        };
        
        // New conversation architecture support
        this.currentConversationId = null;
        this.conversationsAPI = window.conversationsAPI;
        
        this.init();
    }

    init() {
        this.bindEvents();
        this.setupMobileHandling();
        
        // Load sessions from database first (async)
        this.loadSessionsFromDatabase().then(() => {
            this.loadInitialSession();
            this.updateUI();
        });
        
        this.setupTextareaAutoResize();
        this.setupKeyboardShortcuts();
        this.loadSettings();
        this.checkSystemStatus();
        
        console.log('RAG Pipeline UI initialized successfully');
    }

    bindEvents() {
        document.getElementById('newSessionBtn').addEventListener('click', async () => {
            await this.createNewSession();
        });

        document.getElementById('settingsBtn').addEventListener('click', () => {
            this.openSettings();
        });

        document.getElementById('statsBtn').addEventListener('click', () => {
            this.showSystemStats();
        });

        document.getElementById('clearChatBtn').addEventListener('click', () => {
            this.clearCurrentChat();
        });

        document.getElementById('deleteSessionBtn').addEventListener('click', () => {
            this.deleteCurrentSession();
        });

        document.getElementById('mobileMenuBtn').addEventListener('click', () => {
            this.toggleMobileSidebar();
        });

        document.getElementById('modalConfirmBtn').addEventListener('click', () => {
            if (this.pendingAction) {
                this.pendingAction();
                this.pendingAction = null;
            }
            document.getElementById('modalOverlay').style.display = 'none';
        });

        document.getElementById('sendBtn').addEventListener('click', () => {
            this.sendMessage();
        });

        document.getElementById('messageInput').addEventListener('input', (e) => {
            this.handleInputChange(e);
        });

        document.getElementById('messageInput').addEventListener('keydown', (e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                this.sendMessage();
            }
        });

        document.getElementById('documentBtn').addEventListener('click', () => {
            this.toggleDocumentMode();
        });

        window.addEventListener('resize', () => {
            this.handleResize();
        });

        window.addEventListener('beforeunload', () => {
            this.sessionManager.saveAllSessions();
        });
    }

    setupMobileHandling() {
        this.createSidebarOverlay();
        
        document.addEventListener('click', (e) => {
            if (this.isMobile && !e.target.closest('.sidebar') && !e.target.closest('.mobile-toggle')) {
                this.closeMobileSidebar();
            }
        });
    }

    createSidebarOverlay() {
        if (document.getElementById('sidebarOverlay')) return; // Prevent duplicates

        const overlay = document.createElement('div');
        overlay.className = 'sidebar-overlay';
        overlay.id = 'sidebarOverlay';
        overlay.addEventListener('click', () => {
            this.closeMobileSidebar();
        });
        document.body.appendChild(overlay);
    }

    setupTextareaAutoResize() {
        const textarea = document.getElementById('messageInput');
        
        textarea.addEventListener('input', () => {
            textarea.style.height = 'auto';
            const newHeight = Math.min(textarea.scrollHeight, 200);
            textarea.style.height = newHeight + 'px';
        });
    }

    setupKeyboardShortcuts() {
        document.addEventListener('keydown', async (e) => {
            if ((e.ctrlKey || e.metaKey) && e.key === 'n') {
                e.preventDefault();
                await this.createNewSession();
            }
            
            if ((e.ctrlKey || e.metaKey) && e.key === ',') {
                e.preventDefault();
                this.openSettings();
            }
            
            if (e.key === 'Escape') {
                this.closeMobileSidebar();
                document.getElementById('modalOverlay').style.display = 'none';
            }
        });
    }

    async loadSessionsFromDatabase() {
        // Load all conversations from new architecture in PostgreSQL database
        // This enables true cross-browser session synchronization
        try {
            // Use new /api/conversations endpoint (returns all conversations with full history)
            const response = await fetch('/api/conversations?limit=100');
            const data = await response.json();
            
            if (data.success && data.conversations && data.conversations.length > 0) {
                console.log(`📡 Syncing ${data.conversations.length} conversations from server...`);
                
                // Clear local sessions and replace with server data
                this.sessionManager.sessions.clear();
                
                let successCount = 0;
                let failureCount = 0;
                
                // Add all conversations from server with their full chat history
                for (const conversation of data.conversations) {
                    try {
                        // Get all sessions and messages for this conversation
                        const messagesResponse = await fetch(`/api/conversations/${conversation.id}/messages`);
                        const messagesData = await messagesResponse.json();
                        
                        if (!messagesData.success) {
                            console.warn(`⚠️ Failed to get messages for ${conversation.id}:`, messagesData.error);
                            failureCount++;
                            continue;
                        }
                        
                        const messages = (messagesData.messages || []).map(msg => ({
                            id: 'msg-' + Math.random().toString(36).substr(2, 9),
                            sender: msg.sender_type && msg.sender_type.toLowerCase() === 'human' ? 'user' : 'bot',
                            content: msg.message_text || '',
                            timestamp: msg.sent_at || new Date().toISOString()
                        }));
                        
                        console.log(`📥 Loaded conversation "${conversation.title}":`, {
                            id: conversation.id,
                            messageCount: messages.length,
                            messages: messages.map(m => ({sender: m.sender, content: m.content.substring(0, 50)}))
                        });
                        
                        const newSession = {
                            id: conversation.id,
                            conversationId: conversation.id,  // Use conversation ID from server
                            title: conversation.title || 'Conversation',
                            messages: messages,
                            createdAt: conversation.created_at,
                            updatedAt: conversation.updated_at,
                            metadata: {
                                messageCount: messages.length
                            }
                        };
                        this.sessionManager.sessions.set(conversation.id, newSession);
                        successCount++;
                        
                        console.log(`✅ Loaded conversation "${conversation.title}" with ${messages.length} messages`);
                    } catch (error) {
                        console.warn(`⚠️ Error loading messages for conversation ${conversation.id}:`, error);
                        failureCount++;
                    }
                }
                
                console.log(`✅ Synced ${successCount}/${data.conversations.length} conversations from database (cross-browser enabled)`);
                if (failureCount > 0) {
                    console.warn(`⚠️ ${failureCount} conversations failed to load`);
                }
            } else {
                console.log('ℹ️ No conversations found on server, starting fresh');
            }
        } catch (error) {
            console.error('❌ Error syncing conversations from server:', error);
            // Continue with local sessions if server sync fails
        }
    }

    async loadInitialSession() {
        const sessions = this.sessionManager.getAllSessions();
        
        if (sessions.length > 0) {
            sessions.sort((a, b) => new Date(b.updatedAt) - new Date(a.updatedAt));
            // Load from database to ensure we have latest messages
            this.switchToSession(sessions[0].id);
        } else {
            await this.createNewSession();
        }
    }

    async createNewSession() {
        const session = await this.sessionManager.createSession();
        this.switchToSession(session.id);
        this.updateSessionsList();
        
        setTimeout(() => {
            document.getElementById('messageInput').focus();
        }, 100);
        
        showToast('New session created', 'success');
    }

    switchToSession(sessionId) {
        if (this.currentSessionId === sessionId) return;
        
        if (this.currentSessionId) {
            this.saveCurrentSession();
        }
        
        this.currentSessionId = sessionId;
        
        // Get session from manager (already loaded from database in loadSessionsFromDatabase)
        const session = this.sessionManager.getSession(sessionId);
        
        if (session) {
            // Session exists with messages already loaded from database
            console.log(`📤 Loading session ${sessionId}:`, {
                title: session.title,
                messageCount: session.messages.length,
                messages: session.messages
            });
            this.chatManager.loadSession(session);
            this.updateUI();
            this.closeMobileSidebar();
            console.log(`✅ Switched to session ${sessionId} with ${session.messages.length} messages`);
        } else {
            // Fallback: try to load from old memory endpoint if not found
            console.warn(`⚠️ Session ${sessionId} not found in manager, trying old endpoint`);
            this.loadChatHistoryFromDatabase(sessionId);
        }
    }

    async loadChatHistoryFromDatabase(sessionId) {
        try {
            const response = await fetch(`/memory/history/${sessionId}`);
            const data = await response.json();
            
            if (data.success) {
                // Get or create session
                let session = this.sessionManager.getSession(sessionId);
                if (!session) {
                    session = {
                        id: sessionId,
                        title: 'Chat',
                        messages: [],
                        createdAt: new Date().toISOString(),
                        updatedAt: new Date().toISOString()
                    };
                    this.sessionManager.sessions.set(sessionId, session);
                }
                
                // Load messages from database
                session.messages = (data.messages || []).map(msg => ({
                    id: 'msg-' + Math.random().toString(36).substr(2, 9),
                    sender: msg.role === 'user' ? 'user' : 'bot',
                    content: msg.content,
                    timestamp: new Date().toISOString(),
                    metadata: {
                        wordCount: msg.content.split(/\s+/).length,
                        characterCount: msg.content.length
                    }
                }));
                
                // Update session
                this.sessionManager.sessions.set(sessionId, session);
                this.chatManager.loadSession(session);
                this.updateUI();
                this.closeMobileSidebar();
                
                console.log(`✅ Loaded ${session.messages.length} messages from database for session ${sessionId}`);
            }
        } catch (error) {
            console.error('Error loading from database:', error);
        }
    }

    deleteCurrentSession() {
        if (!this.currentSessionId) return;
        
        const session = this.sessionManager.getSession(this.currentSessionId);
        const messageCount = session ? session.messages.length : 0;
        
        this.showModal(
            'Delete Session',
            `Are you sure you want to delete this session? This will permanently remove ${messageCount} message${messageCount !== 1 ? 's' : ''}.`,
            async () => {
                this.sessionManager.deleteSession(this.currentSessionId);
                
                const remainingSessions = this.sessionManager.getAllSessions();
                if (remainingSessions.length > 0) {
                    this.switchToSession(remainingSessions[0].id);
                } else {
                    await this.createNewSession();
                }
                
                this.updateSessionsList();
                showToast('Session deleted', 'success');
            }
        );
    }

    toggleDocumentMode() {
        const docBtn = document.getElementById('documentBtn');
        this.isDocumentMode = !this.isDocumentMode;

        if (this.isDocumentMode) {
            docBtn.classList.add('btn-primary', 'active');
        } else {
            docBtn.classList.remove('btn-primary', 'active');
        }

        const messageInput = document.getElementById('messageInput');
        if (this.isDocumentMode) {
            messageInput.placeholder = 'Ask me anything about your documents...';
        } else {
            messageInput.placeholder = 'Message AI Assistant...';
        }
    }

    async sendMessage() {
        const messageInput = document.getElementById('messageInput');
        const message = messageInput.value.trim();

        if (!message) return;

        if (!this.currentSessionId) {
            await this.createNewSession();
        }

        // Add user message to UI and session
        const userMessage = this.chatManager.addMessage('user', message, true);
        this.sessionManager.addMessageToSession(this.currentSessionId, userMessage.message);

        messageInput.value = '';
        messageInput.style.height = 'auto';
        this.updateSendButton();

        // Add thinking message to UI
        const thinkingMsg = this.chatManager.addMessage('thinking', 'Thinking...', true);
        const thinkingMsgId = thinkingMsg.message.id;

        // Get conversation ID from current session
        const currentSession = this.sessionManager.getSession(this.currentSessionId);
        const conversationId = currentSession?.conversationId || this.currentSessionId;

        const requestBody = {
            message: message,
            session_id: this.currentSessionId,
            conversation_id: conversationId,
            mode: this.isDocumentMode ? 'document' : 'general',
            max_tokens: this.settings.maxTokens
        };

        try {
            const response = await fetch('/chat', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(requestBody)
            });

            if (!response.ok) {
                throw new Error(`HTTP error! status: ${response.status}`);
            }

            const serverSessionId = response.headers.get('X-Session-ID');
            if (serverSessionId && serverSessionId !== this.currentSessionId) {
                this.currentSessionId = serverSessionId;
                const session = this.sessionManager.getSession(this.currentSessionId);
                if (session) {
                    this.chatManager.loadSession(session);
                }
            }

            const reader = response.body.getReader();
            const decoder = new TextDecoder('utf-8');
            let result = '';

            // Streaming loop
            while (true) {
                const { done, value } = await reader.read();
                if (done) break;
                const chunk = decoder.decode(value);
                result += chunk;
                
                // Update message in UI, ChatManager handles Markdown/HTML conversion
                this.chatManager.updateMessage(thinkingMsgId, result); 
            }

            if (result.trim() === '') {
                this.chatManager.updateMessage(thinkingMsgId, 'No response received.');
            } else {
                // Final update before saving
                this.chatManager.updateMessage(thinkingMsgId, result);
                
                // Apply syntax highlighting after stream is complete
                this.chatManager.applySyntaxHighlighting(thinkingMsgId);

                // Save final message content to the session manager
                this.sessionManager.addMessageToSession(this.currentSessionId, {
                    id: thinkingMsgId,
                    sender: 'bot',
                    content: result,
                    timestamp: new Date().toISOString(),
                    metadata: {
                        wordCount: result.split(/\s+/).length,
                        characterCount: result.length
                    }
                });
            }

            const session = this.sessionManager.getSession(this.currentSessionId);
            this.sessionManager.updateSession(this.currentSessionId, {
                title: this.sessionManager.generateTitleFromMessage(message),
                messages: session.messages
            });
            this.updateSessionsList();
            this.updateUI();

        } catch (error) {
            console.error('Error in sendMessage:', error);
            this.chatManager.updateMessage(thinkingMsgId, `Error generating response: ${error.message}`);
            showToast('Failed to send message', 'error');
        }
    }

    openSettings() {
        const settingsHTML = `
            <div class="modal-overlay" id="settingsModalOverlay" style="display: flex;">
                <div class="modal-dialog" id="settingsModal">
                    <div class="modal-header">
                        <h2>Settings</h2>
                        <button class="modal-close" onclick="document.getElementById('settingsModalOverlay').remove()">
                            <i class="fas fa-times"></i>
                        </button>
                    </div>
                    <div class="modal-body">
                        <div class="mb-3">
                            <label for="userName" class="form-label">Display Name</label>
                            <input type="text" class="form-control" id="userName" value="${this.settings.userName}">
                        </div>
                        <div class="mb-3">
                            <label for="maxTokens" class="form-label">Max Tokens</label>
                            <input type="number" class="form-control" id="maxTokens" value="${this.settings.maxTokens}" min="50" max="2048">
                        </div>
                        <div class="mb-3">
                            <label for="chatTheme" class="form-label">Theme</label>
                            <select class="form-select" id="chatTheme">
                                <option value="light" ${this.settings.theme === 'light' ? 'selected' : ''}>Light</option>
                                <option value="dark" ${this.settings.theme === 'dark' ? 'selected' : ''}>Dark</option>
                                <option value="auto" ${this.settings.theme === 'auto' ? 'selected' : ''}>Auto</option>
                            </select>
                        </div>
                        <div class="mb-3">
                            <div class="form-check">
                                <input class="form-check-input" type="checkbox" id="enableSound" ${this.settings.enableSound ? 'checked' : ''}>
                                <label class="form-check-label" for="enableSound">
                                    Enable notification sounds
                                </label>
                            </div>
                        </div>
                        <div class="mb-3">
                            <div class="form-check">
                                <input class="form-check-input" type="checkbox" id="enableStreaming" ${this.settings.enableStreaming ? 'checked' : ''}>
                                <label class="form-check-label" for="enableStreaming">
                                    Enable streaming responses
                                </label>
                            </div>
                        </div>
                    </div>
                    <div class="modal-footer">
                        <button type="button" class="btn btn-secondary" onclick="document.getElementById('settingsModalOverlay').remove()">Cancel</button>
                        <button type="button" class="btn btn-primary" id="saveSettings">Save Changes</button>
                    </div>
                </div>
            </div>
        `;
        
        document.body.insertAdjacentHTML('beforeend', settingsHTML);
        
        document.getElementById('saveSettings').addEventListener('click', () => {
            this.saveSettings();
            document.getElementById('settingsModalOverlay').remove();
        });
    }

    saveSettings() {
        const userName = document.getElementById('userName').value;
        const maxTokens = parseInt(document.getElementById('maxTokens').value);
        const theme = document.getElementById('chatTheme').value;
        const enableSound = document.getElementById('enableSound').checked;
        const enableStreaming = document.getElementById('enableStreaming').checked;
        
        this.settings = { userName, maxTokens, theme, enableSound, enableStreaming };
        localStorage.setItem('chatbot_settings', JSON.stringify(this.settings));
        
        // Apply theme immediately
        this.applyTheme(theme);
        
        showToast('Settings saved successfully', 'success');
    }

    loadSettings() {
        try {
            const settings = JSON.parse(localStorage.getItem('chatbot_settings'));
            if (settings) {
                this.settings = { ...this.settings, ...settings };
                // Apply theme on load
                this.applyTheme(this.settings.theme);
            }
        } catch (error) {
            console.error('Failed to load settings:', error);
        }
    }

    applyTheme(theme) {
        const root = document.documentElement;
        
        // Remove existing theme classes
        root.classList.remove('theme-light', 'theme-dark', 'theme-auto');
        
        if (theme === 'dark') {
            root.classList.add('theme-dark');
        } else if (theme === 'light') {
            root.classList.add('theme-light');
        } else {
            // Auto mode - use system preference
            root.classList.add('theme-auto');
        }
    }

    async clearCurrentChat() {
        if (!this.currentSessionId) return;
        
        const session = this.sessionManager.getSession(this.currentSessionId);
        const messageCount = session ? session.messages.length : 0;
        
        if (messageCount === 0) {
            showToast('Chat is already empty', 'info');
            return;
        }
        
        this.showModal(
            'Clear Chat',
            `Are you sure you want to clear all ${messageCount} message${messageCount !== 1 ? 's' : ''} from this chat?`,
            async () => {
                try {
                    // Clear from backend database first
                    const response = await fetch(`/memory/clear/${this.currentSessionId}`, {
                        method: 'POST'
                    });

                    if (!response.ok) {
                        const error = await response.json();
                        throw new Error(error.error || 'Failed to clear chat');
                    }

                    // If backend clear successful, clear from client
                    session.messages = [];
                    this.sessionManager.updateSession(this.currentSessionId, session);
                    this.chatManager.loadSession(session);
                    this.updateUI();
                    this.updateSessionsList();
                    showToast('Chat cleared successfully', 'success');
                } catch (error) {
                    console.error('Error clearing chat:', error);
                    showToast(`Failed to clear chat: ${error.message}`, 'error');
                }
            }
        );
    }
    async checkSystemStatus() {
        try {
            const response = await fetch('/health');
            const data = await response.json();
            
            const statusEl = document.getElementById('systemStatus');
            if (data.status === 'healthy') {
                const stats = data.retriever_stats;
                const docCount = stats?.total_documents || 0;
                statusEl.textContent = `✓ ${docCount} documents indexed`;
                statusEl.style.color = 'var(--accent-primary)';
            } else {
                statusEl.textContent = '⚠ Not ready';
                statusEl.style.color = '#f59e0b';
            }
        } catch (error) {
            const statusEl = document.getElementById('systemStatus');
            statusEl.textContent = '✗ Offline';
            statusEl.style.color = 'var(--danger)';
        }
    }

    async showSystemStats() {
        try {
            const response = await fetch('/stats');
            const stats = await response.json();
            
            const statsHTML = `
                <div class="modal-overlay" id="statsModalOverlay" style="display: flex;">
                    <div class="modal-dialog">
                        <div class="modal-header">
                            <h2>System Statistics</h2>
                            <button class="modal-close" onclick="document.getElementById('statsModalOverlay').remove()">
                                <i class="fas fa-times"></i>
                            </button>
                        </div>
                        <div class="modal-body">
                            <div class="row g-3">
                                <div class="col-6">
                                    <div class="card">
                                        <div class="card-body">
                                            <h4 class="text-primary">${stats.total_documents || 0}</h4>
                                            <small>Total Documents</small>
                                        </div>
                                    </div>
                                </div>
                                <div class="col-6">
                                    <div class="card">
                                        <div class="card-body">
                                            <h4 class="text-success">${stats.total_chunks || 0}</h4>
                                            <small>Text Chunks</small>
                                        </div>
                                    </div>
                                </div>
                                <div class="col-12">
                                    <div class="card">
                                        <div class="card-body">
                                            <h6 class="text-info" style="margin-bottom: 0.5rem;">Vector Store Status</h6>
                                            <small class="text-muted">${stats.vector_store_path || 'Not configured'}</small>
                                        </div>
                                    </div>
                                </div>
                            </div>
                        </div>
                        <div class="modal-footer">
                            <button type="button" class="btn btn-primary" id="reindexBtn">
                                <i class="fas fa-refresh"></i> Reindex Documents
                            </button>
                            <button type="button" class="btn btn-secondary" onclick="document.getElementById('statsModalOverlay').remove()">Close</button>
                        </div>
                    </div>
                </div>
            `;
            
            document.body.insertAdjacentHTML('beforeend', statsHTML);
            
            document.getElementById('reindexBtn').addEventListener('click', () => {
                this.triggerReindex();
                document.getElementById('statsModalOverlay').remove();
            });
            
        } catch (error) {
            showToast('Failed to load system statistics', 'error');
        }
    }

    async deleteCurrentSession() {
    if (!this.currentSessionId) return;
    
    const session = this.sessionManager.getSession(this.currentSessionId);
    const messageCount = session ? session.messages.length : 0;
    
    this.showModal(
        'Delete Session',
        `Are you sure you want to delete this session? This will permanently remove ${messageCount} message${messageCount !== 1 ? 's' : ''}.`,
        async () => {
            try {
                // Delete from backend database first
                const response = await fetch(`/memory/delete/${this.currentSessionId}`, {
                    method: 'DELETE'
                });

                if (!response.ok) {
                    const error = await response.json();
                    throw new Error(error.error || 'Failed to delete session from database');
                }

                // If backend deletion successful, delete from client
                this.sessionManager.deleteSession(this.currentSessionId);
                
                const remainingSessions = this.sessionManager.getAllSessions();
                if (remainingSessions.length > 0) {
                    this.switchToSession(remainingSessions[0].id);
                } else {
                    await this.createNewSession();
                }
                
                this.updateSessionsList();
                showToast('Session deleted', 'success');
            } catch (error) {
                console.error('Error deleting session:', error);
                showToast(`Failed to delete session: ${error.message}`, 'error');
            }
        }
    );
}

async deleteSpecificSession(sessionId) {
        const session = this.sessionManager.getSession(sessionId);
        if (!session) return;

        const messageCount = session.messages ? session.messages.length : 0;
        
        this.showModal(
            'Delete Session',
            `Are you sure you want to delete "${session.title}"? This will permanently remove ${messageCount} message${messageCount !== 1 ? 's' : ''}.`,
            async () => {
                try {
                    // Delete from backend database first
                    const response = await fetch(`/memory/delete/${sessionId}`, {
                        method: 'DELETE'
                    });

                    if (!response.ok) {
                        const error = await response.json();
                        throw new Error(error.error || 'Failed to delete session from database');
                    }

                    // If backend deletion successful, delete from client
                    this.sessionManager.deleteSession(sessionId);
                    
                    if (sessionId === this.currentSessionId) {
                        const remainingSessions = this.sessionManager.getAllSessions();
                        if (remainingSessions.length > 0) {
                            this.switchToSession(remainingSessions[0].id);
                        } else {
                            await this.createNewSession();
                        }
                    }
                    
                    this.updateSessionsList();
                    showToast('Session deleted', 'success');
                } catch (error) {
                    console.error('Error deleting session:', error);
                    showToast(`Failed to delete session: ${error.message}`, 'error');
                }
            }
        );
    }

    async triggerReindex() {
        try {
            showToast('Starting document reindexing...', 'info');
            
            const response = await fetch('/reindex', { method: 'POST' });
            const result = await response.json();
            
            if (response.ok) {
                showToast(`Reindexing completed: ${result.documents_processed} documents processed`, 'success');
                this.checkSystemStatus();
            } else {
                showToast(`Reindexing failed: ${result.detail}`, 'error');
            }
        } catch (error) {
            showToast('Failed to trigger reindexing', 'error');
        }
    }

    handleInputChange(e) {
        const input = e.target;
        const charCount = input.value.length;
        const maxChars = 2000;
        
        const charCountEl = document.getElementById('charCount');
        if (charCountEl) {
            charCountEl.textContent = `${charCount}/${maxChars}`;
            charCountEl.className = 'char-counter';
            
            if (charCount > maxChars * 0.9) {
                charCountEl.classList.add('warning');
            }
            if (charCount >= maxChars) {
                charCountEl.classList.add('error');
            }
        }
        
        this.updateSendButton();
    }

    updateSendButton() {
        const input = document.getElementById('messageInput');
        const sendBtn = document.getElementById('sendBtn');
        const hasText = input.value.trim().length > 0;
        
        sendBtn.disabled = !hasText;
    }

    saveCurrentSession() {
        if (!this.currentSessionId) return;
        
        const sessionData = this.chatManager.getSessionData();
        this.sessionManager.updateSession(this.currentSessionId, sessionData);
    }

    updateSessionsList() {
        const sessionsList = document.getElementById('sessionList');
        const sessions = this.sessionManager.getAllSessions();
        
        if (sessions.length === 0) {
            sessionsList.innerHTML = `
                <div class="sessions-empty">
                    <i class="fas fa-comments"></i>
                    <h4>No sessions yet</h4>
                    <p>Start a new conversation to begin</p>
                </div>
            `;
            return;
        }

        sessions.sort((a, b) => new Date(b.updatedAt) - new Date(a.updatedAt));

        sessionsList.innerHTML = sessions.map(session => {
            const isActive = session.id === this.currentSessionId;
            const messageCount = session.messages ? session.messages.length : 0;
            
            return `
                <button class="session-item ${isActive ? 'active' : ''}" 
                        data-session-id="${session.id}"
                        onclick="app.switchToSession('${session.id}')">
                    <div class="session-content">
                        <div class="session-title">${escapeHTML(session.title)}</div>
                        <div class="session-meta">
                            <span>${messageCount} message${messageCount !== 1 ? 's' : ''}</span>
                            <span>•</span>
                            <span>${formatDate(session.updatedAt)}</span>
                        </div>
                    </div>
                    <div class="session-actions">
                        <button class="session-action delete" 
                                onclick="event.stopPropagation(); app.deleteSpecificSession('${session.id}')"
                                title="Delete session">
                            <i class="fas fa-trash"></i>
                        </button>
                    </div>
                </button>
            `;
        }).join('');
    }


    updateUI() {
        if (!this.currentSessionId) return;
        
        const session = this.sessionManager.getSession(this.currentSessionId);
        if (!session) return;
        
        const sessionTitleEl = document.getElementById('sessionTitle');
        const sessionInfoEl = document.getElementById('sessionInfo');
        
        if (sessionTitleEl) {
            sessionTitleEl.textContent = session.title;
        }
        
        if (sessionInfoEl) {
            const messageCount = session.messages ? session.messages.length : 0;
            sessionInfoEl.textContent = `${messageCount} message${messageCount !== 1 ? 's' : ''}`;
        }
        
        this.updateSessionsList();
    }

    showModal(title, message, confirmAction) {
        document.getElementById('modalTitle').textContent = title;
        document.getElementById('modalMessage').textContent = message;
        this.pendingAction = confirmAction;
        document.getElementById('modalOverlay').style.display = 'flex';
    }

    toggleMobileSidebar() {
        if (!this.isMobile) return;
        
        const sidebar = document.getElementById('sidebar');
        const overlay = document.getElementById('sidebarOverlay');
        
        const isOpen = sidebar.classList.contains('show');
        
        if (isOpen) {
            this.closeMobileSidebar();
        } else {
            sidebar.classList.add('show');
            overlay.classList.add('show');
        }
    }

    closeMobileSidebar() {
        const sidebar = document.getElementById('sidebar');
        const overlay = document.getElementById('sidebarOverlay');
        
        sidebar.classList.remove('show');
        overlay.classList.remove('show');
    }

    handleResize() {
        this.isMobile = window.innerWidth <= 768;
        
        if (!this.isMobile) {
            this.closeMobileSidebar();
        }
    }
}

document.addEventListener('DOMContentLoaded', () => {
    // Ensure `showToast`, `escapeHTML`, `formatDate` (and potentially `generateTitleFromMessage`) 
    // are available globally or via `this.chatManager` and `this.sessionManager`.
    window.app = new App();
});