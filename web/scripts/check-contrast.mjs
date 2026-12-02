// Checks the WCAG contrast of the colour pairs the app draws, in both themes, from the tokens in
// src/styles/tokens.css. Text needs 4.5:1; meters, dots and swatches (non-text) need 3:1.
import { readFileSync } from "node:fs";

const css = readFileSync(new URL("../src/styles/tokens.css", import.meta.url), "utf8");

/**
 * The colour tokens of one block of the stylesheet.
 * @param {string} selector
 * @returns {Map<string, string>}
 */
function tokens(selector) {
  const start = css.indexOf(`${selector} {`);
  if (start < 0) throw new Error(`no block for ${selector}`);
  const end = css.indexOf("}", start);
  /** @type {Map<string, string>} */
  const found = new Map();
  for (const match of css.slice(start, end).matchAll(/--([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})\s*;/g)) {
    found.set(String(match[1]), String(match[2]));
  }
  return found;
}

/**
 * @param {string} hex
 * @returns {number[]}
 */
function channels(hex) {
  return [1, 3, 5].map((at) => Number.parseInt(hex.slice(at, at + 2), 16));
}

/**
 * @param {string} hex
 * @returns {number}
 */
function luminance(hex) {
  const [r = 0, g = 0, b = 0] = channels(hex).map((value) => {
    const channel = value / 255;
    return channel <= 0.03928 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/**
 * @param {string} a
 * @param {string} b
 * @returns {number}
 */
function ratio(a, b) {
  const first = luminance(a);
  const second = luminance(b);
  return (Math.max(first, second) + 0.05) / (Math.min(first, second) + 0.05);
}

/**
 * The colour of `fg` laid over `bg` at the given share.
 * @param {string} fg
 * @param {string} bg
 * @param {number} share
 * @returns {string}
 */
function mix(fg, bg, share) {
  const a = channels(fg);
  const b = channels(bg);
  const hex = [0, 1, 2].map((i) =>
    Math.round((a[i] ?? 0) * share + (b[i] ?? 0) * (1 - share))
      .toString(16)
      .padStart(2, "0"),
  );
  return `#${hex.join("")}`;
}

const themes = [
  { name: "light", map: tokens(":root") },
  { name: "dark", map: tokens(':root[data-theme="dark"]') },
];

let failures = 0;
for (const { name, map } of themes) {
  /** @param {string} key */
  const get = (key) => {
    const value = map.get(key);
    if (value === undefined) throw new Error(`token --${key} is missing in the ${name} set`);
    return value;
  };
  const banner = mix(get("bad"), get("bar"), 0.12);
  const panelMessage = mix(get("bad"), get("card"), 0.1);
  const etaRunBg = mix(get("run"), get("card"), 0.1);
  const etaWarnBg = mix(get("warn"), get("card"), 0.1);
  const etaBadBg = mix(get("bad"), get("card"), 0.1);
  const tlAgentBg = mix(get("run"), get("card"), 0.14);
  const tlGateBg = mix(get("focus"), get("card"), 0.14);
  const tlWaitBg = mix(get("ask"), get("card"), 0.14);
  const tlDoneBg = mix(get("ok"), get("card"), 0.14);
  const tlOverdueBg = mix(get("bad"), get("card"), 0.14);
  const pairs = [
    { fg: get("ink"), bg: get("bg"), min: 4.5, label: "text on the page" },
    { fg: get("ink"), bg: get("card"), min: 4.5, label: "card title" },
    { fg: get("ink2"), bg: get("card"), min: 4.5, label: "card details" },
    { fg: get("ink3"), bg: get("card"), min: 4.5, label: "card id and small print" },
    { fg: get("ink3"), bg: get("lane"), min: 4.5, label: "lane count and empty text" },
    { fg: get("ink3"), bg: get("lane-gate"), min: 4.5, label: "description under a gate header" },
    { fg: get("ink3"), bg: get("lane-ask"), min: 4.5, label: "description in the answer lane" },
    { fg: get("ink3"), bg: get("bar"), min: 4.5, label: "top bar small print" },
    { fg: get("ink2"), bg: get("bar"), min: 4.5, label: "top bar text" },
    { fg: get("ink2"), bg: get("chip"), min: 4.5, label: "chips" },
    { fg: get("ink"), bg: get("chip"), min: 4.5, label: "pressed control" },
    { fg: get("gate-hd-ink"), bg: get("gate-hd"), min: 4.5, label: "gate lane header" },
    { fg: get("gate-hd-ink2"), bg: get("gate-hd"), min: 4.5, label: "gate lane count" },
    { fg: get("ask-hd-ink"), bg: get("ask-hd"), min: 4.5, label: "answer lane header and count" },
    { fg: get("bg"), bg: get("ink"), min: 4.5, label: "primary button and notice text" },
    { fg: get("urg"), bg: get("card"), min: 4.5, label: "id of an urgent card" },
    { fg: get("focus"), bg: get("card"), min: 4.5, label: "updated and unblocked marker text" },
    { fg: get("bad"), bg: get("card"), min: 4.5, label: "field error text" },
    { fg: get("ok"), bg: get("chip"), min: 4.5, label: "done lane label" },
    { fg: get("bad"), bg: banner, min: 4.5, label: "banner heading" },
    { fg: get("ink"), bg: banner, min: 4.5, label: "banner text" },
    { fg: get("ink"), bg: get("card"), min: 4.5, label: "access token dialog title and field" },
    { fg: get("ink2"), bg: get("card"), min: 4.5, label: "access token dialog text" },
    { fg: get("ink3"), bg: get("card"), min: 4.5, label: "access token field label" },
    { fg: get("ask"), bg: get("card"), min: 4.5, label: "access token storage note" },
    { fg: get("ask"), bg: get("card"), min: 4.5, label: "open question marker on a card" },
    { fg: get("ask"), bg: get("card"), min: 4.5, label: "open question in the card panel" },
    { fg: get("bad"), bg: get("card"), min: 4.5, label: "access token field error" },
    { fg: get("focus"), bg: get("card"), min: 4.5, label: "access token link to 127.0.0.1" },
    { fg: get("bad"), bg: get("card"), min: 3, label: "access token field border, invalid" },
    { fg: get("ink"), bg: panelMessage, min: 4.5, label: "card panel message" },
    { fg: get("bad"), bg: get("card"), min: 4.5, label: "Delete this board in More" },
    { fg: get("bad"), bg: get("chip"), min: 4.5, label: "Delete this board, focused or hovered" },
    { fg: get("card"), bg: get("bad"), min: 4.5, label: "Delete board button" },
    { fg: get("ink2"), bg: get("card"), min: 4.5, label: "delete dialog text" },
    { fg: get("ask"), bg: get("card"), min: 4.5, label: "delete dialog waiting note" },
    { fg: get("bad"), bg: get("card"), min: 4.5, label: "delete dialog refusal" },
    { fg: get("ink2"), bg: get("chip"), min: 4.5, label: "card panel comparison and note" },
    { fg: get("ink3"), bg: get("card"), min: 4.5, label: "card panel labels and lane notes" },
    { fg: get("run"), bg: get("card"), min: 4.5, label: "agent working marker on a card" },
    { fg: get("bad"), bg: get("card"), min: 4.5, label: "run failed and stuck markers" },
    { fg: get("ask"), bg: get("card"), min: 4.5, label: "waiting to be moved marker" },
    { fg: get("run"), bg: etaRunBg, min: 4.5, label: "ETA on-track badge" },
    { fg: get("warn"), bg: etaWarnBg, min: 4.5, label: "ETA delayed or overdue badge" },
    { fg: get("bad"), bg: etaBadBg, min: 4.5, label: "ETA stuck badge" },
    { fg: get("ink2"), bg: get("chip"), min: 4.5, label: "ETA queued badge" },
    { fg: get("ink2"), bg: get("chip"), min: 4.5, label: "scheduled date badge" },
    { fg: get("warn"), bg: etaWarnBg, min: 4.5, label: "due-soon date badge" },
    { fg: get("bad"), bg: etaBadBg, min: 4.5, label: "overdue date badge" },
    { fg: get("ink"), bg: tlAgentBg, min: 4.5, label: "timeline agent bar label" },
    { fg: get("ink"), bg: tlGateBg, min: 4.5, label: "timeline gate bar label" },
    { fg: get("ink"), bg: tlWaitBg, min: 4.5, label: "timeline waiting bar label" },
    { fg: get("ink"), bg: tlDoneBg, min: 4.5, label: "timeline done bar label" },
    { fg: get("ink"), bg: tlOverdueBg, min: 4.5, label: "timeline overdue bar label" },
    { fg: get("ink2"), bg: get("card"), min: 4.5, label: "runner name and overview details" },
    { fg: get("ink3"), bg: get("card"), min: 4.5, label: "run and overview times" },
    { fg: get("ink"), bg: get("bg"), min: 4.5, label: "overview heading and group names" },
    { fg: get("ink3"), bg: get("bg"), min: 4.5, label: "overview group counts and empty text" },
    { fg: get("imp"), bg: get("card"), min: 3, label: "impact meter step" },
    { fg: get("urg"), bg: get("card"), min: 3, label: "urgency meter step" },
    { fg: get("ok"), bg: get("bar"), min: 3, label: "connection dot, live" },
    { fg: get("warn"), bg: get("bar"), min: 3, label: "connection dot, reconnecting" },
    { fg: get("bad"), bg: get("bar"), min: 3, label: "connection dot, offline" },
    { fg: get("focus"), bg: get("lane"), min: 3, label: "focus outline and drop target" },
    ...["g1", "g2", "g3", "g4", "g5", "g6", "g7", "g8"].map((goal) => ({
      fg: get(goal),
      bg: get("card"),
      min: 3,
      label: `goal swatch ${goal}`,
    })),
  ];
  for (const { fg, bg, min, label } of pairs) {
    const value = ratio(fg, bg);
    const ok = value >= min;
    if (!ok) failures += 1;
    const shown = value.toFixed(2).padStart(5);
    console.log(
      `${ok ? "ok  " : "FAIL"} ${name.padEnd(5)} ${shown} (needs ${String(min)})  ${label}`,
    );
  }
}

if (failures > 0) {
  console.error(`${String(failures)} pair(s) below the minimum`);
  process.exit(1);
}
console.log("contrast: ok");
