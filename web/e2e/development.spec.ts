import { expect, test, type Page } from "@playwright/test";
import { authenticatorCode } from "./auth";

test.use({
  permissions: ["microphone"],
  launchOptions: {
    executablePath: process.env.JARVIS_CHROMIUM || undefined,
    args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
  },
});

async function openCareer(page: Page, port: number) {
  await page.goto(`http://127.0.0.1:${port}/`);
  await page.getByLabel("Authenticator code").fill(authenticatorCode());
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByRole("navigation", { name: "Workspace", exact: true }).getByRole("button", { name: "Career" }).click();
}

function tomorrow() {
  const due = new Date(Date.now() + 86_400_000);
  return new Date(due.getTime() - due.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

test("career workflow tracks a Muse role, versions a draft, and interviews with the microphone", async ({ page }, testInfo) => {
  await openCareer(page, 18767);
  const career = page.getByRole("navigation", { name: "Career tools" });
  const posting = page.getByRole("region", { name: "Imported postings" });
  await expect(posting).toContainText("muse-development-browser");
  await posting.getByRole("button", { name: "Track role" }).click();
  const role = page.getByRole("region", { name: "Security Risk Intern", exact: true });
  await expect(role.getByLabel("Role title")).toHaveValue("Security Risk Intern");
  const updates = page.getByRole("region", { name: "Application updates" });
  await updates.getByRole("button", { name: "Set stage to Applied" }).click();
  await expect(role.getByRole("combobox", { name: "Application stage" })).toHaveValue("applied");
  await updates.getByRole("button", { name: "Use email stage · Interviewing" }).click();
  await expect(role.getByRole("combobox", { name: "Application stage" })).toHaveValue("interviewing");
  const reminder = page.getByRole("region", { name: "Follow-up reminder" });
  await reminder.getByLabel("Remind me at").fill(tomorrow());
  await reminder.getByRole("button", { name: "Set private reminder" }).click();
  await expect(reminder.getByText(/^Scheduled/)).toBeVisible();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: testInfo.outputPath("career-desktop.png") });

  await career.getByRole("button", { name: "materials", exact: true }).click();
  await page.getByLabel("Your experience").fill("I documented a sample risk register.");
  await page.getByRole("button", { name: "Generate local draft" }).click();
  await expect(page.getByLabel("Editable draft")).toHaveValue(/audit evidence/);
  await page.getByLabel("Editable draft").fill("I practiced risk assessment and documented a sample audit.");
  await page.getByRole("button", { name: "Save draft version" }).click();
  await expect(page.getByRole("region", { name: "Saved versions" })).toContainText("Version 1");

  await page.setViewportSize({ width: 390, height: 844 });
  await career.getByRole("button", { name: "deadlines", exact: true }).click();
  const grant = page.getByRole("region", { name: "Career deadlines" }).getByRole("listitem").filter({ hasText: "Cybersecurity study grant" });
  await expect(grant.getByRole("link", { name: "Source" })).toHaveAttribute("href", /example.invalid\/grants/);
  await grant.getByText("Verify deadline", { exact: true }).click();
  await grant.getByRole("checkbox").check();
  await grant.getByRole("button", { name: "Record verification" }).click();
  await expect(grant).toContainText("Owner verified");

  await career.getByRole("button", { name: "interviews", exact: true }).click();
  await page.getByRole("button", { name: "Next question" }).click();
  await expect(page.getByText(/unusual login alerts/)).toBeVisible();
  const spokenQuestion = page.waitForResponse((response) => response.url().includes("/interview/log-triage/audio"));
  await page.getByRole("button", { name: "Play question" }).click();
  expect((await spokenQuestion).ok()).toBe(true);
  await page.getByRole("button", { name: "Record answer" }).click();
  const stop = page.getByRole("button", { name: "Stop recording" });
  await expect(stop).toBeVisible();
  await page.waitForTimeout(600);
  await stop.click();
  await expect(page.getByLabel("Practice answer")).toHaveValue(/preserve evidence/);
  await page.getByRole("button", { name: "Get feedback" }).click();
  await expect(page.getByText("Covered ideas")).toBeVisible();
  await career.getByRole("button", { name: "roadmap", exact: true }).click();
  await expect(page.getByRole("link", { name: "ISACA CISM certification requirements" }).last()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test("skills, lab drafts, and spaced repetition work from the phone dashboard", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openCareer(page, 18768);
  await page.getByRole("button", { name: "Skills & portfolio", exact: true }).click();
  const skills = page.getByRole("navigation", { name: "Skills tools" });
  await page.getByLabel("Skill name").fill("Technical writing");
  await page.getByRole("combobox", { name: "Skill level" }).selectOption("2");
  await page.getByRole("button", { name: "Record skill", exact: true }).click();
  const evidence = page.getByRole("region", { name: "Skill evidence" });
  await evidence.getByText("Add evidence", { exact: true }).click();
  await evidence.getByLabel("Evidence title").fill("Restore report");
  await evidence.getByLabel("What it demonstrates").fill("Clear results from a sample recovery exercise.");
  await evidence.getByRole("button", { name: "Save evidence" }).click();
  await expect(evidence).toContainText("Restore report");
  const gap = page.getByRole("region", { name: "Gaps for your target role" }).getByRole("listitem").filter({ hasText: "Technical writing" });
  await expect(gap).toContainText("At target");

  await skills.getByRole("button", { name: "home lab", exact: true }).click();
  const imported = page.getByRole("region", { name: "Project from an imported note" });
  await imported.getByRole("combobox", { name: "Project note" }).selectOption({ label: "Practice restore lab" });
  await imported.getByRole("combobox", { name: "Project focus" }).selectOption("recovery");
  await imported.getByRole("button", { name: "Create project from note" }).click();
  await page.getByText("Edit project plan", { exact: true }).click();
  await page.getByLabel("Project objective").fill("Validate recovery of mock files.");
  await page.getByRole("button", { name: "Save project plan" }).click();
  await expect(page.getByRole("region", { name: "Practice restore lab" }).getByRole("paragraph")
    .filter({ hasText: "Validate recovery of mock files." })).toBeVisible();
  await page.getByLabel("Milestone name").fill("Verify sample file integrity");
  await page.getByRole("button", { name: "Add milestone" }).click();
  await page.getByRole("button", { name: "Complete milestone" }).click();
  await expect(page.getByRole("region", { name: "Milestones" })).toContainText("Completed");
  await page.getByLabel("Log title").fill("Restore test");
  await page.getByLabel("Build notes").fill("The sample data matched the original checksums.");
  await page.getByRole("button", { name: "Save log entry" }).click();
  await expect(page.getByRole("region", { name: "Build log" })).toContainText("matched the original checksums");
  await page.getByRole("combobox", { name: "Draft format" }).selectOption("portfolio");
  await page.getByRole("button", { name: "Generate project draft" }).click();
  await expect(page.getByLabel("Editable project draft")).toHaveValue(/Verify sample file integrity/);
  await page.getByRole("button", { name: "Save project draft" }).click();
  await expect(page.getByRole("region", { name: "Portfolio drafts" })).toContainText("Version 1");

  await skills.getByRole("button", { name: "study", exact: true }).click();
  await page.getByLabel("Certification or study goal").fill("Security fundamentals");
  await page.getByRole("button", { name: "Save study plan" }).click();
  await page.getByRole("combobox", { name: "Study source" }).selectOption({ label: "Recovery fundamentals" });
  await page.getByRole("button", { name: "Generate flashcards" }).click();
  await expect(page.getByLabel("Question 1", { exact: true })).toHaveValue("What is RTO?");
  await page.getByRole("button", { name: "Save flashcards" }).click();
  const review = page.getByRole("region", { name: "Security fundamentals", exact: true });
  await expect(review).toContainText("4 due");
  await review.getByRole("button", { name: "Reveal answer" }).click();
  await expect(review.getByText(/target time to restore/)).toBeVisible();
  await review.getByRole("button", { name: "good", exact: true }).click();
  await expect(review).toContainText("3 due");
  await review.getByRole("button", { name: "Practice quiz" }).click();
  await review.getByRole("radio", { name: "The maximum acceptable amount of data loss measured in time." }).check();
  await review.getByRole("button", { name: "Check answer" }).click();
  await expect(review.getByRole("status")).toContainText("Correct.");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: testInfo.outputPath("study-phone.png"), fullPage: true });
  await page.setViewportSize({ width: 320, height: 700 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
