import { useState, useEffect, useRef } from 'react';
import { streamChatMessage, submitFeedback, loadSession, getSymbols } from '../lib/api';
import { useToast } from '../components/Toast';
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
    const [messages, setMessages] = useState<Message[]>([]);
    const [input, setInput] = useState('');
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [suggestions, setSuggestions] = useState<string[]>([]);
    const { addToast } = useToast();

    // Load session messages
    useEffect(() => {
        if (sessionId) {
            loadSession(sessionId).then(session => {
                if (session.messages) {
                    setMessages(session.messages.map(m => ({
                        role: m.role as 'user' | 'assistant',
                        content: m.content,
                        sources: m.sources,
                        timestamp: m.timestamp
                    })));
                }
            }).catch(err => {
                logger.error('Failed to load session:', err);
                addToast('Failed to load session messages', 'error');
            });
        } else {
            setMessages([]);
        }
    }, [sessionId, addToast]);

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

    // Auto-complete suggestions
    useEffect(() => {
        if (input.includes('@') && !input.endsWith(' ')) {
            const match = input.match(/@(\w*)$/);
            if (match) {
                const query = match[1].toLowerCase();
                getSymbols()
                    .then(data => {
                        const allSuggestions = [
                            ...data.files.map((f: string) => ({ type: 'file', name: f })),
                            ...data.symbols.map((s: any) => ({ type: s.type, name: s.name, file: s.file }))
                        ];
                        const filtered = allSuggestions
                            .filter((s: { type: string; name: string }) => s.name.toLowerCase().includes(query))
                            .slice(0, 10);
                        setSuggestions(filtered.map((s: { type: string; name: string }) =>
                            s.type === 'file' ? s.name : `${s.name} (${s.type})`
                        ));
                    })
                    .catch(() => setSuggestions([]));
            } else {
                setSuggestions([]);
            }
        } else {
            setSuggestions([]);
        }
    }, [input]);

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
        setMessages(prev => [...prev, userMessage]);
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
            setMessages(prev => [...prev, {
                role: 'assistant',
                content: '',
                timestamp: Date.now()
            }]);

            await streamChatMessage(fullQuery, {
                onToken: (token: string) => {
                    streamBufferRef.current += token;
                    const currentContent = streamBufferRef.current;
                    setMessages(prev => {
                        const updated = [...prev];
                        const lastMsg = updated[updated.length - 1];
                        if (lastMsg?.role === 'assistant') {
                            updated[updated.length - 1] = { ...lastMsg, content: currentContent };
                        }
                        return updated;
                    });
                },
                onSources: (sources: any[]) => {
                    setMessages(prev => {
                        const updated = [...prev];
                        const lastMsg = updated[updated.length - 1];
                        if (lastMsg?.role === 'assistant') {
                            updated[updated.length - 1] = { ...lastMsg, sources };
                        }
                        return updated;
                    });
                },
                onSessionId: (createdSessionId: string) => {
                    onSessionCreated?.(createdSessionId);
                },
                onDone: () => {
                    setLoading(false);
                },
                onError: (errorMsg: string) => {
                    setError(errorMsg);
                    setLoading(false);
                    // Remove the empty assistant message if no content was streamed
                    if (!streamBufferRef.current) {
                        setMessages(prev => prev.filter((_, i) => i !== prev.length - 1));
                    }
                }
            }, sessionId || undefined, repoId);

            setLoading(false);
        } catch {
            // A stream may have reached the provider before the connection breaks.
            // Retrying automatically could create a second charged answer.
            setMessages(prev => prev.filter(m => !(m.role === 'assistant' && m.content === '' && m === prev[prev.length - 1])));
            setError('The connection ended before the response completed. Use Retry to send a new request.');
            setLoading(false);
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
