import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    exclude: ['node_modules/**', 'dist/**', '.idea/**', '.git/**', '.cache/**', 'e2e/**'],
    coverage: {
      include: ['src/**/*.{ts,tsx}'],
      thresholds: {
        'src/lib/api.ts': { statements: 80 },
        'src/lib/errors.ts': { statements: 80 },
        'src/lib/guestCredential.ts': { statements: 80 },
        'src/lib/guestSession.ts': { statements: 80 },
        'src/lib/passwordPolicy.ts': { statements: 80 },
        'src/lib/seededRandom.ts': { statements: 80 },
        'src/lib/welcomeStorage.ts': { statements: 80 },
      },
    },
  },
});
