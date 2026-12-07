import { expect, test } from "@playwright/test";
import { authenticatorCode } from "./auth";

test("voice starts as the chat mode and setup guides private services", async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator.mediaDevices, "getUserMedia", {
      configurable: true,
      value: async () => {
        const context = new AudioContext();
        const source = context.createOscillator();
        const gain = context.createGain();
        const destination = context.createMediaStreamDestination();
        gain.gain.value = 0.25;
        source.connect(gain).connect(destination);
        source.start();
        source.stop(context.currentTime + 0.85);
        return destination.stream;
      },
    });
  });
  await page.goto("http://127.0.0.1:18772/");
  await page.getByLabel("Authenticator code").fill(authenticatorCode());
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Good to see you. What are we working on?" })).toBeVisible();
  const mode = page.getByRole("group", { name: "Conversation mode" });
  await expect(mode.getByRole("button", { name: "Voice" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByLabel("Voice assistant")).toContainText("Wake word: “Jarvis”");
  await page.getByRole("button", { name: "Start listening" }).click();
  await expect(page.getByLabel("Voice assistant")).toContainText("You: say hello.", { timeout: 12_000 });
  await expect(page.getByLabel("Voice assistant")).toContainText("Local reply from Jarvis.");
  await page.getByRole("button", { name: "Stop listening" }).click();
  await mode.getByRole("button", { name: "Text" }).click();
  await expect(page.getByRole("textbox", { name: "Ask Jarvis" })).toBeVisible();
  await page.getByRole("navigation", { name: "Workspace" }).getByRole("button", { name: "Setup" }).click();
  await expect(page.getByRole("region", { name: "Finish your private setup" })).toContainText("qwen3:8b: installed");
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByRole("heading", { name: "2. Local voice" })).toBeVisible();
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByRole("heading", { name: "3. Private data" })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Encrypted backup" }).click();
  await expect(page.getByRole("heading", { name: "5. Encrypted backup" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});
