import { spawnSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { writeRuntimeConfig } from "./prepare-runtime-config.mjs";

const frontendRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const mode = process.argv[2];

if (mode !== "--dir" && mode !== "--installer") {
  process.stderr.write("Usage: npm run desktop:dir | npm run desktop:installer\n");
  process.exit(2);
}

try {
  writeRuntimeConfig();
} catch (error) {
  process.stderr.write(`${error.message}\n`);
  process.exit(1);
}

function run(command, args) {
  const result = spawnSync(command, args, { cwd: frontendRoot, stdio: "inherit", windowsHide: true });
  if (result.error) throw result.error;
  if (result.status !== 0) process.exit(result.status ?? 1);
}

try {
  run(process.execPath, ["node_modules/vite/bin/vite.js", "build"]);
  const builderArgs = mode === "--dir" ? ["--dir"] : ["--win", "nsis"];
  run(process.execPath, ["node_modules/electron-builder/cli.js", ...builderArgs]);
} catch (error) {
  process.stderr.write(`${error.message}\n`);
  process.exitCode = 1;
}
