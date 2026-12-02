import { createContext, useContext, useState, useEffect, useCallback, useRef, type ReactNode } from 'react';
import { setAuthToken, login as apiLogin, register as apiRegister, mergeGuestSession, refreshAccessToken, exchangeGitHubCode } from '../lib/api';
import { getGuestSessionId, exportGuestDataForMerge, clearGuestSession, hasGuestData } from '../lib/guestSession';
import { discardGuestCredential } from '../lib/guestCredential';
import { logger } from '../lib/logger';

const apiOrigin = import.meta.env.VITE_API_URL?.replace(/\/$/, '') || '';
const REFRESH_TOKEN_KEY = 'refresh_token';

export interface User {
    id: string;
    email: string;
}

interface AuthContextType {
    user: User | null;
    token: string | null;
    isAuthenticated: boolean;
    isGuest: boolean;
    guestSessionId: string | null;
    isLoading: boolean;
    login: (email: string, pass: string) => Promise<void>;
    register: (email: string, pass: string) => Promise<void>;
    logout: () => void;
    mergeGuestData: () => Promise<{ merged: boolean; sessionId?: string }>;
    completeGitHubLogin: (code: string) => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
    const [user, setUser] = useState<User | null>(null);
    const [token, setToken] = useState<string | null>(localStorage.getItem('token'));
    const [isLoading, setIsLoading] = useState(true);
    const authInitializationStarted = useRef(false);

    // Guest session ID - always available for guest mode
    const guestSessionId = getGuestSessionId();

    const logout = useCallback(() => {
        localStorage.removeItem('token');
        localStorage.removeItem(REFRESH_TOKEN_KEY);
        setToken(null);
        setUser(null);
        setAuthToken(null);
    }, []);

    const fetchMe = useCallback(async (authToken: string) => {
        try {
            const response = await fetch(`${apiOrigin}/api/v1/auth/me`, {
                headers: { 'Authorization': `Bearer ${authToken}` }
            });
            if (response.ok) {
                const userData = await response.json();
                setUser(userData);
            } else {
                const refreshToken = localStorage.getItem(REFRESH_TOKEN_KEY);
                if (!refreshToken) {
                    logout();
                    return;
                }

                try {
                    const refreshed = await refreshAccessToken(refreshToken);
                    setAuthToken(refreshed.access_token);
                    localStorage.setItem('token', refreshed.access_token);
                    localStorage.setItem(REFRESH_TOKEN_KEY, refreshed.refresh_token);
                    setToken(refreshed.access_token);

                    const refreshedResponse = await fetch(`${apiOrigin}/api/v1/auth/me`, {
                        headers: { 'Authorization': `Bearer ${refreshed.access_token}` }
                    });
                    if (!refreshedResponse.ok) {
                        logout();
                        return;
                    }
                    setUser(await refreshedResponse.json());
                } catch {
                    logout();
                }
            }
        } catch {
            logout();
        } finally {
            setIsLoading(false);
        }
    }, [logout]);

    // Initialize
    useEffect(() => {
        // Session changes are verified by login/register/refresh flows below.
        // This effect only restores an existing session once; otherwise setting
        // a token and explicitly loading the user would issue duplicate /me calls.
        if (authInitializationStarted.current) return;
        authInitializationStarted.current = true;

        if (token) {
            setAuthToken(token);
            fetchMe(token);
        } else {
            setIsLoading(false);
        }
    }, [token, fetchMe]);

    /**
     * Merge guest session data into authenticated user account
     */
    const mergeGuestData = useCallback(async (): Promise<{ merged: boolean; sessionId?: string }> => {
        if (!hasGuestData()) {
            return { merged: false };
        }

        const guestData = exportGuestDataForMerge();
        if (!guestData) {
            return { merged: false };
        }

        try {
            const result = await mergeGuestSession({
                guest_session_id: guestData.guest_session_id,
                messages: guestData.messages,
            });

            // Clear guest session after successful merge
            clearGuestSession();

            return { merged: true, sessionId: result.session_id };
        } catch (error) {
            logger.error('Failed to merge guest session:', error);
            return { merged: false };
        }
    }, []);

    const login = async (email: string, pass: string) => {
        const data = await apiLogin(email, pass);
        discardGuestCredential();

        // CRITICAL: Set token in axios BEFORE calling fetchMe
        setAuthToken(data.access_token);

        // Then persist to localStorage
        localStorage.setItem('token', data.access_token);
        localStorage.setItem(REFRESH_TOKEN_KEY, data.refresh_token);

        // Update state
        setToken(data.access_token);

        // Now fetchMe will have the Authorization header
        await fetchMe(data.access_token);

        // Automatically merge guest data if available
        if (hasGuestData()) {
            await mergeGuestData();
        }
    };

    const register = async (email: string, pass: string) => {
        const data = await apiRegister(email, pass);
        discardGuestCredential();

        // CRITICAL: Set token in axios BEFORE calling fetchMe
        setAuthToken(data.access_token);

        // Then persist
        localStorage.setItem('token', data.access_token);
        localStorage.setItem(REFRESH_TOKEN_KEY, data.refresh_token);
        setToken(data.access_token);

        // Now fetchMe will succeed
        await fetchMe(data.access_token);

        // Automatically merge guest data if available
        if (hasGuestData()) {
            await mergeGuestData();
        }
    };

    const completeGitHubLogin = useCallback(async (code: string) => {
        const data = await exchangeGitHubCode(code);
        discardGuestCredential();
        setAuthToken(data.access_token);
        localStorage.setItem('token', data.access_token);
        localStorage.setItem(REFRESH_TOKEN_KEY, data.refresh_token);
        setToken(data.access_token);
        await fetchMe(data.access_token);
    }, [fetchMe]);

    return (
        <AuthContext.Provider value={{
            user,
            token,
            isAuthenticated: !!user,
            isGuest: !user && !isLoading,
            guestSessionId,
            isLoading,
            login,
            register,
            logout,
            mergeGuestData,
            completeGitHubLogin,
        }}>
            {children}
        </AuthContext.Provider>
    );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth() {
    const context = useContext(AuthContext);
    if (context === undefined) {
        throw new Error('useAuth must be used within an AuthProvider');
    }
    return context;
}
