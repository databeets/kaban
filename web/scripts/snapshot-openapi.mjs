// Saves the running Kaban server's OpenAPI document for the contract test (design decision 6).
import { mkdirSync, writeFileSync } from "node:fs";

const port = process.env["KABAN_PORT"] ?? "4100";
const url = `http://127.0.0.1:${port}/api/openapi.json`;
const response = await fetch(url);
if (!response.ok) {
  console.error(`GET ${url} answered ${String(response.status)}`);
  process.exit(1);
}
/** @type {unknown} */
const document = await response.json();
mkdirSync(new URL("../src/api/", import.meta.url), { recursive: true });
writeFileSync(
  new URL("../src/api/openapi.snapshot.json", import.meta.url),
  `${JSON.stringify(document, null, 2)}\n`,
);
console.log("saved src/api/openapi.snapshot.json");
