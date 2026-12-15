import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { validateApiBaseUrl } from "../config-validation.mjs";

const frontendRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const outputDirectory = path.join(frontendRoot, ".desktop-build");
const outputFile = path.join(outputDirectory, "runtime-config.json");

export function writeRuntimeConfig(value = process.env.ADINATH_API_BASE_URL) {
  const apiBaseUrl = value ? validateApiBaseUrl(value) : null;
  mkdirSync(outputDirectory, { recursive: true });
  writeFileSync(outputFile, `${JSON.stringify({ version: 1, apiBaseUrl }, null, 2)}\n`, { mode: 0o600 });
  return outputFile;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    const output = writeRuntimeConfig();
    process.stdout.write(`${process.env.ADINATH_API_BASE_URL ? "Validated central API endpoint" : "Installer will ask for the central API endpoint on first launch"}; wrote ${path.relative(frontendRoot, output)}.\n`);
  } catch (error) {
    process.stderr.write(`${error.message}\n`);
    process.exitCode = 1;
  }
}
