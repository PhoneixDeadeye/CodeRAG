import { describe, expect, it } from 'vitest';
import { seededRandom } from './seededRandom';

describe('seededRandom', () => {
    it('returns the same value for a seed and keeps it in the unit interval', () => {
        for (const seed of [-100, -1, 0, 1, 42, 2 ** 31 - 1]) {
            const value = seededRandom(seed);
            expect(seededRandom(seed)).toBe(value);
            expect(value).toBeGreaterThanOrEqual(0);
            expect(value).toBeLessThan(1);
        }
    });

    it('produces different stable values for adjacent seeds', () => {
        expect(seededRandom(41)).not.toBe(seededRandom(42));
    });
});
