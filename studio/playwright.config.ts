import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  reporter: "list",
  timeout: 45_000,
  retries: 0,
  use: {
    baseURL: "http://127.0.0.1:8429",
    headless: true,
  },
  webServer: {
    command:
      ".venv\\Scripts\\python.exe -m ewe.cli.main studio --host 127.0.0.1 --port 8429 --no-browser",
    cwd: "..",
    url: "http://127.0.0.1:8429/api/health",
    reuseExistingServer: false,
    timeout: 30_000,
    env: {
      EWE_STUDIO_TOKEN: "e2e-test-token",
    },
  },
});
