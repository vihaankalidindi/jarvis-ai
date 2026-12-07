import { expect, test } from "@playwright/test";
import { authenticatorCode } from "./auth";

test("installed app controls Muse scopes and automation permissions in the GUI", async ({ page }) => {
  await page.goto("http://127.0.0.1:18773/");
  await page.getByLabel("Authenticator code").fill(authenticatorCode());
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByRole("navigation", { name: "Workspace" }).getByRole("button", { name: "Setup" }).click();
  await expect(page.getByRole("heading", { name: "Connect and authorize Jarvis" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Encrypted backups" })).toBeVisible();
  await page.getByLabel("Allow Messages").check();
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Save and restart Jarvis" }).click();
  await expect(page.getByText("Settings saved. Reopen the Jarvis Mac app to apply them.")).toBeVisible();
  await page.getByRole("navigation", { name: "Workspace" }).getByRole("button", { name: "Sources" }).click();
  const wizard = page.getByRole("region", { name: "Connect a source" });
  await wizard.getByLabel("Connection name").fill("muse-new");
  await wizard.getByLabel("Allow note writes").check();
  await wizard.getByLabel("Allow Muse to claim tasks I approve in Jarvis").check();
  page.once("dialog", (dialog) => dialog.accept());
  await wizard.getByRole("button", { name: "Create connection" }).click();
  await expect(wizard.getByText("Save this connection now · muse-new")).toBeVisible();
  await expect(page.getByRole("region", { name: "Connections" })).toContainText("muse-new");
  await page.getByRole("region", { name: "Connections" }).getByRole("button", { name: "Edit permissions" }).last().click();
  await wizard.getByLabel("Allow note reads").check();
  page.once("dialog", (dialog) => dialog.accept());
  await wizard.getByRole("button", { name: "Save permissions and rotate token" }).click();
  await expect(page.getByRole("region", { name: "Connections" })).toContainText("Can read: note");
});
