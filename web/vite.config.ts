import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import tailwind from "@tailwindcss/vite";
import { defineConfig } from "vite";

const worker = readFileSync(new URL("./src/service-worker.js", import.meta.url), "utf8");

export default defineConfig({
  plugins: [
    tailwind(),
    {
      name: "jarvis-offline-shell",
      apply: "build",
      enforce: "post",
      generateBundle(_, bundle) {
        const files = [
          "/", "/manifest.webmanifest", "/icons/jarvis-192.png", "/icons/jarvis-512.png",
          ...Object.keys(bundle).filter((name) => name.startsWith("assets/")).map((name) => "/" + name),
        ];
        const version = createHash("sha256").update(worker).update(files.join("\n")).digest("hex").slice(0, 12);
        this.emitFile({
          type: "asset",
          fileName: "sw.js",
          source: worker
            .replace("/* CACHE_VERSION */", JSON.stringify("jarvis-shell-" + version))
            .replace("/* SHELL_FILES */", JSON.stringify(files)),
        });
      },
    },
  ],
});
