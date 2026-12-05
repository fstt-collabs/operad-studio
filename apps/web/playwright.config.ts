import { defineConfig, devices } from '@playwright/test'

const port = process.env.OPERAD_BROWSER_TEST_PORT ?? '4178'
const baseURL = `http://127.0.0.1:${port}`

export default defineConfig({
  testDir: './tests/browser',
  timeout: 210_000,
  expect: { timeout: 10_000 },
  workers: 1,
  use: { baseURL, trace: 'retain-on-failure', actionTimeout: 10_000 },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } } },
  ],
  webServer: {
    command: 'npm run build && uv run --locked --project ../api python tests/browser/serve.py',
    env: { OPERAD_BROWSER_TEST_PORT: port },
    url: `${baseURL}/api/health`,
    timeout: 120_000,
    reuseExistingServer: false,
    stderr: 'pipe',
  },
})
