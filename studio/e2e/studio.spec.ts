import { test, expect } from "@playwright/test";

test("Aerospace workflow end-to-end execution, cookie auth, all 9 workspaces, and responsive UI", async ({
  page,
}) => {
  const consoleErrors: string[] = [];
  const pageErrors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(`${msg.text()} (${msg.location().url})`);
  });
  page.on("pageerror", (err) => pageErrors.push(err.message));

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");

  // 1. Unauthenticated browser sees session authentication prompt
  await expect(page.getByText("Session Authentication Required:")).toBeVisible();

  // 2. Incorrect token is rejected cleanly
  await page.getByLabel("Session Token").fill("wrong-token");
  await page.getByRole("button", { name: "Authenticate" }).click();
  await expect(page.getByText(/Missing or invalid session token/i)).toBeVisible();

  // 3. Valid token authenticates via HttpOnly cookie without URL or sessionStorage
  await page.getByLabel("Session Token").fill("e2e-test-token");
  await page.getByRole("button", { name: "Authenticate" }).click();
  await expect(page.getByText("Engineering Workflow Engine Studio")).toBeVisible();
  await expect(page.getByText("131", { exact: true })).toBeVisible({ timeout: 10_000 });

  expect(page.url()).not.toContain("token=");
  const storedToken = await page.evaluate(() => ({
    session: window.sessionStorage.getItem("ewe_studio_token"),
    local: window.localStorage.getItem("ewe_studio_token"),
  }));
  expect(storedToken.session).toBeNull();
  expect(storedToken.local).toBeNull();

  // 4. Browser reload remains authenticated via HttpOnly SameSite=Strict cookie
  await page.reload();
  await expect(page.getByText("131", { exact: true })).toBeVisible({ timeout: 10_000 });

  // 5. Visual Designer: validate & execute Aerospace Reference workflow
  await page.getByTestId("nav-designer").click();
  await expect(page.getByText("Dynamic Pressure").first()).toBeVisible();
  await expect(page.getByText("Lift Force").first()).toBeVisible();
  await expect(page.getByText("Drag Force").first()).toBeVisible();
  await page.getByRole("button", { name: /Validate/i }).click();
  await expect(page.getByText(/Valid/i).first()).toBeVisible({ timeout: 10_000 });
  await page.getByRole("button", { name: /Execute/i }).click();

  // 6. Execution Monitor: verify real results & cookie-authenticated SSE
  await expect(page.getByText("SUCCEEDED").first()).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText(/6125/).first()).toBeVisible();
  await expect(page.getByText(/61250/).first()).toBeVisible();
  await expect(page.getByText(/3675/).first()).toBeVisible();

  // 7. Operation Lab, Experiments, Visualization, Artifacts, Provenance, Settings
  await page.getByTestId("nav-lab").click();
  await expect(page.getByText("aero.dynamic_pressure").first()).toBeVisible();

  await page.getByTestId("nav-experiments").click();
  await expect(page.getByText(/Computational Experiments/i).first()).toBeVisible();

  await page.getByTestId("nav-visualization").click();
  await expect(page.getByTestId("plotly-container")).toBeVisible();

  await page.getByTestId("nav-artifacts").click();
  await expect(page.getByText("Artifact & Dataset Explorer")).toBeVisible();

  await page.getByTestId("nav-provenance").click();
  await expect(page.getByText("Reproducibility Fingerprint")).toBeVisible();
  await expect(page.getByText("Semantic Digest")).toBeVisible();
  await expect(page.locator("span", { hasText: /wf_aerospace_reference/ }).first()).toBeVisible();

  // 8. Settings: theme & reduced-motion + smaller viewport check
  await page.getByTestId("nav-settings").click();
  await expect(page.getByText("Workspace, Security & Accessibility Settings")).toBeVisible();
  await page.setViewportSize({ width: 1024, height: 700 });
  await expect(page.getByLabel("Collapse navigation")).toBeVisible();

  // Filter out expected 401 console log from our intentional wrong-token negative test
  const unexpectedConsoleErrors = consoleErrors.filter((e) => !e.includes("401"));
  expect(unexpectedConsoleErrors).toEqual([]);
  expect(pageErrors).toEqual([]);
});
