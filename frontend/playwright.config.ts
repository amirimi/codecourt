import {existsSync} from 'node:fs'
import {defineConfig, devices} from '@playwright/test'

const systemChrome = '/usr/bin/google-chrome'
const executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
  ?? (existsSync(systemChrome) ? systemChrome : undefined)

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  retries: 0,
  reporter: 'line',
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL ?? 'http://127.0.0.1:8000',
    ...devices['Desktop Chrome'],
    launchOptions: executablePath ? {executablePath} : {},
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
  projects: [
    {name: 'light', use: {colorScheme: 'light'}},
    {name: 'dark', use: {colorScheme: 'dark'}, testMatch: /(layout|home|tracks|onboarding)\.spec\.ts$/},
  ],
})
