import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
    addSessionMessage,
    analyzeFileDependencies,
    archiveRepo,
    chat,
    checkAIHealth,
    checkBackendHealth,
    createSession,
    deleteRepo,
    deleteSession,
    exchangeGitHubCode,
    exportSession,
    getConfig,
    getFileContent,
    getFileTree,
    getGuestStatus,
    getSession,
    getSymbols,
    globalSearch,
    ingestRepo,
    listRepos,
    listSessions,
    login,
    mergeGuestSession,
    refreshAccessToken,
    register,
    restoreRepo,
    sendChatMessage,
    setAuthToken,
    streamChatMessage,
    submitFeedback,
    uploadFile,
} from './api';

const { apiClient, directGetMock, guestCredentialMock } = vi.hoisted(() => ({
    apiClient: {
        defaults: { headers: { common: {} as Record<string, unknown> } },
        interceptors: { request: { use: vi.fn() }, response: { use: vi.fn() } },
        get: vi.fn(),
        post: vi.fn(),
        delete: vi.fn(),
    },
    directGetMock: vi.fn(),
    guestCredentialMock: vi.fn(),
}));

vi.mock('axios', () => ({
    default: {
        create: () => apiClient,
        get: directGetMock,
    },
}));

vi.mock('./guestCredential', () => ({ getGuestCredential: guestCredentialMock }));
vi.mock('./logger', () => ({ logger: { error: vi.fn(), warn: vi.fn() } }));

const data = { ok: true };
const requestInterceptor = apiClient.interceptors.request.use.mock.calls[0]?.[0] as (
    config: { url: string; headers: Record<string, unknown> }
) => Promise<{ url: string; headers: Record<string, unknown> }>;

describe('frontend API contracts', () => {
    beforeEach(() => {
        vi.resetAllMocks();
        apiClient.defaults.headers.common = {};
        apiClient.get.mockResolvedValue({ data });
        apiClient.post.mockResolvedValue({ data });
        apiClient.delete.mockResolvedValue({ data });
        directGetMock.mockResolvedValue({ data });
        guestCredentialMock.mockResolvedValue('signed-guest-token');
    });

    afterEach(() => {
        vi.unstubAllGlobals();
        vi.restoreAllMocks();
    });

    it('formats credential requests and sets or clears bearer auth', async () => {
        await login('person@example.com', 'secret');
        const loginForm = apiClient.post.mock.calls[0][1] as FormData;
        expect(apiClient.post.mock.calls[0][0]).toBe('/auth/login');
        expect(loginForm.get('username')).toBe('person@example.com');
        expect(loginForm.get('password')).toBe('secret');

        await register('person@example.com', 'secret');
        expect(apiClient.post).toHaveBeenLastCalledWith('/auth/register', {
            email: 'person@example.com', password: 'secret',
        });
        await refreshAccessToken('refresh-token');
        expect(apiClient.post).toHaveBeenLastCalledWith('/auth/refresh', { refresh_token: 'refresh-token' });
        await exchangeGitHubCode('code + value');
        expect(apiClient.post.mock.calls.at(-1)?.[0]).toBe('/auth/github/exchange?code=code%20%2B%20value');

        setAuthToken('access-token');
        expect(apiClient.defaults.headers.common.Authorization).toBe('Bearer access-token');
        setAuthToken(null);
        expect(apiClient.defaults.headers.common.Authorization).toBeUndefined();
    });

    it('submits ingestion, normalizes chat sources, and keeps the convenience argument order', async () => {
        await ingestRepo('https://github.com/example/repo', true);
        expect(apiClient.post).toHaveBeenCalledWith('/ingest', {
            repo_url: 'https://github.com/example/repo', force_reindex: true,
        });

        const source = {
            source: 'fallback.py',
            start_line: 2,
            end_line: 3,
            metadata: { source: 'src/auth.py', start_line: 8, end_line: 10 },
        };
        apiClient.post.mockResolvedValueOnce({
            data: { answer: 'Explained', source_documents: [source] },
        });
        const result = await chat('Explain auth', 'repo-1', 'session-1');
        expect(apiClient.post.mock.calls.at(-1)).toEqual(['/chat', {
            query: 'Explain auth', repo_id: 'repo-1', session_id: 'session-1',
        }]);
        expect(result.sources?.[0]).toMatchObject({
            source: 'src/auth.py', start_line: 8, end_line: 10,
        });

        await sendChatMessage('Follow up', 'session-2', 'repo-2');
        expect(apiClient.post.mock.calls.at(-1)?.[1]).toEqual({
            query: 'Follow up', repo_id: 'repo-2', session_id: 'session-2',
        });
    });

    it('routes file, repository, and session operations to their API contracts', async () => {
        await getFileTree('repo-1');
        expect(apiClient.get).toHaveBeenLastCalledWith('/files', { params: { repo_id: 'repo-1' } });
        await getFileContent('src/A file.ts', 'repo-1');
        expect(apiClient.get).toHaveBeenLastCalledWith('/file/src/A%20file.ts', { params: { repo_id: 'repo-1' } });
        await submitFeedback('question', 'answer', 5);
        expect(apiClient.post).toHaveBeenLastCalledWith('/feedback', {
            question: 'question', answer: 'answer', rating: 5, comment: '',
        });
        await listRepos();
        expect(apiClient.get).toHaveBeenLastCalledWith('/repos');
        await deleteRepo('repo-1');
        expect(apiClient.delete).toHaveBeenLastCalledWith('/repos/repo-1');
        await archiveRepo('repo-1');
        expect(apiClient.post).toHaveBeenLastCalledWith('/repos/repo-1/archive');
        await restoreRepo('repo-1');
        expect(apiClient.post).toHaveBeenLastCalledWith('/repos/repo-1/restore');

        await listSessions();
        expect(apiClient.get).toHaveBeenLastCalledWith('/sessions');
        await createSession('Architecture review', 'https://github.com/example/repo');
        expect(apiClient.post).toHaveBeenLastCalledWith('/sessions', {
            name: 'Architecture review', repo_url: 'https://github.com/example/repo',
        });
        await getSession('session-1');
        expect(apiClient.get).toHaveBeenLastCalledWith('/sessions/session-1');
        await deleteSession('session-1');
        expect(apiClient.delete).toHaveBeenLastCalledWith('/sessions/session-1');
        await addSessionMessage('session-1', 'assistant', 'Answer');
        expect(apiClient.post).toHaveBeenLastCalledWith('/sessions/session-1/messages', {
            role: 'assistant', content: 'Answer', sources: undefined,
        });
    });

    it('passes search cancellation, repository IDs, and guest operations through', async () => {
        const controller = new AbortController();
        await globalSearch('needle', true, true, controller.signal);
        expect(apiClient.post).toHaveBeenLastCalledWith('/search', {
            query: 'needle', is_regex: true, case_sensitive: true,
        }, { signal: controller.signal });
        await analyzeFileDependencies('src/auth.py', 'repo-1');
        expect(apiClient.post).toHaveBeenLastCalledWith('/analyze-dependencies', {
            file_path: 'src/auth.py', repo_id: 'repo-1',
        });
        await getSymbols('repo-1');
        expect(apiClient.get).toHaveBeenLastCalledWith('/symbols', { params: { repo_id: 'repo-1' } });
        await getConfig();
        expect(apiClient.get).toHaveBeenLastCalledWith('/config');
        await mergeGuestSession({ guest_session_id: 'guest-1', messages: [] });
        expect(apiClient.post).toHaveBeenLastCalledWith('/guest/merge', {
            guest_session_id: 'guest-1', messages: [],
        });
        await getGuestStatus();
        expect(apiClient.get).toHaveBeenLastCalledWith('/guest/status');
    });

    it('attaches signed guest identity to protected API requests only', async () => {
        const protectedRequest = { url: '/repos', headers: {} };
        await expect(requestInterceptor(protectedRequest)).resolves.toEqual({
            url: '/repos', headers: { 'X-Guest-Session-ID': 'signed-guest-token' },
        });
        expect(guestCredentialMock).toHaveBeenCalledOnce();

        const publicRequest = { url: '/config', headers: {} };
        await requestInterceptor(publicRequest);
        expect(publicRequest.headers).toEqual({});

        const authenticatedRequest = { url: '/chat', headers: { Authorization: 'Bearer token' } };
        await requestInterceptor(authenticatedRequest);
        expect(authenticatedRequest.headers.Authorization).toBe('Bearer token');
        expect(guestCredentialMock).toHaveBeenCalledOnce();
    });

    it('streams SSE callbacks, malformed lines, authorization, and HTTP errors', async () => {
        setAuthToken(null);
        const callbacks = {
            onToken: vi.fn(),
            onSources: vi.fn(),
            onSessionId: vi.fn(),
            onDone: vi.fn(),
            onError: vi.fn(),
        };
        const controller = new AbortController();
        const body = [
            'data: {malformed}',
            'data: {"type":"token","content":"answer"}',
            'data: {"type":"sources","content":[]}',
            'data: {"type":"session_id","content":"session-1"}',
            'data: {"type":"done"}',
            '',
        ].join('\n');
        const fetchMock = vi.fn().mockResolvedValueOnce(new Response(body, { status: 200 }));
        vi.stubGlobal('fetch', fetchMock);

        await streamChatMessage('Question', callbacks, 'session-1', 'repo-1', controller.signal);
        expect(guestCredentialMock).toHaveBeenCalledOnce();
        expect(fetchMock.mock.calls[0]?.[1]).toMatchObject({
            signal: controller.signal,
            body: JSON.stringify({ query: 'Question', repo_id: 'repo-1', session_id: 'session-1' }),
        });
        expect(callbacks.onToken).toHaveBeenCalledWith('answer');
        expect(callbacks.onSources).toHaveBeenCalledWith([]);
        expect(callbacks.onSessionId).toHaveBeenCalledWith('session-1');
        expect(callbacks.onDone).toHaveBeenCalledOnce();

        setAuthToken('access-token');
        fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'Not allowed' }), { status: 403 }));
        await streamChatMessage('Question', callbacks);
        expect(callbacks.onError).toHaveBeenCalledWith('Not allowed');
        expect(fetchMock.mock.calls.at(-1)?.[1].headers.Authorization).toBe('Bearer access-token');
    });

    it('reports empty stream bodies and fallback HTTP errors', async () => {
        const callbacks = {
            onToken: vi.fn(), onSources: vi.fn(), onSessionId: vi.fn(), onDone: vi.fn(), onError: vi.fn(),
        };
        const fetchMock = vi.fn()
            .mockResolvedValueOnce(new Response(null, { status: 200 }))
            .mockResolvedValueOnce(new Response('unstructured failure', { status: 503 }));
        vi.stubGlobal('fetch', fetchMock);

        await streamChatMessage('Question', callbacks);
        expect(callbacks.onError).toHaveBeenCalledWith('No response body');
        await streamChatMessage('Question', callbacks);
        expect(callbacks.onError).toHaveBeenCalledWith('Stream request failed');
    });

    it('uploads files, exports sessions, and checks backend health', async () => {
        const file = new File(['hello'], 'hello.txt', { type: 'text/plain' });
        await uploadFile(file);
        const uploadBody = apiClient.post.mock.calls.at(-1)?.[1] as FormData;
        expect(apiClient.post.mock.calls.at(-1)?.[0]).toBe('/chat/upload');
        expect(uploadBody.get('file')).toBeInstanceOf(File);

        const originalCreate = Object.getOwnPropertyDescriptor(window.URL, 'createObjectURL');
        const originalRevoke = Object.getOwnPropertyDescriptor(window.URL, 'revokeObjectURL');
        Object.defineProperty(window.URL, 'createObjectURL', { configurable: true, value: vi.fn().mockReturnValue('blob:test') });
        Object.defineProperty(window.URL, 'revokeObjectURL', { configurable: true, value: vi.fn() });
        vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
        apiClient.get.mockResolvedValueOnce({
            data: new Blob(['export']),
            headers: { 'content-disposition': 'attachment; filename="review.md"' },
        });
        await exportSession('session-1', 'markdown');
        expect(apiClient.get).toHaveBeenLastCalledWith('/export/sessions/session-1/markdown', { responseType: 'blob' });
        expect(window.URL.revokeObjectURL).toHaveBeenCalledWith('blob:test');
        if (originalCreate) Object.defineProperty(window.URL, 'createObjectURL', originalCreate);
        else Reflect.deleteProperty(window.URL, 'createObjectURL');
        if (originalRevoke) Object.defineProperty(window.URL, 'revokeObjectURL', originalRevoke);
        else Reflect.deleteProperty(window.URL, 'revokeObjectURL');

        await checkBackendHealth();
        expect(directGetMock).toHaveBeenLastCalledWith('/health', { timeout: 5000 });
        await checkAIHealth();
        expect(directGetMock).toHaveBeenLastCalledWith('/health/ai', { timeout: 15000 });
    });
});
