// Saves the running Kaban server's OpenAPI document for the contract test (design decision 6).
// An optional argument names the file in src/api/ (default openapi.snapshot.json); the contract
// test also reads openapi.identity.snapshot.json, saved from a server with identity on.
import { mkdirSync, writeFileSync } from "node:fs";

const port = process.env["KABAN_PORT"] ?? "4180";
const name = process.argv[2] ?? "openapi.snapshot.json";
if (!/^[a-z.]+\.json$/.test(name)) {
  console.error(`not a snapshot file name: ${name}`);
  process.exit(2);
}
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
  new URL(`../src/api/${name}`, import.meta.url),
  `${JSON.stringify(document, null, 2)}\n`,
);
console.log(`saved src/api/${name}`);
