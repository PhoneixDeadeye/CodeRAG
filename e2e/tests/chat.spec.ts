import { test, expect } from '@playwright/test';
import { dismissWelcomeTour } from './helpers';

/**
 * Chat E2E Tests
 * Tests chat functionality including sending messages and receiving responses
 */

test.beforeEach(async ({ page }) => {
    await page.goto('/');
    // Wait for app to load
    await page.waitForLoadState('networkidle');
    await dismissWelcomeTour(page);
});

test.describe('Chat Interface', () => {

    test('should display chat interface', async ({ page }) => {
        // Chat input should be visible
        const chatInput = page.getByPlaceholder('ENTER_COMMAND_OR_QUERY...');
        await expect(chatInput).toBeVisible({ timeout: 10000 });
    });

    test('should have send button', async ({ page }) => {
        // Send button should be present
        const sendButton = page.getByTitle('EXECUTE (ENTER)');
        await expect(sendButton).toBeVisible({ timeout: 10000 });
    });

    test('should show placeholder when no messages', async ({ page }) => {
        // Look for empty state or placeholder
        const placeholder = page.getByRole('heading', { name: 'Ready to analyze your code?' });
        await expect(placeholder).toBeVisible({ timeout: 10000 });
    });

    test('should allow typing in chat input', async ({ page }) => {
        const chatInput = page.getByPlaceholder('ENTER_COMMAND_OR_QUERY...');

        await chatInput.fill('Hello, how does authentication work?');
        await expect(chatInput).toHaveValue('Hello, how does authentication work?');
    });

    test('should not send empty message', async ({ page }) => {
        const chatInput = page.getByPlaceholder('ENTER_COMMAND_OR_QUERY...');
        const sendButton = page.getByTitle('EXECUTE (ENTER)');

        await chatInput.fill('');
        await expect(sendButton).toBeDisabled();
    });

    test('keyboard shortcut help opens and closes from the keyboard', async ({ page }) => {
        await page.keyboard.press('?');
        const shortcutsHeading = page.getByRole('heading', { name: 'SHORTCUT_COMMANDS' });
        await expect(shortcutsHeading).toBeVisible();

        await page.keyboard.press('Escape');
        await expect(shortcutsHeading).toBeHidden();
    });

    test('question mark does not open shortcuts while typing', async ({ page }) => {
        const chatInput = page.getByPlaceholder('ENTER_COMMAND_OR_QUERY...');
        await chatInput.focus();
        await page.keyboard.press('?');

        await expect(chatInput).toHaveValue('?');
        await expect(page.getByRole('heading', { name: 'SHORTCUT_COMMANDS' })).toBeHidden();
    });
});

test.describe('Chat with Repository', () => {
    test('shows an actionable error when no repository is available', async ({ page }) => {
        const chatInput = page.getByPlaceholder('ENTER_COMMAND_OR_QUERY...');
        await chatInput.fill('What is this codebase about?');
        const sendButton = page.getByTitle('EXECUTE (ENTER)');
        await expect(sendButton).toBeEnabled();
        await sendButton.click();

        await expect(page.getByText(/no repository available|ingest a repository/i)).toBeVisible({
            timeout: 10_000,
        });
    });
});

test.describe('Chat Streaming', () => {
    test('should support streaming responses', async ({ page }) => {
        // This test verifies the streaming endpoint exists and accepts requests
        // Endpoint requires POST and a body with query

        const response = await page.request.post('/api/v1/chat/stream', {
            data: {
                query: "Hello",
                repo_id: "test-repo-id" // Mock ID, might return error but not 405/404
            },
            failOnStatusCode: false
        });

        // The route may reject this unauthenticated request, but server errors
        // are not treated as successful endpoint behavior.
        expect([200, 400, 401]).toContain(response.status());

        // If successful, content type should be event-stream
        if (response.status() === 200) {
            expect(response.headers()['content-type']).toContain('text/event-stream');
        }
    });
});
