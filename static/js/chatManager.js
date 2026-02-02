/**
 * Chat Manager
 * Handles chat interface, message display, animations, and chat-specific functionality
 */
class ChatManager {
    constructor(sessionManager) {
        this.sessionManager = sessionManager;
        this.currentSession = null;
        this.messageContainer = document.getElementById('messagesContainer');
        this.messageIdCounter = 0;
        this.init();
    }

    /**
     * Initialize chat manager
     */
    init() {
    this.bindMessageEvents();
}


    /**
     * Bind global message-related events
     */
    bindMessageEvents() {
        // Placeholder: Events like enter key, sending messages, etc.
    }

    /**
     * Load a session into the chat interface
     */
    loadSession(session) {
        this.currentSession = {
            ...session,
            messages: session.messages.map(msg => ({ ...msg }))
        };

        console.log(`🔄 ChatManager.loadSession - Clearing messages and loading ${this.currentSession.messages.length} new messages`);
        this.clearMessages();

        if (this.currentSession.messages.length > 0) {
            const cleanedMessages = this.currentSession.messages.filter(msg => msg.sender !== 'thinking');
            this.currentSession.messages = cleanedMessages;
            
            console.log(`📝 Displaying ${cleanedMessages.length} cleaned messages`);

            cleanedMessages.forEach((message, index) => {
                if (!message.id) message.id = this.generateMessageId();
                if (message.sender === 'assistant' || message.sender === 'ai') message.sender = 'bot';
                
                console.log(`  Message ${index + 1}: sender=${message.sender}, content="${message.content.substring(0, 50)}..."`);
                
                // Pass false for 'animate' and call applyHighlight separately
                const element = this.displayMessage(message, false); 
                
                // IMPORTANT: Apply highlighting to loaded code blocks
                if (message.sender === 'bot') { 
                    this.applySyntaxHighlighting(message.id);
                }
            });

            this.scrollToBottom();
        } else {
            console.log(`📭 No messages to display, showing empty state`);
            this.showEmptyState();
        }
    }

    /**
     * Add a new message
     */
    addMessage(sender, content, animate = true) {
    const safeContent = typeof content === "string" ? content : String(content || "");

    const message = {
        id: this.generateMessageId(),
        sender,
        content: safeContent,
        timestamp: new Date().toISOString()
    };

    this.hideEmptyState();
    const messageElement = this.displayMessage(message, animate);

    if (sender === 'user' || sender === 'bot') {
        this.applySyntaxHighlighting(message.id);
    }

    this.scrollToBottom();
    return { message, messageElement };
}


    /**
     * Update an existing message (used for streaming)
     */
    updateMessage(messageId, newContent) {
        if (!this.currentSession || !this.currentSession.messages) return;

        const messageIndex = this.currentSession.messages.findIndex(msg => msg.id === messageId);
        
        if (messageIndex !== -1) {
            // Update model state
            if (this.currentSession.messages[messageIndex].sender === 'thinking') {
                this.currentSession.messages[messageIndex].sender = 'bot';
            }
            this.currentSession.messages[messageIndex].content = newContent;
        }

        const messageElement = document.querySelector(`[data-message-id="${messageId}"]`);
        if (messageElement) {
            // Update UI classes
            if (messageElement.classList.contains('thinking')) {
                messageElement.classList.replace('thinking', 'bot');
            }

            const avatar = messageElement.querySelector('.message-avatar');
            if (avatar && avatar.classList.contains('thinking')) {
                avatar.classList.remove('thinking');
                avatar.textContent = 'A';
                avatar.title = 'AI Assistant';
            }

            const bubble = messageElement.querySelector('.message-bubble');
            if (bubble) {
                bubble.classList.remove('thinking-bubble');
                
                // IMPORTANT: Use marked.parse for streaming content update
                bubble.innerHTML = this.formatMessageContent(newContent); 
                
                // Re-add copy buttons on update (optional, but ensures they appear quickly)
                this.addCopyButtonsToCode(bubble);
            }
        }

        this.scrollToBottom();
    }

    /**
     * Generate unique message ID
     */
    generateMessageId() {
        return `msg_${Date.now()}_${++this.messageIdCounter}`;
    }

    /**
     * Display a message in the chat interface with animation
     */
    displayMessage(message, animate = true) {
        const messageElement = this.createMessageElement(message);

        if (animate) {
            messageElement.style.opacity = '0';
            messageElement.style.transform = 'translateY(20px)';
        }

        this.messageContainer.appendChild(messageElement);

        if (animate) {
            requestAnimationFrame(() => {
                messageElement.style.transition = 'all 0.3s ease';
                messageElement.style.opacity = '1';
                messageElement.style.transform = 'translateY(0)';
            });
        }

        this.bindMessageActions(messageElement, message);

        return messageElement;
    }

    /**
     * Create message HTML element
     */
    createMessageElement(message) {
        const messageDiv = document.createElement('div');
        messageDiv.className = `message ${message.sender}`;
        messageDiv.dataset.messageId = message.id;

        const avatar = this.createAvatarElement(message.sender);
        const content = this.createMessageContent(message);

        if (message.sender === 'user') {
            messageDiv.appendChild(content);
            messageDiv.appendChild(avatar);
        } else {
            messageDiv.appendChild(avatar);
            messageDiv.appendChild(content);
        }

        return messageDiv;
    }

    /**
     * Create avatar element for a message
     */
    createAvatarElement(sender) {
        const avatar = document.createElement('div');
        avatar.className = 'message-avatar';

        if (sender === 'user') {
            avatar.textContent = 'U';
            avatar.title = 'You';
        } else if (sender === 'thinking') {
            avatar.textContent = '...';
            avatar.title = 'AI thinking';
            avatar.classList.add('thinking');
        } else {
            avatar.textContent = 'A';
            avatar.title = 'AI Assistant';
        }

        return avatar;
    }

    /**
     * Create message content element
     */
    createMessageContent(message) {
        const contentDiv = document.createElement('div');
        contentDiv.className = 'message-content';

        const bubble = document.createElement('div');
        bubble.className = 'message-bubble';

        if (message.sender === 'thinking') {
            bubble.classList.add('thinking-bubble');
            bubble.innerHTML = '<span class="thinking-dots">●●●</span>';
        } else {
            bubble.innerHTML = this.formatMessageContent(message.content);
            setTimeout(() => this.addCopyButtonsToCode(bubble), 50);
        }

        const meta = document.createElement('div');
        meta.className = 'message-meta';

        const time = document.createElement('span');
        time.className = 'message-time';
        time.textContent = this.formatTime(message.timestamp);

        const actions = document.createElement('div');
        actions.className = 'message-actions';

        if (message.sender !== 'thinking') {
            actions.innerHTML = `
                <button class="message-action copy-btn" title="Copy message">
                    <i class="fas fa-copy"></i>
                </button>
            `;
        }

        meta.appendChild(time);
        meta.appendChild(actions);

        contentDiv.appendChild(bubble);
        contentDiv.appendChild(meta);

        return contentDiv;
    }

    /**
     * Format message content
     */
    formatMessageContent(content) {
        if (typeof marked !== 'undefined') {
            return marked.parse(content);
        } else {
            let escaped = this.escapeHTML(content);
            return escaped.replace(/\n/g, '<br>');
        }
    }
    
    /**
     * Apply syntax highlighting
     */
    applySyntaxHighlighting(messageId) {
        if (typeof hljs === 'undefined') return;
        const messageElement = document.querySelector(`[data-message-id="${messageId}"]`);
        if (messageElement) {
            const codeBlocks = messageElement.querySelectorAll('pre code');
            codeBlocks.forEach(el => hljs.highlightElement(el));
        }
    }

    escapeHTML(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }

    /**
     * Add copy buttons to code blocks
     */
    addCopyButtonsToCode(container = this.messageContainer) {
        const codeBlocks = container.querySelectorAll('pre code');
        codeBlocks.forEach(codeBlock => {
            const pre = codeBlock.parentElement;
            if (pre.querySelector('.code-actions')) return; 
            let language = 'text';
            const classMatch = codeBlock.className.match(/language-(\w+)/);
            if (classMatch && classMatch[1]) {
                language = classMatch[1];
                language = language.charAt(0).toUpperCase() + language.slice(1);
            }
            const actionsDiv = document.createElement('div');
            actionsDiv.className = 'code-actions';
            const langLabel = document.createElement('span');
            langLabel.className = 'code-lang-label';
            langLabel.textContent = language;
            const copyBtn = document.createElement('button');
            copyBtn.className = 'btn btn-sm btn-outline-secondary code-copy-btn';
            copyBtn.innerHTML = '<i class="fas fa-copy"></i>';
            copyBtn.title = 'Copy code';
            actionsDiv.appendChild(langLabel);
            actionsDiv.appendChild(copyBtn);
            pre.style.position = 'relative';
            pre.appendChild(actionsDiv);
            copyBtn.addEventListener('click', async () => {
                const code = codeBlock.textContent;
                const success = await this.copyToClipboard(code);
                if (success) {
                    const icon = copyBtn.querySelector('i');
                    const originalClass = icon.className;
                    icon.className = 'fas fa-check';
                    setTimeout(() => icon.className = originalClass, 1000);
                    this.showToast('Code copied to clipboard', 'success');
                }
            });
        });
    }

    /**
     * Format timestamp
     */
    formatTime(timestamp) {
        const date = new Date(timestamp);
        const now = new Date();
        const diffHours = (now - date) / (1000 * 60 * 60);
        if (diffHours < 24) return date.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit', hour12: true });
        else if (diffHours < 24 * 7) return date.toLocaleDateString('en-US', { weekday: 'short', hour: 'numeric', minute: '2-digit', hour12: true });
        else return date.toLocaleDateString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', hour12: true });
    }

    /**
     * Bind message actions like copy button
     */
    bindMessageActions(messageElement, message) {
        const copyBtn = messageElement.querySelector('.copy-btn');
        if (copyBtn) {
            copyBtn.addEventListener('click', e => {
                e.stopPropagation();
                this.copyMessage(message, copyBtn);
            });
        }
    }

    async copyMessage(message, buttonElement) {
        try {
            const success = await this.copyToClipboard(message.content);
            if (success) {
                const icon = buttonElement.querySelector('i');
                const originalClass = icon.className;
                icon.className = 'fas fa-check';
                buttonElement.classList.add('copy-success');
                setTimeout(() => {
                    icon.className = originalClass;
                    buttonElement.classList.remove('copy-success');
                }, 1000);
                this.showToast('Message copied to clipboard', 'success');
            }
        } catch (err) {
            console.error(err);
            this.showToast('Failed to copy message', 'error');
        }
    }

    async copyToClipboard(text) {
        try {
            if (navigator.clipboard && window.isSecureContext) {
                await navigator.clipboard.writeText(text);
                return true;
            } else {
                return this.copyToClipboardFallback(text);
            }
        } catch {
            return this.copyToClipboardFallback(text);
        }
    }

    copyToClipboardFallback(text) {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.top = '0';
        ta.style.left = '0';
        ta.style.width = '2em';
        ta.style.height = '2em';
        ta.style.padding = '0';
        ta.style.border = 'none';
        ta.style.outline = 'none';
        ta.style.boxShadow = 'none';
        ta.style.background = 'transparent';
        document.body.appendChild(ta);
        ta.focus();
        ta.select();
        try { return document.execCommand('copy'); }
        catch (err) { console.error(err); return false; }
        finally { document.body.removeChild(ta); }
    }

    showToast(message, type) {
        if (typeof showToast === 'function') showToast(message, type);
        else console.log(`Toast [${type}]: ${message}`);
    }

    clearMessages() {
        this.messageContainer.innerHTML = '';
    }

    showEmptyState() {
        if (this.messageContainer.children.length === 0) {
            const emptyState = document.createElement('div');
            emptyState.className = 'empty-state';
            emptyState.innerHTML = `
                <i class="fas fa-comments"></i>
                <h3>Start a conversation</h3>
                <p>Send a message to begin chatting with the bot</p>
            `;
            this.messageContainer.appendChild(emptyState);
        }
    }

    hideEmptyState() {
        const empty = this.messageContainer.querySelector('.empty-state');
        if (empty) empty.remove();
    }

    scrollToBottom() {
        setTimeout(() => {
            this.messageContainer.scrollTo({ top: this.messageContainer.scrollHeight, behavior: 'smooth' });
        }, 50);
    }

    /**
     * Get current session data (deep clone)
     */
    getSessionData() {
        if (!this.currentSession) return null;
        return {
            ...this.currentSession,
            messages: this.currentSession.messages.map(msg => ({ ...msg }))
        };
    }

    /**
     * Delete a session both on backend and frontend
     */
    deleteSession(sessionId) {
        if (!sessionId) return;

        // Call backend API to delete session from DB
        fetch(`/api/session/${sessionId}`, {
            method: 'DELETE',
        })
        .then(response => response.json())
        .then(data => {
            if (data.status === 'deleted') {
                console.log(`Session ${sessionId} deleted successfully`);

                // Remove current session if it's the one deleted
                if (this.currentSession && this.currentSession.session_id === sessionId) {
                    this.currentSession = null;
                    this.clearMessages();
                    this.showEmptyState();
                }

                // Remove session from sessionManager's local list
                const index = this.sessionManager.sessions.findIndex(s => s.session_id === sessionId);
                if (index !== -1) this.sessionManager.sessions.splice(index, 1);

                // Optionally, load another session automatically
                if (this.sessionManager.sessions.length > 0) {
                    this.loadSession(this.sessionManager.sessions[0]);
                }
            } else {
                console.error('Failed to delete session:', data);
            }
        })
        .catch(err => console.error('Error deleting session:', err));
    }
}
