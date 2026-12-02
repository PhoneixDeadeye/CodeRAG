import { expect, type Page } from '@playwright/test';

/** Dismiss the first-run product tour so each journey can reach the app. */
export async function dismissWelcomeTour(page: Page): Promise<void> {
    const closeButton = page.getByRole('button', { name: 'Close welcome guide', exact: true });
    await closeButton.waitFor({ state: 'visible', timeout: 1_000 }).catch(() => undefined);
    if (await closeButton.isVisible().catch(() => false)) {
        await closeButton.click();
        await expect(closeButton).toBeHidden();
    }
}
