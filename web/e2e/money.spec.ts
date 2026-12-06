import { expect, test } from "@playwright/test";
import { authenticatorCode } from "./auth";

test("Money shows brokered totals and saves reviewed imports, goals, and private reminders", async ({ page }, testInfo) => {
  await page.goto("http://127.0.0.1:18769/");
  await page.getByLabel("Authenticator code").fill(authenticatorCode());
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByRole("navigation", { name: "Workspace", exact: true }).getByRole("button", { name: "Money", exact: true }).click();
  const tabs = page.getByRole("navigation", { name: "Money tools" });
  await expect(page.getByText("$3,075.00", { exact: true })).toBeVisible();
  await expect(page.getByText("$995.50", { exact: true })).toBeVisible();
  const subscriptions = page.getByRole("region", { name: "Subscription review" });
  await expect(subscriptions).toContainText("Sample Music");
  await expect(subscriptions).toContainText("Monthly pattern");
  await expect(page.getByRole("region", { name: "Account balances" })).toContainText("muse-money-browser");
  await page.screenshot({ path: testInfo.outputPath("money-desktop.png") });

  await tabs.getByRole("button", { name: "Investments", exact: true }).click();
  await expect(page.getByRole("region", { name: "Holdings", exact: true })).toContainText("$920.00");
  await expect(page.getByRole("region", { name: "Holdings", exact: true })).toContainText("1 holding needs a valuation");
  const projections = page.getByRole("region", { name: "Projection illustrations" });
  await projections.getByLabel("Starting value").fill("1000");
  await projections.getByLabel("Monthly contribution").fill("100");
  await projections.getByLabel("Years", { exact: true }).fill("1");
  await projections.getByRole("button", { name: "Compare projections" }).click();
  await expect(projections.getByText(/\$2,200.00 contributed/)).toBeVisible();
  await projections.getByRole("slider", { name: "Projection year" }).fill("0");
  await expect(projections.getByText(/\$1,000.00 contributed/)).toBeVisible();

  await page.setViewportSize({ width: 390, height: 844 });
  await tabs.getByRole("button", { name: "Goals & reminders", exact: true }).click();
  const goals = page.getByRole("region", { name: "Savings goals" });
  await goals.getByLabel("Goal name").fill("Sample emergency reserve");
  await goals.getByLabel("Target amount").fill("2000");
  await goals.getByRole("combobox", { name: "Track progress" }).selectOption("account");
  await goals.getByRole("combobox", { name: "Savings account" }).selectOption("Emergency savings");
  await goals.getByRole("button", { name: "Add savings goal" }).click();
  await expect(goals).toContainText("$850.00 / $2,000.00");
  const reminders = page.getByRole("region", { name: "Private money reminders" });
  const future = new Date(Date.now() + 86_400_000);
  const local = new Date(future.getTime() - future.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
  await reminders.getByLabel("Reminder name").fill("Review sample statement");
  await reminders.getByLabel("First alert").fill(local);
  await reminders.getByRole("combobox", { name: "Repeat", exact: true }).selectOption("monthly");
  await reminders.getByLabel("Occurrences", { exact: true }).fill("3");
  await reminders.getByRole("button", { name: "Schedule private reminder" }).click();
  await expect(reminders.getByText("Review sample statement", { exact: true })).toBeVisible();
  await reminders.getByRole("button", { name: "Cancel future alerts", exact: true }).click();
  await reminders.getByRole("button", { name: "Confirm cancellation", exact: true }).click();
  await expect(reminders.getByText("Cancelled", { exact: true })).toBeVisible();

  await tabs.getByRole("button", { name: "Import", exact: true }).click();
  await page.getByLabel("Statement file").setInputFiles({
    name: "sample.csv", mimeType: "text/csv", buffer: Buffer.from(
      "Date,Description,Amount,Category\n" + new Date().toISOString().slice(0, 10) + ",Sample notebook,-5.25,School\n",
    ),
  });
  await page.getByLabel("Account nickname").fill("Everyday checking");
  await page.getByRole("button", { name: "Preview statement" }).click();
  await expect(page.getByRole("region", { name: "Review statement" })).toContainText("Sample notebook");
  await page.getByRole("button", { name: "Import reviewed statement" }).click();
  await expect(page.getByText(/Imported 1/)).toBeVisible();
  await tabs.getByRole("button", { name: "Overview", exact: true }).click();
  await expect(page.getByText("$990.25", { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: testInfo.outputPath("money-phone.png") });
  await page.setViewportSize({ width: 320, height: 700 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});
