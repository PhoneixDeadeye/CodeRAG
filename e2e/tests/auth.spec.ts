import { test, expect } from '@playwright/test';
import { dismissWelcomeTour } from './helpers';

async function openGuestAuthModal(page: import('@playwright/test').Page, isMobile: boolean): Promise<void> {
    if (isMobile) {
        await page.getByRole('button', { name: /open navigation menu/i }).click();
    }
    await page.getByRole('button').filter({ hasText: 'GUEST_USER' }).click();
    await expect(page.getByRole('dialog')).toBeVisible();
}

/**
 * Authentication E2E Tests
 * Tests login, registration, and logout flows
 */

test.describe('Authentication', () => {
    test.beforeEach(async ({ page }) => {
        await page.goto('/');
        await page.waitForLoadState('networkidle');
        await dismissWelcomeTour(page);
    });

    test('should display login modal when clicking sign in', async ({ page, isMobile }) => {
        await openGuestAuthModal(page, isMobile);
        await expect(page.getByLabel(/email/i)).toBeVisible();
        await expect(page.getByLabel(/password/i)).toBeVisible();
    });

    test('should show error for invalid credentials', async ({ page, isMobile }) => {
        test.slow();
        await openGuestAuthModal(page, isMobile);

        // Fill invalid credentials
        await page.getByLabel(/email/i).fill('invalid@example.com');
        await page.getByLabel(/password/i).fill('wrongpassword');

        // Submit - look for the submit button inside the modal
        const submitButton = page.getByRole('dialog').locator('button[type="submit"]');
        await expect(submitButton).toBeVisible();
        await submitButton.click();

        // Should show error
        await expect(page.getByText(/invalid|incorrect|error|failed|validate|credentials/i)).toBeVisible({ timeout: 5000 });
    });

    test('should register an account and log out', async ({ page, isMobile }) => {
        await openGuestAuthModal(page, isMobile);
        await page.getByRole('dialog').getByRole('button', { name: 'Create Account', exact: true }).first().click();
        await page.getByLabel(/email/i).fill(`e2e-${Date.now()}@example.com`);
        await page.getByLabel('Password', { exact: true }).fill('E2eTestPass!234');
        await page.getByLabel(/confirm password/i).fill('E2eTestPass!234');
        await page.getByRole('dialog').getByRole('button', { name: 'Create Account', exact: true }).last().click();

        await expect(page.getByText('ACCESS_GRANTED')).toBeVisible({ timeout: 10_000 });
        if (isMobile) {
            await page.getByRole('button', { name: /open navigation menu/i }).click();
        }
        await page.getByRole('alert').waitFor({ state: 'hidden', timeout: 6_000 }).catch(() => undefined);
        await page.getByTitle('LOGOUT').click();
        await expect(page.getByText('GUEST_USER')).toBeVisible();
    });


    test('should allow guest access without login', async ({ page }) => {
        // App should load and allow interaction as guest
        await expect(page.locator('body')).toBeVisible();

        // Chat interface should be accessible
        const chatInput = page.getByPlaceholder('ENTER_COMMAND_OR_QUERY...');
        await expect(chatInput).toBeVisible({ timeout: 10000 });
    });
});

test.describe('Registration', () => {
    test('should show registration form', async ({ page, isMobile }) => {
        await page.goto('/');
        await page.waitForLoadState('networkidle');
        await dismissWelcomeTour(page);
        await openGuestAuthModal(page, isMobile);
        await page.getByRole('dialog').getByRole('button', { name: 'Create Account', exact: true }).first().click();
        await expect(page.getByLabel(/email/i)).toBeVisible();
        await expect(page.getByLabel('Password', { exact: true })).toBeVisible();
        await expect(page.getByLabel(/confirm password/i)).toBeVisible();
    });
});
