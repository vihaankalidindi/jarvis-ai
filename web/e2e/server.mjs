import { spawn } from "node:child_process";
import { resolve } from "node:path";

const python = process.env.JARVIS_TEST_PYTHON;
const args = [
  "-m", "uvicorn", "tests.dashboard_fixture:app", "--host", "127.0.0.1",
  "--port", process.env.JARVIS_TEST_PORT || "18765", "--no-access-log", "--no-proxy-headers",
];
const server = spawn(python || "uv", python ? args : ["run", "--no-sync", "python", ...args], {
  cwd: process.env.JARVIS_TEST_REPO || resolve(".."),
  env: { ...process.env, JARVIS_TEST_ASSETS: resolve("dist") },
  stdio: "inherit",
});
server.on("exit", (code) => process.exit(code ?? 1));
for (const signal of ["SIGTERM", "SIGINT"]) process.on(signal, () => server.kill(signal));
