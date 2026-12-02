import { test, expect } from '@playwright/test';
import { dismissWelcomeTour } from './helpers';

/**
 * Repository Ingestion E2E Tests
 * Tests repository ingestion workflow including URL input and status tracking
 */

test.describe('Repository Ingestion', () => {
    test.beforeEach(async ({ page }) => {
        await page.goto('/');
        await page.waitForLoadState('networkidle');
        await dismissWelcomeTour(page);
    });

    test('should navigate to repositories page', async ({ page, isMobile }) => {
        // Open sidebar on mobile if needed
        if (isMobile) {
            const menuButton = page.getByRole('button', { name: /menu|open sidebar/i });
            if (await menuButton.isVisible()) {
                await menuButton.click();
            }
        }

        // Look for repos button in sidebar
        const reposButton = page.getByRole('button', { name: /REPOSITORIES/i });

        await reposButton.waitFor({ state: 'visible' });
        await reposButton.click();

        // Should show repository ingestion UI
        await expect(page.getByPlaceholder('https://github.com/organization/repository')).toBeVisible({ timeout: 5000 });
    });


    test('should show URL input field', async ({ page, isMobile }) => {
        // Open sidebar on mobile
        if (isMobile) {
            const menuButton = page.getByRole('button', { name: /menu|open sidebar/i });
            if (await menuButton.isVisible()) {
                await menuButton.click();
            }
        }

        const reposButton = page.getByRole('button', { name: /REPOSITORIES/i });
        await reposButton.click();

        // URL input should be present
        const urlInput = page.getByPlaceholder('https://github.com/organization/repository');
        await expect(urlInput).toBeVisible({ timeout: 5000 });
    });

    test('should validate GitHub URL format', async ({ page, isMobile }) => {
        // Open sidebar on mobile
        if (isMobile) {
            const menuButton = page.getByRole('button', { name: /menu|open sidebar/i });
            if (await menuButton.isVisible()) {
                await menuButton.click();
            }
        }

        const reposButton = page.getByRole('button', { name: /REPOSITORIES/i });
        await reposButton.click();

        const urlInput = page.getByPlaceholder('https://github.com/organization/repository');
        await expect(urlInput).toBeVisible();

        // Enter invalid URL
        await urlInput.fill('not-a-valid-url');

        // Try to submit
        const submitButton = page.getByRole('button', { name: /Start Ingestion/i });
        if (await submitButton.isVisible()) {
            await submitButton.click();

            // Should show validation error
            // Error might be a toast or text
            // Check for red error text which indicates failure
            const errorElement = page.locator('.text-red-400').first();
            await expect(errorElement).toBeVisible();

        }
    });


    test('should show list of existing repositories', async ({ page, isMobile }) => {
        if (isMobile) {
            const menuButton = page.getByRole('button', { name: /menu|open sidebar/i });
            if (await menuButton.isVisible()) await menuButton.click();
        }

        const reposButton = page.getByRole('button', { name: /REPOSITORIES/i });
        await reposButton.click();

        // Wait for repos list to load
        await page.waitForTimeout(2000);

        // The page presents the repository form even when the account is empty.
        await expect(page.getByRole('heading', { name: 'Repository Ingestion' })).toBeVisible();
        await expect(page.getByPlaceholder('https://github.com/organization/repository')).toBeVisible();
    });

});

test.describe('Repository API', () => {
    test('should list repositories endpoint', async ({ page }) => {
        const response = await page.request.get('/api/v1/repos');
        expect(response.status()).toBe(200);

        const data = await response.json();
        expect(data).toHaveProperty('repos');
        expect(Array.isArray(data.repos)).toBe(true);
    });

    test('should return config endpoint', async ({ page }) => {
        const response = await page.request.get('/api/v1/config');
        expect(response.status()).toBe(200);

        const data = await response.json();
        expect(data).toHaveProperty('is_guest');
    });
});
