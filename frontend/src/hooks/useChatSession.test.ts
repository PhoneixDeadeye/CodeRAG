import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { SessionResponse, StreamCallbacks, SymbolsResponse } from '../lib/api';
import { useChatSession } from './useChatSession';
import { GuestCredentialError } from '../lib/guestCredential';

const { loadSessionMock, getSymbolsMock, streamChatMessageMock, addToastMock } = vi.hoisted(() => ({
  loadSessionMock: vi.fn(),
  getSymbolsMock: vi.fn(),
  streamChatMessageMock: vi.fn(),
  addToastMock: vi.fn(),
}));

vi.mock('../lib/api', () => ({
  loadSession: loadSessionMock,
  getSymbols: getSymbolsMock,
  streamChatMessage: streamChatMessageMock,
  submitFeedback: vi.fn(),
}));

vi.mock('../components/toastContext', () => ({
  useToast: () => ({ addToast: addToastMock }),
}));

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((resolvePromise, rejectPromise) => {
    resolve = resolvePromise;
    reject = rejectPromise;
  });
  return { promise, resolve, reject };
}

function sessionResponse(sessionId: string, content: string): SessionResponse {
  return {
    session: {
      id: sessionId,
      name: sessionId,
      repo_url: null,
      created_at: '2026-12-02T00:00:00Z',
      updated_at: '2026-12-02T00:00:00Z',
    },
    messages: [{
      id: `message-${sessionId}`,
      session_id: sessionId,
      role: 'assistant',
      content,
      timestamp: 1,
      created_at: '2026-12-02T00:00:00Z',
    }],
  };
}

describe('useChatSession', () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it('shows only the selected session and ignores an older session response', async () => {
    const firstSession = deferred<SessionResponse>();
    loadSessionMock.mockImplementation((sessionId: string) => (
      sessionId === 'first'
        ? firstSession.promise
        : Promise.resolve(sessionResponse('second', 'Second session answer'))
    ));

    const { result, rerender } = renderHook(
      ({ sessionId }: { sessionId: string | null }) => useChatSession({ sessionId, contextFiles: [] }),
      { initialProps: { sessionId: 'first' as string | null } },
    );

    rerender({ sessionId: 'second' });
    await waitFor(() => expect(result.current.messages[0]?.content).toBe('Second session answer'));

    await act(async () => {
      firstSession.resolve(sessionResponse('first', 'Stale first session answer'));
      await firstSession.promise;
    });
    expect(result.current.messages.map(message => message.content)).toEqual(['Second session answer']);

    rerender({ sessionId: null });
    expect(result.current.messages).toEqual([]);
  });

  it('does not show stale autocomplete results for a newer query', async () => {
    const shortQuery = deferred<SymbolsResponse>();
    const currentQuery = deferred<SymbolsResponse>();
    getSymbolsMock.mockReturnValueOnce(shortQuery.promise).mockReturnValueOnce(currentQuery.promise);

    const { result } = renderHook(() => useChatSession({ sessionId: null, contextFiles: [] }));
    act(() => result.current.setInput('@re'));
    await waitFor(() => expect(getSymbolsMock).toHaveBeenCalledTimes(1));

    act(() => result.current.setInput('@rea'));
    await waitFor(() => expect(getSymbolsMock).toHaveBeenCalledTimes(2));

    await act(async () => {
      shortQuery.resolve({ files: ['ReactOld.tsx'], symbols: [] });
      await shortQuery.promise;
    });
    expect(result.current.suggestions).toEqual([]);

    await act(async () => {
      currentQuery.resolve({ files: ['README.md', 'React.tsx'], symbols: [] });
      await currentQuery.promise;
    });
    await waitFor(() => expect(result.current.suggestions).toEqual(['README.md', 'React.tsx']));
  });

  it('moves draft messages to a newly created session while streaming', async () => {
    const streamState: { callbacks?: StreamCallbacks; finish?: () => void } = {};
    streamChatMessageMock.mockImplementation((_query, streamCallbacks, _sessionId, _repoId, signal) => {
      streamState.callbacks = streamCallbacks;
      return new Promise<void>(resolve => {
        streamState.finish = resolve;
        signal.addEventListener('abort', resolve, { once: true });
      });
    });

    const updatePropsRef: { current?: (props: { sessionId: string | null }) => void } = {};
    const { result, rerender } = renderHook(
      ({ sessionId }: { sessionId: string | null }) => useChatSession({
        sessionId,
        contextFiles: ['src/main.py'],
        onSessionCreated: createdSessionId => updatePropsRef.current?.({ sessionId: createdSessionId }),
      }),
      { initialProps: { sessionId: null as string | null } },
    );
    updatePropsRef.current = rerender;

    let sendPromise!: Promise<void>;
    act(() => { sendPromise = result.current.handleSendMessage('Explain this repository'); });
    await waitFor(() => expect(streamChatMessageMock).toHaveBeenCalledOnce());
    expect(streamChatMessageMock.mock.calls[0]?.[0]).toContain('[Context files: src/main.py]');
    act(() => streamState.callbacks?.onSessionId('created-session'));
    expect(result.current.messages.map(message => message.content)).toEqual(['Explain this repository', '']);

    act(() => streamState.callbacks?.onToken('Repository summary'));
    expect(result.current.messages.map(message => message.content)).toEqual([
      'Explain this repository',
      'Repository summary',
    ]);
    expect(loadSessionMock).not.toHaveBeenCalled();

    act(() => streamState.callbacks?.onDone());
    streamState.finish?.();
    await act(async () => { await sendPromise; });
  });

  it('shows a useful guest rate-limit error instead of a generic stream failure', async () => {
    streamChatMessageMock.mockRejectedValue(new GuestCredentialError(
      'Too many guest sessions were requested from this network. Wait a moment, then retry.',
    ));

    const { result } = renderHook(() => useChatSession({ sessionId: null, contextFiles: [] }));
    act(() => result.current.setInput('Explain the repository'));
    await act(async () => result.current.handleSendMessage());

    expect(result.current.error).toMatch(/wait a moment, then retry/i);
    expect(result.current.messages.some(message => message.content === 'Explain the repository')).toBe(true);
  });

  it('aborts the active stream and ignores late tokens when a new chat starts', async () => {
    const streamState: { callbacks?: StreamCallbacks; signal?: AbortSignal } = {};
    streamChatMessageMock.mockImplementation((_query, streamCallbacks, _sessionId, _repoId, requestSignal) => {
      streamState.callbacks = streamCallbacks;
      streamState.signal = requestSignal;
      return new Promise<void>(resolve => {
        requestSignal.addEventListener('abort', resolve, { once: true });
      });
    });

    const { result } = renderHook(() => useChatSession({ sessionId: null, contextFiles: [] }));
    let sendPromise!: Promise<void>;
    act(() => { sendPromise = result.current.handleSendMessage('This request should be cancelled'); });
    await waitFor(() => expect(streamChatMessageMock).toHaveBeenCalledOnce());

    act(() => window.dispatchEvent(new Event('newChat')));
    expect(streamState.signal?.aborted).toBe(true);
    expect(result.current.messages).toEqual([]);
    expect(result.current.loading).toBe(false);

    act(() => streamState.callbacks?.onToken('late answer'));
    expect(result.current.messages).toEqual([]);
    await act(async () => { await sendPromise; });
  });

  it('handles local commands without calling the chat provider', async () => {
    const onNewChat = vi.fn();
    const { result } = renderHook(() => useChatSession({
      sessionId: null,
      contextFiles: [],
      onNewChat,
    }));

    await act(async () => { await result.current.handleSendMessage('/help'); });
    expect(result.current.messages[0]?.content).toContain('Available Commands');
    await act(async () => { await result.current.handleSendMessage('/clear'); });
    expect(result.current.messages).toEqual([]);
    await act(async () => { await result.current.handleSendMessage('/reset'); });

    expect(onNewChat).toHaveBeenCalledOnce();
    expect(streamChatMessageMock).not.toHaveBeenCalled();
  });

  it('removes an empty assistant response and reports a stream error', async () => {
    const streamState: { callbacks?: StreamCallbacks; finish?: () => void } = {};
    streamChatMessageMock.mockImplementation((_query, streamCallbacks) => {
      streamState.callbacks = streamCallbacks;
      return new Promise<void>(resolve => { streamState.finish = resolve; });
    });

    const { result } = renderHook(() => useChatSession({ sessionId: null, contextFiles: [] }));
    let sendPromise!: Promise<void>;
    act(() => { sendPromise = result.current.handleSendMessage('What failed?'); });
    await waitFor(() => expect(streamChatMessageMock).toHaveBeenCalledOnce());
    act(() => streamState.callbacks?.onError('Provider unavailable'));

    expect(result.current.error).toBe('Provider unavailable');
    expect(result.current.loading).toBe(false);
    expect(result.current.messages.map(message => message.content)).toEqual(['What failed?']);
    streamState.finish?.();
    await act(async () => { await sendPromise; });
  });
});
