import { defineConfig, devices } from '@playwright/test';

/**
 * Playwright configuration for CodeRAG E2E tests.
 * Run with: npx playwright test
 */
export default defineConfig({
    testDir: './e2e/tests',

    // Run tests in parallel
    fullyParallel: true,

    // Fail build on CI if test.only is left in code
    forbidOnly: !!process.env.CI,

    // Do not hide nondeterministic failures behind retries. Keep failure
    // artifacts so the first failing attempt is actionable.
    retries: 0,

    // Limit parallel workers on CI
    ...(process.env.CI ? { workers: 1 } : {}),

    // Reporter config
    reporter: [
        ['html', { open: 'never' }],
        ['list']
    ],

    // Shared settings for all projects
    use: {
        // Base URL for tests
        baseURL: process.env.PLAYWRIGHT_BASE_URL || 'http://localhost:5173',

        // Map an external test hostname to the local Compose proxy when
        // production Host validation is enabled.
        ...(process.env.PLAYWRIGHT_HOST_RESOLVER_RULES
            ? { launchOptions: { args: [`--host-resolver-rules=${process.env.PLAYWRIGHT_HOST_RESOLVER_RULES}`] } }
            : {}),

        // Preserve diagnostics on failure without masking flaky behavior.
        trace: 'retain-on-failure',

        // Screenshot on failure
        screenshot: 'only-on-failure',

        // Video on failure
        video: 'retain-on-failure',
    },

    // Configure projects for major browsers
    projects: [
        {
            name: 'chromium',
            use: { ...devices['Desktop Chrome'] },
        },
        {
            name: 'firefox',
            use: { ...devices['Desktop Firefox'] },
        },
        {
            name: 'webkit',
            use: { ...devices['Desktop Safari'] },
        },
        // Mobile viewports
        {
            name: 'mobile-chrome',
            use: { ...devices['Pixel 5'] },
        },
    ],

    // External Compose/staging environments can be tested without starting
    // a second frontend and API process on the same machine.
    ...(!process.env.E2E_EXTERNAL_SERVERS ? { webServer: [
        {
            command: 'npm run dev',
            cwd: './frontend',
            url: 'http://localhost:5173',
            reuseExistingServer: !process.env.CI,
            timeout: 120000,
        },
        {
            command: 'uvicorn app.api.main:app --host 0.0.0.0 --port 8000',
            url: 'http://localhost:8000/health',
            reuseExistingServer: !process.env.CI,
            timeout: 120000,
        },
    ] } : {}),
});
