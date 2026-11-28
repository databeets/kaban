// Fails when the built app could break the rules in design decisions 13 and 20:
// nothing from another origin, no inline code, no data: URLs, only known file types.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { extname, join, relative, resolve } from "node:path";

const dist = resolve(process.argv[2] ?? "dist");
const knownTypes = new Set([".html", ".js", ".css", ".svg", ".png"]);
/** @type {string[]} */
const problems = [];

/**
 * @param {string} dir
 * @returns {string[]}
 */
function list(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? list(path) : [path];
  });
}

/**
 * @param {string} file
 * @param {string} text
 */
function checkMarkup(file, text) {
  /** @type {[RegExp, string][]} */
  const rules = [
    [/<script\b(?![^>]*\bsrc\s*=)[^>]*>/i, "inline <script> without src"],
    [/<style\b/i, "<style> element"],
    [/<[^>]+\sstyle\s*=/i, "style attribute"],
    [/<[^>]+\son[a-z]+\s*=/i, "inline event handler attribute"],
    [/<base\b/i, "<base> element"],
  ];
  for (const [pattern, what] of rules) {
    if (pattern.test(text)) problems.push(`${file}: ${what}`);
  }
}

/**
 * @param {string} file
 * @param {string} text
 */
function checkText(file, text) {
  if (/https?:/i.test(text)) problems.push(`${file}: absolute http(s) URL`);
  if (/["'(=]\s*\/\/[^\s"')/]/.test(text)) problems.push(`${file}: protocol-relative URL`);
  if (/\bdata:/i.test(text)) problems.push(`${file}: data: URL`);
}

for (const path of list(dist)) {
  const file = relative(dist, path);
  const ext = extname(path).toLowerCase();
  if (!knownTypes.has(ext))
    problems.push(`${file}: file type ${ext || "(none)"} is not served by the server`);
  if (ext === ".html") {
    const text = readFileSync(path, "utf8");
    checkMarkup(file, text);
    checkText(file, text);
  } else if (ext === ".css") {
    checkText(file, readFileSync(path, "utf8"));
  }
}

if (problems.length > 0) {
  console.error(`check-dist failed:\n${problems.map((p) => `  ${p}`).join("\n")}`);
  process.exit(1);
}
console.log("check-dist: ok");
