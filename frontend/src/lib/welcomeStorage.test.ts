import { afterEach, describe, expect, it, vi } from 'vitest';
import { clearWelcomeDismissed, hasWelcomeBeenDismissed, setWelcomeDismissed } from './welcomeStorage';

describe('welcome dismissal storage', () => {
    afterEach(() => {
        vi.restoreAllMocks();
        localStorage.clear();
    });

    it('reads, sets, and clears the dismissal preference', () => {
        expect(hasWelcomeBeenDismissed()).toBe(false);
        setWelcomeDismissed();
        expect(hasWelcomeBeenDismissed()).toBe(true);
        clearWelcomeDismissed();
        expect(hasWelcomeBeenDismissed()).toBe(false);
    });

    it('keeps the welcome flow usable when browser storage throws', () => {
        vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
            throw new Error('storage disabled');
        });
        vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
            throw new Error('storage disabled');
        });
        vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => {
            throw new Error('storage disabled');
        });

        expect(hasWelcomeBeenDismissed()).toBe(false);
        expect(() => setWelcomeDismissed()).not.toThrow();
        expect(() => clearWelcomeDismissed()).not.toThrow();
    });
});
