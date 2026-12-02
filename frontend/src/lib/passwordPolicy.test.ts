import { describe, expect, it } from 'vitest';
import { validatePassword } from './passwordPolicy';

describe('validatePassword', () => {
    it('enforces the minimum and maximum lengths before character rules', () => {
        expect(validatePassword('Ab1!short')).toBe('Password must be at least 10 characters.');
        expect(validatePassword(`Ab1!${'x'.repeat(97)}`)).toBe('Password must be at most 100 characters.');
    });

    it('requires upper and lower case letters, a number, and a listed special character', () => {
        expect(validatePassword('abcdefgh1!')).toBe('Password must include an uppercase letter.');
        expect(validatePassword('ABCDEFGH1!')).toBe('Password must include a lowercase letter.');
        expect(validatePassword('Abcdefgh!!')).toBe('Password must include a number.');
        expect(validatePassword('Abcdefgh12')).toBe('Password must include a special character.');
        expect(validatePassword('Abcdefgh1!')).toBeNull();
    });
});
