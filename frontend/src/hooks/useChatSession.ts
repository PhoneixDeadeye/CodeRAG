import { useState, useEffect, useRef, useCallback } from 'react';
import type { SetStateAction } from 'react';
import { streamChatMessage, submitFeedback, loadSession, getSymbols } from '../lib/api';
import { GuestCredentialError } from '../lib/guestCredential';
import { useToast } from '../components/toastContext';
import type { Message } from '../components/chat/MessageBubble';
import { logger } from '../lib/logger';

interface UseChatSessionProps {
    sessionId: string | null;
    repoId?: string;
    contextFiles: string[];
    onNewChat?: () => void;
    onSessionCreated?: (sessionId: string) => void;
}

export function useChatSession({
    sessionId,
    repoId,
    contextFiles,
    onNewChat,
    onSessionCreated,
}: UseChatSessionProps) {
    const [messagesBySession, setMessagesBySession] = useState<Map<string | null, Message[]>>(() => new Map());
    const updateMessagesForSession = useCallback((targetSessionId: string | null, update: SetStateAction<Message[]>) => {
        setMessagesBySession(current => {
            const currentMessages = current.get(targetSessionId) ?? [];
            const nextMessages = typeof update === 'function'
                ? update(currentMessages)
                : update;
            const next = new Map(current);
            next.delete(targetSessionId);
            next.set(targetSessionId, nextMessages);
            // Keep session navigation useful without allowing this cache to grow
            // indefinitely in a long-lived browser tab.
            while (next.size > 20) {
                const oldestSession = next.keys().next().value;
                if (oldestSession === undefined) break;
                next.delete(oldestSession);
            }
            return next;
        });
    }, []);
    const messages = messagesBySession.get(sessionId) ?? [];
    const setMessages = useCallback((update: SetStateAction<Message[]>) => {
        updateMessagesForSession(sessionId, update);
    }, [sessionId, updateMessagesForSession]);
    const [input, setInput] = useState('');
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [suggestionResult, setSuggestionResult] = useState<{ query: string; values: string[] } | null>(null);
    const autocompleteQuery = input.includes('@') && !input.endsWith(' ')
        ? input.match(/@(\w*)$/)?.[1].toLowerCase() ?? null
        : null;
    const suggestions = suggestionResult?.query === autocompleteQuery
        ? suggestionResult.values
        : [];
    const { addToast } = useToast();
    const activeStreamRef = useRef<AbortController | null>(null);
    const requestGenerationRef = useRef(0);
    const skipSessionLoadRef = useRef<string | null>(null);

    // The app dispatches this when the user starts a new chat. Reset immediately
    // and abort the fetch so an obsolete paid generation cannot update the new chat.
    useEffect(() => {
        const handleNewChat = () => {
            requestGenerationRef.current += 1;
            activeStreamRef.current?.abort();
            activeStreamRef.current = null;
            setMessagesBySession(new Map());
            setInput('');
            setError(null);
            setLoading(false);
        };

        window.addEventListener('newChat', handleNewChat);
        return () => {
            window.removeEventListener('newChat', handleNewChat);
            requestGenerationRef.current += 1;
            activeStreamRef.current?.abort();
            activeStreamRef.current = null;
        };
    }, []);

    // Load session messages
    useEffect(() => {
        if (!sessionId) return;
        if (skipSessionLoadRef.current === sessionId) {
            skipSessionLoadRef.current = null;
            return;
        }

        let active = true;
        loadSession(sessionId).then(session => {
            if (!active || !session.messages) return;
            setMessages(session.messages.map(m => ({
                role: m.role as 'user' | 'assistant',
                content: m.content,
                sources: m.sources,
                timestamp: m.timestamp
            })));
        }).catch(err => {
            if (!active) return;
            logger.error('Failed to load session:', err);
            addToast('Failed to load session messages', 'error');
        });

        return () => { active = false; };
    }, [sessionId, addToast, setMessages]);

    // Handle file explanation requests
    useEffect(() => {
        const handleExplainFile = (event: CustomEvent) => {
            if (event.detail.isCode) {
                setInput(event.detail.filePath);
            } else {
                setInput(`Explain the code in ${event.detail.filePath}`);
            }
        };

        window.addEventListener('explainFile', handleExplainFile as EventListener);
        return () => window.removeEventListener('explainFile', handleExplainFile as EventListener);
    }, []);

    // Auto-complete suggestions. Results are tagged with the query so stale
    // requests cannot flash suggestions for a previous input.
    useEffect(() => {
        if (autocompleteQuery === null) return;

        const query = autocompleteQuery;
        let active = true;
        getSymbols()
            .then(data => {
                if (!active) return;
                const allSuggestions = [
                    ...data.files.map((f: string) => ({ type: 'file', name: f })),
                    ...data.symbols.map(s => ({ type: s.type, name: s.name, file: s.file }))
                ];
                const filtered = allSuggestions
                    .filter((s: { type: string; name: string }) => s.name.toLowerCase().includes(query))
                    .slice(0, 10);
                setSuggestionResult({
                    query,
                    values: filtered.map((s: { type: string; name: string }) =>
                        s.type === 'file' ? s.name : `${s.name} (${s.type})`
                    )
                });
            })
            .catch(() => {
                if (active) setSuggestionResult({ query, values: [] });
            });

        return () => { active = false; };
    }, [autocompleteQuery]);

    const streamBufferRef = useRef('');

    const handleSendMessage = async (overrideMessage?: string | React.MouseEvent) => {
        const messageToSend = typeof overrideMessage === 'string' ? overrideMessage : input.trim();
        if (!messageToSend || loading) return;

        // Slash commands
        if (messageToSend.startsWith('/')) {
            const command = messageToSend.toLowerCase().trim();
            setInput('');
            if (command === '/clear') {
                setMessages([]);
                return;
            }
            if (command === '/reset') {
                onNewChat?.();
                return;
            }
            if (command === '/help') {
                setMessages(prev => [...prev, {
                    role: 'assistant',
                    content: `**Available Commands:**\n- \`/clear\` - Clear chat\n- \`/reset\` - New session\n- \`/help\` - Show help`,
                    timestamp: Date.now()
                }]);
                return;
            }
            setMessages(prev => [...prev, {
                role: 'assistant',
                content: `Unknown command: \`${command}\``,
                timestamp: Date.now()
            }]);
            return;
        }

        const userMessage: Message = { role: 'user', content: messageToSend, timestamp: Date.now() };
        let activeSessionId = sessionId;
        const requestGeneration = requestGenerationRef.current;
        const streamController = new AbortController();
        activeStreamRef.current = streamController;
        const setStreamMessages = (update: SetStateAction<Message[]>) => {
            updateMessagesForSession(activeSessionId, update);
        };
        setStreamMessages(prev => [...prev, userMessage]);
        setInput('');
        setLoading(true);
        setError(null);

        let fullQuery = messageToSend;
        if (contextFiles.length > 0) {
            fullQuery = `[Context files: ${contextFiles.join(', ')}]\n\n${messageToSend}`;
        }

        // Try streaming first, fall back to regular chat
        try {
            streamBufferRef.current = '';

            // Add empty assistant message that we'll fill with streamed tokens
            setStreamMessages(prev => [...prev, {
                role: 'assistant',
                content: '',
                timestamp: Date.now()
            }]);

            await streamChatMessage(fullQuery, {
                onToken: (token: string) => {
                    if (requestGeneration !== requestGenerationRef.current) return;
                    streamBufferRef.current += token;
                    const currentContent = streamBufferRef.current;
                    setStreamMessages(prev => {
                        const updated = [...prev];
                        const lastMsg = updated[updated.length - 1];
                        if (lastMsg?.role === 'assistant') {
                            updated[updated.length - 1] = { ...lastMsg, content: currentContent };
                        }
                        return updated;
                    });
                },
                onSources: (sources) => {
                    if (requestGeneration !== requestGenerationRef.current) return;
                    setStreamMessages(prev => {
                        const updated = [...prev];
                        const lastMsg = updated[updated.length - 1];
                        if (lastMsg?.role === 'assistant') {
                            updated[updated.length - 1] = { ...lastMsg, sources };
                        }
                        return updated;
                    });
                },
                onSessionId: (createdSessionId: string) => {
                    if (requestGeneration !== requestGenerationRef.current) return;
                    const previousSessionId = activeSessionId;
                    if (previousSessionId !== createdSessionId && onSessionCreated) {
                        setMessagesBySession(current => {
                            const currentMessages = current.get(previousSessionId) ?? [];
                            const next = new Map(current);
                            next.delete(previousSessionId);
                            next.delete(createdSessionId);
                            next.set(createdSessionId, currentMessages);
                            return next;
                        });
                        activeSessionId = createdSessionId;
                        skipSessionLoadRef.current = createdSessionId;
                    }
                    onSessionCreated?.(createdSessionId);
                },
                onDone: () => {
                    if (requestGeneration !== requestGenerationRef.current) return;
                    setLoading(false);
                },
                onError: (errorMsg: string) => {
                    if (requestGeneration !== requestGenerationRef.current) return;
                    setError(errorMsg);
                    setLoading(false);
                    // Remove the empty assistant message if no content was streamed
                    if (!streamBufferRef.current) {
                        setStreamMessages(prev => prev.filter((_, i) => i !== prev.length - 1));
                    }
                }
            }, sessionId || undefined, repoId, streamController.signal);

            if (requestGeneration === requestGenerationRef.current) setLoading(false);
        } catch (error: unknown) {
            if (requestGeneration !== requestGenerationRef.current) return;
            // A stream may have reached the provider before the connection breaks.
            // Retrying automatically could create a second charged answer.
            setStreamMessages(prev => prev.filter(m => !(m.role === 'assistant' && m.content === '' && m === prev[prev.length - 1])));
            setError(error instanceof GuestCredentialError
                ? error.message
                : 'The connection ended before the response completed. Use Retry to send a new request.');
            setLoading(false);
        } finally {
            if (activeStreamRef.current === streamController) activeStreamRef.current = null;
        }
    };

    const handleFeedback = async (index: number, isPositive: boolean) => {
        try {
            const msg = messages[index];
            const prevMsg = index > 0 ? messages[index - 1] : null;
            const question = prevMsg?.role === 'user' ? prevMsg.content : '';
            await submitFeedback(question, msg.content, isPositive ? 5 : 1, '');
        } catch (err) {
            logger.error('Feedback failed', err);
        }
    };

    const handleSuggestionClick = (suggestion: string) => {
        const match = input.match(/@\w*$/);
        if (match) {
            setInput(input.replace(/@\w*$/, '@' + suggestion + ' '));
        }
    };

    return {
        messages,
        input,
        setInput,
        loading,
        error,
        setError,
        suggestions,
        handleSendMessage,
        handleFeedback,
        handleSuggestionClick
    };
}
