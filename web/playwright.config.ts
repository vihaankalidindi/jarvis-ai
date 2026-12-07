import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  use: {
    baseURL: "http://127.0.0.1:18765",
    viewport: { width: 1400, height: 880 },
    launchOptions: process.env.JARVIS_CHROMIUM ? { executablePath: process.env.JARVIS_CHROMIUM } : {},
  },
  webServer: [
    {
      command: "node e2e/server.mjs",
      url: "http://127.0.0.1:18765/healthz",
      timeout: 30_000,
    },
    {
      command: "node e2e/server.mjs",
      env: { JARVIS_TEST_PORT: "18766", JARVIS_TEST_PLANNING: "1" },
      url: "http://127.0.0.1:18766/healthz",
      timeout: 30_000,
    },
    ...[18767, 18768].map((port) => ({
      command: "node e2e/server.mjs",
      env: { JARVIS_TEST_PORT: String(port), JARVIS_TEST_DEVELOPMENT: "1" },
      url: `http://127.0.0.1:${port}/healthz`,
      timeout: 30_000,
    })),
    {
      command: "node e2e/server.mjs",
      env: { JARVIS_TEST_PORT: "18769", JARVIS_TEST_MONEY: "1" },
      url: "http://127.0.0.1:18769/healthz",
      timeout: 30_000,
    },
    {
      command: "node e2e/server.mjs",
      env: { JARVIS_TEST_PORT: "18770", JARVIS_TEST_LAB: "1" },
      url: "http://127.0.0.1:18770/healthz",
      timeout: 30_000,
    },
    {
      command: "node e2e/server.mjs",
      env: { JARVIS_TEST_PORT: "18771", JARVIS_TEST_ORGANIZE: "1" },
      url: "http://127.0.0.1:18771/healthz",
      timeout: 30_000,
    },
    {
      command: "node e2e/server.mjs",
      env: { JARVIS_TEST_PORT: "18772", JARVIS_TEST_SETUP: "1" },
      url: "http://127.0.0.1:18772/healthz",
      timeout: 30_000,
    },
    {
      command: "node e2e/server.mjs",
      env: { JARVIS_TEST_PORT: "18773", JARVIS_TEST_CONTROL: "1" },
      url: "http://127.0.0.1:18773/healthz",
      timeout: 30_000,
    },
  ],
});
