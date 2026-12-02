import { describe, expect, it } from 'vitest';
import { getApiErrorMessage } from './errors';

describe('getApiErrorMessage', () => {
    it('uses a string detail from an Axios response', () => {
        const error = Object.assign(new Error('request failed'), {
            isAxiosError: true,
            response: { data: { detail: 'Daily budget exhausted' } },
        });

        expect(getApiErrorMessage(error, 'fallback')).toBe('Daily budget exhausted');
    });

    it('falls back to the Error message when the response detail is not text', () => {
        const error = Object.assign(new Error('request failed'), {
            isAxiosError: true,
            response: { data: { detail: { reason: 'unavailable' } } },
        });

        expect(getApiErrorMessage(error, 'fallback')).toBe('request failed');
    });

    it('uses the fallback for unknown values without a message', () => {
        expect(getApiErrorMessage({ detail: 'not an Axios error' }, 'fallback')).toBe('fallback');
    });
});
