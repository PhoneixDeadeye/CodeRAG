import type { ReactNode } from 'react';
import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider, useAuth } from './AuthContext';

const {
    setAuthTokenMock,
    loginMock,
    registerMock,
    mergeGuestSessionMock,
    refreshAccessTokenMock,
    exchangeGitHubCodeMock,
    getGuestSessionIdMock,
    exportGuestDataForMergeMock,
    clearGuestSessionMock,
    hasGuestDataMock,
    discardGuestCredentialMock,
    logErrorMock,
} = vi.hoisted(() => ({
    setAuthTokenMock: vi.fn(),
    loginMock: vi.fn(),
    registerMock: vi.fn(),
    mergeGuestSessionMock: vi.fn(),
    refreshAccessTokenMock: vi.fn(),
    exchangeGitHubCodeMock: vi.fn(),
    getGuestSessionIdMock: vi.fn(),
    exportGuestDataForMergeMock: vi.fn(),
    clearGuestSessionMock: vi.fn(),
    hasGuestDataMock: vi.fn(),
    discardGuestCredentialMock: vi.fn(),
    logErrorMock: vi.fn(),
}));

vi.mock('../lib/api', () => ({
    setAuthToken: setAuthTokenMock,
    login: loginMock,
    register: registerMock,
    mergeGuestSession: mergeGuestSessionMock,
    refreshAccessToken: refreshAccessTokenMock,
    exchangeGitHubCode: exchangeGitHubCodeMock,
}));

vi.mock('../lib/guestSession', () => ({
    getGuestSessionId: getGuestSessionIdMock,
    exportGuestDataForMerge: exportGuestDataForMergeMock,
    clearGuestSession: clearGuestSessionMock,
    hasGuestData: hasGuestDataMock,
}));

vi.mock('../lib/guestCredential', () => ({ discardGuestCredential: discardGuestCredentialMock }));
vi.mock('../lib/logger', () => ({ logger: { error: logErrorMock } }));

const authResponse = {
    access_token: 'access-token',
    refresh_token: 'refresh-token',
    token_type: 'bearer',
};
const account = { id: 'user-1', email: 'person@example.com' };
const wrapper = ({ children }: { children: ReactNode }) => <AuthProvider>{children}</AuthProvider>;

function jsonResponse(data: unknown, status = 200): Response {
    return new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } });
}

describe('AuthProvider', () => {
    beforeEach(() => {
        vi.resetAllMocks();
        localStorage.clear();
        getGuestSessionIdMock.mockReturnValue('guest-id');
        hasGuestDataMock.mockReturnValue(false);
        exportGuestDataForMergeMock.mockReturnValue(null);
        loginMock.mockResolvedValue(authResponse);
        registerMock.mockResolvedValue(authResponse);
        mergeGuestSessionMock.mockResolvedValue({ status: 'merged' });
        refreshAccessTokenMock.mockResolvedValue({
            access_token: 'refreshed-access',
            refresh_token: 'refreshed-refresh',
        });
        exchangeGitHubCodeMock.mockResolvedValue(authResponse);
    });

    afterEach(() => {
        vi.unstubAllGlobals();
    });

    it('starts in guest mode without attempting an account lookup', async () => {
        const fetchMock = vi.fn();
        vi.stubGlobal('fetch', fetchMock);
        const { result } = renderHook(() => useAuth(), { wrapper });

        await waitFor(() => expect(result.current.isLoading).toBe(false));
        expect(result.current.isGuest).toBe(true);
        expect(result.current.isAuthenticated).toBe(false);
        expect(result.current.guestSessionId).toBe('guest-id');
        expect(fetchMock).not.toHaveBeenCalled();
    });

    it('logs in, stores both tokens, and loads the account', async () => {
        const fetchMock = vi.fn().mockResolvedValue(jsonResponse(account));
        vi.stubGlobal('fetch', fetchMock);
        const { result } = renderHook(() => useAuth(), { wrapper });

        await act(async () => result.current.login('person@example.com', 'password'));
        await waitFor(() => expect(result.current.user).toEqual(account));

        expect(loginMock).toHaveBeenCalledWith('person@example.com', 'password');
        expect(localStorage.getItem('token')).toBe('access-token');
        expect(localStorage.getItem('refresh_token')).toBe('refresh-token');
        expect(setAuthTokenMock).toHaveBeenCalledWith('access-token');
        expect(discardGuestCredentialMock).toHaveBeenCalledOnce();
        expect(fetchMock).toHaveBeenCalledTimes(1);
        expect(result.current.isAuthenticated).toBe(true);
    });

    it('registers and imports guest data after account creation', async () => {
        const guestData = {
            guest_session_id: 'guest-id',
            messages: [{ role: 'user', content: 'Question', timestamp: 100 }],
        };
        hasGuestDataMock.mockReturnValue(true);
        exportGuestDataForMergeMock.mockReturnValue(guestData);
        const fetchMock = vi.fn().mockResolvedValue(jsonResponse(account));
        vi.stubGlobal('fetch', fetchMock);
        const { result } = renderHook(() => useAuth(), { wrapper });

        await act(async () => result.current.register('person@example.com', 'password'));
        await waitFor(() => expect(result.current.user).toEqual(account));

        expect(registerMock).toHaveBeenCalledWith('person@example.com', 'password');
        expect(fetchMock).toHaveBeenCalledTimes(1);
        expect(mergeGuestSessionMock).toHaveBeenCalledWith(guestData);
        expect(clearGuestSessionMock).toHaveBeenCalledOnce();
    });

    it('does not clear guest data when merging fails', async () => {
        hasGuestDataMock.mockReturnValue(true);
        exportGuestDataForMergeMock.mockReturnValue({ guest_session_id: 'guest-id', messages: [] });
        mergeGuestSessionMock.mockRejectedValue(new Error('merge failed'));
        const fetchMock = vi.fn().mockResolvedValue(jsonResponse(account));
        vi.stubGlobal('fetch', fetchMock);
        const { result } = renderHook(() => useAuth(), { wrapper });

        const merged = await result.current.mergeGuestData();

        expect(merged).toEqual({ merged: false });
        expect(clearGuestSessionMock).not.toHaveBeenCalled();
        expect(logErrorMock).toHaveBeenCalledWith('Failed to merge guest session:', expect.any(Error));
    });

    it('logs out and removes local credentials', async () => {
        localStorage.setItem('token', 'old-access');
        localStorage.setItem('refresh_token', 'old-refresh');
        const fetchMock = vi.fn().mockResolvedValue(jsonResponse(account));
        vi.stubGlobal('fetch', fetchMock);
        const { result } = renderHook(() => useAuth(), { wrapper });
        await waitFor(() => expect(result.current.user).toEqual(account));

        act(() => result.current.logout());

        expect(result.current.user).toBeNull();
        expect(result.current.isGuest).toBe(true);
        expect(localStorage.getItem('token')).toBeNull();
        expect(localStorage.getItem('refresh_token')).toBeNull();
        expect(setAuthTokenMock).toHaveBeenLastCalledWith(null);
    });

    it('refreshes an expired saved token and reloads the account', async () => {
        localStorage.setItem('token', 'expired-access');
        localStorage.setItem('refresh_token', 'saved-refresh');
        const fetchMock = vi.fn()
            .mockResolvedValueOnce(jsonResponse({ detail: 'expired' }, 401))
            .mockResolvedValueOnce(jsonResponse(account));
        vi.stubGlobal('fetch', fetchMock);
        const { result } = renderHook(() => useAuth(), { wrapper });

        await waitFor(() => expect(result.current.user).toEqual(account));

        expect(refreshAccessTokenMock).toHaveBeenCalledWith('saved-refresh');
        expect(localStorage.getItem('token')).toBe('refreshed-access');
        expect(localStorage.getItem('refresh_token')).toBe('refreshed-refresh');
        expect(fetchMock).toHaveBeenCalledTimes(2);
    });

    it('drops an invalid saved token when no refresh token is available', async () => {
        localStorage.setItem('token', 'expired-access');
        vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ detail: 'expired' }, 401)));
        const { result } = renderHook(() => useAuth(), { wrapper });

        await waitFor(() => expect(result.current.isLoading).toBe(false));

        expect(result.current.user).toBeNull();
        expect(localStorage.getItem('token')).toBeNull();
        expect(setAuthTokenMock).toHaveBeenLastCalledWith(null);
    });

    it('exchanges a GitHub login code and stores its tokens', async () => {
        const fetchMock = vi.fn().mockResolvedValue(jsonResponse(account));
        vi.stubGlobal('fetch', fetchMock);
        const { result } = renderHook(() => useAuth(), { wrapper });

        await act(async () => result.current.completeGitHubLogin('one-time-code'));
        await waitFor(() => expect(result.current.user).toEqual(account));

        expect(exchangeGitHubCodeMock).toHaveBeenCalledWith('one-time-code');
        expect(fetchMock).toHaveBeenCalledTimes(1);
        expect(localStorage.getItem('token')).toBe('access-token');
        expect(discardGuestCredentialMock).toHaveBeenCalledOnce();
    });
});
