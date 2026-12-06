import { expect, test } from "@playwright/test";
import { authenticatorCode } from "./auth";

test.use({
  baseURL: "http://127.0.0.1:18766",
  permissions: ["microphone"],
  launchOptions: {
    executablePath: process.env.JARVIS_CHROMIUM || undefined,
    args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
  },
});

test("briefing, microphone capture, goals, reviews and email work in the signed-in dashboard", async ({ page }, testInfo) => {
  await page.goto("/");
  await page.getByLabel("Authenticator code").fill(authenticatorCode());
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  const menu = page.getByRole("navigation", { name: "Workspace" });
  await menu.getByRole("button", { name: "Today", exact: true }).click();
  await expect(page.getByRole("region", { name: "Top 3" }).getByRole("listitem")).toHaveCount(3);
  await expect(page.getByRole("region", { name: "Calendar" })).toContainText("Workshop planning call");
  await expect(page.getByRole("region", { name: "Deadlines" })).toContainText("Submit the risk worksheet");
  await expect(page.getByRole("region", { name: "News digest" })).toContainText("Mock Muse");
  await expect(page.getByRole("link", { name: "Source" }).first()).toHaveAttribute("rel", "noopener noreferrer");
  await page.screenshot({ path: testInfo.outputPath("briefing-desktop.png") });

  await page.setViewportSize({ width: 390, height: 844 });
  await menu.getByRole("button", { name: "Capture", exact: true }).click();
  await page.getByRole("button", { name: "Record note" }).click();
  const stop = page.getByRole("button", { name: "Stop recording" });
  await expect(stop).toBeVisible();
  await page.waitForTimeout(650);
  await stop.click();
  await expect(page.getByRole("textbox", { name: "Capture a note" })).toHaveValue("Task: Check the workshop agenda.");
  await page.getByRole("button", { name: "Save note" }).click();
  const inbox = page.getByRole("region", { name: "Capture inbox" });
  const spoken = inbox.locator("details").filter({ hasText: "Check the workshop agenda." });
  await expect(spoken).toContainText("Suggested task");
  await spoken.locator("summary").click();
  await spoken.getByLabel("Learning task").check();
  await spoken.getByRole("button", { name: "File as task" }).click();
  await expect(inbox.getByText("Item filed.", { exact: true })).toBeVisible();
  await expect(spoken).toHaveCount(0);

  await menu.getByRole("button", { name: "Goals", exact: true }).click();
  const goal = page.getByRole("region", { name: "New objective" });
  await goal.getByLabel("Objective name").fill("Practice access reviews");
  await goal.getByRole("combobox", { name: "Horizon", exact: true }).selectOption("quarter");
  await goal.getByLabel("Key result to measure").fill("Reviews completed");
  await goal.getByLabel("Target value").fill("4");
  await goal.getByRole("button", { name: "Add objective" }).click();
  const saved = page.getByRole("region", { name: "Objectives" }).getByRole("listitem").filter({ hasText: "Practice access reviews" });
  await saved.getByText("Update progress").click();
  await saved.getByLabel("Current value").fill("1");
  await saved.getByRole("button", { name: "Save progress" }).click();
  await expect(saved).toContainText("1 / 4");

  const tabs = page.getByRole("navigation", { name: "Goals and reviews" });
  await tabs.getByRole("button", { name: "reviews" }).click();
  await page.getByRole("combobox", { name: "Review period" }).selectOption("quarter");
  const review = page.getByRole("region", { name: "Quarterly review" });
  await expect(review).toContainText("0 → 1");
  await page.getByLabel("Plan for the next period").fill("Practice one review per week.");
  await page.getByRole("button", { name: "Save review" }).click();
  await expect(page.getByRole("region", { name: "Review notes" }).getByRole("status")).toContainText("Saved");
  await tabs.getByRole("button", { name: "decisions" }).click();
  const newDecision = page.getByRole("region", { name: "New decision" });
  await newDecision.getByLabel("Decision", { exact: true }).fill("Hold a short workshop");
  await newDecision.getByLabel("Reasoning").fill("Keep room for discussion.");
  await newDecision.getByLabel("Expected outcome").fill("One finished example.");
  await newDecision.getByLabel("Revisit date").fill(new Date().toISOString().slice(0, 10));
  await newDecision.getByRole("button", { name: "Log decision" }).click();
  await expect(page.getByRole("region", { name: "Decision journal" })).toContainText("Hold a short workshop");

  await menu.getByRole("button", { name: "Today", exact: true }).click();
  await expect(page.getByRole("region", { name: "Learning task" })).toContainText("Check the workshop agenda.");
  await expect(page.getByRole("region", { name: "Decisions to revisit" })).toContainText("Hold a short workshop");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: testInfo.outputPath("briefing-phone.png"), fullPage: true });
  await page.setViewportSize({ width: 320, height: 700 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);

  await menu.getByRole("button", { name: "Capture", exact: true }).click();
  const captureTabs = page.getByRole("navigation", { name: "Capture workspace" });
  await captureTabs.getByRole("button", { name: "search", exact: true }).click();
  await page.getByLabel("Search words").fill("risk register");
  await page.getByRole("combobox", { name: "Record type" }).selectOption("document");
  await page.getByRole("button", { name: "Search workspace", exact: true }).click();
  await expect(page.getByText("Workshop handbook", { exact: true })).toBeVisible();
  await captureTabs.getByRole("button", { name: "email", exact: true }).click();
  await page.getByText("Workshop kit confirmation", { exact: true }).click();
  await page.getByLabel("Points to include").fill("Confirm I can bring a worksheet.");
  await page.getByRole("button", { name: "Draft reply", exact: true }).click();
  await expect(page.getByLabel("Reply draft")).toHaveValue("I can bring a printed worksheet.");
  await page.getByLabel("Reply draft").fill("I will bring the printed worksheet on Tuesday.");
  await page.getByRole("button", { name: "Save reviewed draft" }).click();
  await expect(page.getByRole("region", { name: "Email summaries" }).getByRole("status")).toContainText("Saved");
});
