import { test, expect } from '@playwright/test';

test.describe('Diff Analysis API', () => {
    test('requires a verified guest or account identity before diff analysis', async ({ request }) => {
        const response = await request.post('/api/v1/diff/analyze', {
            data: {
                file_path: 'test.py',
                old_content: 'def hello():\n    print("Hello")',
                new_content: 'def hello():\n    print("Hello World")',
                skip_ai_explanation: true,
            },
            failOnStatusCode: false,
        });

        expect(response.status()).toBe(401);
        const data = await response.json();
        expect(data.detail).toMatch(/guest session or sign in/i);
    });
});
