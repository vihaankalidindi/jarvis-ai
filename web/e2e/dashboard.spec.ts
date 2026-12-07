import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

import { authenticatorCode } from "./auth";

test("private dashboard signs in, captures, approves Muse tasks, and opens offline", async ({ page, context, request }, testInfo) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Sign in to Jarvis" })).toBeVisible();
  await page.getByRole("textbox", { name: "Authenticator code" }).fill(authenticatorCode());
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Good to see you. What are we working on?" })).toBeVisible();
  await page.getByRole("group", { name: "Conversation mode" }).getByRole("button", { name: "Text" }).click();
  await page.screenshot({ path: testInfo.outputPath("desktop.png") });

  const messages = page.getByRole("log", { name: "Chat messages" });
  await page.getByRole("textbox", { name: "Ask Jarvis" }).fill("Say hello.");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(messages.getByText("Local reply from Jarvis.", { exact: true })).toBeVisible();
  await page.locator('input[type="file"]').setInputFiles("public/icons/jarvis-192.png");
  await page.getByRole("textbox", { name: "Ask Jarvis" }).fill("Describe this image.");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(messages.getByText("Image received by the vision model.")).toBeVisible();

  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Capture", exact: true }).click();
  await page.getByRole("textbox", { name: "Capture a note" }).fill("Pack the workshop kit.");
  await page.getByRole("button", { name: "Save note" }).click();
  await expect(page.getByText("Note saved", { exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Quick capture" }).locator("summary")
    .getByText("Pack the workshop kit.", { exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("mobile.png") });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

  await page.getByRole("button", { name: "Chat", exact: true }).click();
  await page.getByRole("textbox", { name: "Ask Jarvis" }).fill("Start a short review timer.");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByRole("group", { name: "Action approval" })).toContainText("Review timer");
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toBeEnabled();
  await page.reload();
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await page.getByRole("button", { name: "Reminders", exact: true }).click();
  await expect(page.getByText("Review timer", { exact: true })).toBeVisible();
  await expect(page.getByText(/^Due · /)).toBeVisible();

  await page.getByRole("button", { name: "Sources", exact: true }).click();
  await expect(page.getByRole("region", { name: "Connections" }).getByText("muse-browser")).toBeVisible();
  await page.getByLabel("Exact instructions").fill("Return one synthetic workshop note.");
  await page.getByRole("button", { name: "Review task" }).click();
  const review = page.getByRole("group", { name: "Muse task approval" });
  await expect(review).toBeVisible();
  const muse = { Authorization: "Bearer " + "v".repeat(43) };
  expect((await (await request.get("/muse/tasks", { headers: muse })).json()).tasks).toEqual([]);
  await review.getByRole("button", { name: "Approve task" }).click();
  await expect(page.getByText("queued", { exact: true })).toBeVisible();
  const task = (await (await request.get("/muse/tasks", { headers: muse })).json()).tasks[0];
  const claim_id = randomUUID();
  const claimed = await request.post("/muse/tasks/" + task.id + "/claim", { headers: muse, data: { claim_id } });
  expect((await claimed.json()).instructions).toBe("Return one synthetic workshop note.");
  const now = new Date().toISOString();
  const result = await request.post("/ingest", { headers: muse, data: {
    id: randomUUID(), source: "muse", type: "note", domain: "capture",
    observed_at: now, fetched_at: now, confidence: 1, provenance: { app: "Mock Muse" },
    dedupe_key: "test:workshop", payload: { title: "Reviewed result", text: "Synthetic Muse data." },
    task_id: task.id, claim_id,
  } });
  expect((await result.json()).status).toBe("accepted");
  await page.getByRole("button", { name: "Refresh", exact: true }).click();
  await expect(page.getByText("done", { exact: true })).toBeVisible();
  await page.getByLabel("Pasted data").fill('{"title":"Manual import","text":"Fixture preview"}');
  await page.getByRole("button", { name: "Preview import" }).click();
  await expect(page.getByRole("button", { name: "Save record", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Save record", exact: true }).click();
  await expect(page.getByText("Record saved.", { exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("sources-mobile.png"), fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

  await page.waitForFunction(() => Boolean(navigator.serviceWorker.controller));
  expect(await page.evaluate(async () => {
    for (const name of await caches.keys()) {
      const entries = await (await caches.open(name)).keys();
      if (entries.some((entry) => new URL(entry.url).pathname.startsWith("/v1/"))) return false;
    }
    return true;
  })).toBe(true);
  await context.setOffline(true);
  await page.reload({ waitUntil: "domcontentloaded" });
  await expect(page.getByRole("heading", { name: "Jarvis is offline" })).toBeVisible();
  await expect(page.getByText("Pack the workshop kit.", { exact: true })).toHaveCount(0);
});
