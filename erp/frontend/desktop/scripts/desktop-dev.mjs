import { spawn } from "node:child_process";
import path from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { fileURLToPath } from "node:url";
import { validateApiBaseUrl } from "../config-validation.mjs";

const frontendRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const viteUrl = "http://127.0.0.1:5173";
const apiOrigin = validateApiBaseUrl(process.env.ADINATH_API_BASE_URL || "http://127.0.0.1:8000", { allowLoopbackHttp: true });
const npmCommand = process.platform === "win32" ? "npm.cmd" : "npm";
let viteProcess;
let electronProcess;

async function isViteAvailable() {
  try {
    const response = await fetch(viteUrl, { signal: AbortSignal.timeout(1200) });
    return response.ok;
  } catch {
    return false;
  }
}

async function waitForVite() {
  for (let attempt = 0; attempt < 60; attempt += 1) {
    if (await isViteAvailable()) return;
    if (viteProcess?.exitCode !== null && viteProcess?.exitCode !== undefined) {
      throw new Error(`Vite stopped with exit code ${viteProcess.exitCode}.`);
    }
    await delay(500);
  }
  throw new Error("Vite did not start at http://127.0.0.1:5173 within 30 seconds.");
}

async function stopOwnedProcesses() {
  if (electronProcess && electronProcess.exitCode === null) electronProcess.kill();
  if (viteProcess && viteProcess.exitCode === null) viteProcess.kill();
}

try {
  if (!(await isViteAvailable())) {
    viteProcess = spawn(npmCommand, ["run", "dev", "--", "--host", "127.0.0.1", "--strictPort"], {
      cwd: frontendRoot,
      env: process.env,
      stdio: "inherit",
      windowsHide: true,
    });
  }
  await waitForVite();

  const electronCli = path.join(frontendRoot, "node_modules", "electron", "cli.js");
  const electronEnvironment = { ...process.env, ADINATH_API_BASE_URL: apiOrigin };
  // Some IDE shells set this for Node child processes; Electron must start as a GUI runtime.
  delete electronEnvironment.ELECTRON_RUN_AS_NODE;
  const electronArguments = [electronCli];
  if (process.env.ADINATH_DESKTOP_CDP === "1") {
    const debugPort = process.env.ADINATH_DESKTOP_CDP_PORT || "9333";
    if (!/^\d{4,5}$/.test(debugPort)) throw new Error("ADINATH_DESKTOP_CDP_PORT must be a valid local debug port.");
    electronArguments.push(`--remote-debugging-port=${debugPort}`);
  }
  electronArguments.push("desktop/main.cjs");
  electronProcess = spawn(process.execPath, electronArguments, {
    cwd: frontendRoot,
    env: electronEnvironment,
    stdio: "inherit",
    windowsHide: false,
  });
  electronProcess.on("exit", (code) => {
    process.exitCode = code ?? 0;
  });
  await new Promise((resolve) => electronProcess.once("exit", resolve));
} catch (error) {
  process.stderr.write(`${error.message}\n`);
  process.exitCode = 1;
} finally {
  await stopOwnedProcesses();
}
