import { afterEach, describe, expect, it, vi } from 'vitest';
import {
    addGuestMessage,
    clearGuestSession,
    exportGuestDataForMerge,
    getGuestMessages,
    getGuestRepoId,
    getGuestSession,
    getGuestSessionAge,
    getGuestSessionId,
    hasGuestData,
    initGuestSession,
    setGuestRepoId,
} from './guestSession';

afterEach(() => {
    localStorage.clear();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    vi.useRealTimers();
});

describe('guestSession local persistence', () => {
    it('creates and reuses a stable guest identity', () => {
        const randomUUID = vi.fn().mockReturnValue('guest-id-1');
        vi.stubGlobal('crypto', { randomUUID });

        expect(getGuestSessionId()).toBe('guest-id-1');
        expect(getGuestSessionId()).toBe('guest-id-1');
        expect(randomUUID).toHaveBeenCalledTimes(1);
    });

    it('initializes a session and refreshes last-active time', () => {
        vi.stubGlobal('crypto', { randomUUID: vi.fn().mockReturnValue('guest-id-2') });
        vi.spyOn(Date, 'now').mockReturnValueOnce(100).mockReturnValueOnce(200).mockReturnValue(300);

        const created = initGuestSession();
        expect(created).toMatchObject({ id: 'guest-id-2', createdAt: 100, lastActive: 200, messages: [] });
        expect(initGuestSession()).toMatchObject({ id: 'guest-id-2', createdAt: 100, lastActive: 300 });
        expect(getGuestSession()).toEqual(initGuestSession());
    });

    it('replaces corrupted session data with a clean session', () => {
        vi.stubGlobal('crypto', { randomUUID: vi.fn().mockReturnValue('guest-id-recovered') });
        localStorage.setItem('coderag_guest_session', '{bad json');
        vi.spyOn(Date, 'now').mockReturnValue(500);

        const recovered = initGuestSession();
        expect(recovered).toEqual({
            id: 'guest-id-recovered', createdAt: 500, lastActive: 500, messages: [],
        });
        expect(getGuestSession()).toEqual(recovered);
    });

    it('returns null for absent or corrupted stored session data', () => {
        expect(getGuestSession()).toBeNull();
        localStorage.setItem('coderag_guest_session', '{');
        expect(getGuestSession()).toBeNull();
    });

    it('stores messages, repo selection, and age for later account import', () => {
        let id = 0;
        vi.stubGlobal('crypto', { randomUUID: () => `guest-id-${++id}` });
        vi.spyOn(Date, 'now').mockReturnValueOnce(1_000).mockReturnValue(5_000);

        const message = addGuestMessage({ role: 'user', content: 'Explain auth' });
        setGuestRepoId('repo-version-1');

        expect(message).toMatchObject({ role: 'user', content: 'Explain auth', timestamp: 5_000 });
        expect(message.id).toBe('guest-id-2');
        expect(getGuestMessages()).toEqual([message]);
        expect(getGuestRepoId()).toBe('repo-version-1');
        expect(hasGuestData()).toBe(true);
        expect(getGuestSessionAge()).toBe(4_000);
        expect(exportGuestDataForMerge()).toEqual({
            guest_session_id: 'guest-id-1',
            messages: [{ role: 'user', content: 'Explain auth', timestamp: 5_000 }],
            repo_id: 'repo-version-1',
        });
    });

    it('does not export an empty guest session and clears identity and messages', () => {
        vi.stubGlobal('crypto', { randomUUID: vi.fn().mockReturnValue('guest-id-empty') });
        initGuestSession();

        expect(hasGuestData()).toBe(false);
        expect(exportGuestDataForMerge()).toBeNull();
        expect(getGuestSessionAge()).toBeGreaterThanOrEqual(0);

        clearGuestSession();
        expect(getGuestSession()).toBeNull();
        expect(getGuestSessionId()).toBe('guest-id-empty');
    });
});
