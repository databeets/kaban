import { Fragment } from "react";
import type { ReactNode } from "react";

const FENCE_RE = /^\s*```/;
const HEADING_RE = /^(#{1,6})\s+(.+)$/;
const QUOTE_RE = /^>\s?(.*)$/;
const UL_RE = /^[-*]\s+(.+)$/;
const OL_RE = /^\d+\.\s+(.+)$/;

const MAX_INLINE_DEPTH = 4;
const MAX_QUOTE_DEPTH = 4;

function hasControlChar(value: string): boolean {
  for (let i = 0; i < value.length; i += 1) {
    const code = value.charCodeAt(i);
    if (code <= 0x1f || code === 0x7f) return true;
  }
  return false;
}

/**
 * Returns a normalized `http:` or `https:` URL when `raw` is a valid web URL, or `null` for any
 * other scheme (`javascript:`, `data:`, `vbscript:`, relative paths, control characters, etc.).
 */
export function safeHttpUrl(raw: string): string | null {
  const trimmed = raw.trim();
  if (trimmed === "" || hasControlChar(trimmed)) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    if (parsed.hostname === "") return null;
    return parsed.href;
  } catch {
    return null;
  }
}

function isBlockStart(line: string): boolean {
  return (
    line.trim() === "" ||
    FENCE_RE.test(line) ||
    HEADING_RE.test(line) ||
    QUOTE_RE.test(line) ||
    UL_RE.test(line) ||
    OL_RE.test(line)
  );
}

/** Finds a markdown link `[label](url)` starting at `start`, returning its parts and end index. */
function matchMarkdownLink(
  text: string,
  start: number,
): { label: string; url: string; end: number } | null {
  if (text[start] !== "[") return null;
  let closeBracket = -1;
  for (let i = start + 1; i < text.length; i += 1) {
    const ch = text[i];
    if (ch === "[") return null;
    if (ch === "]") {
      closeBracket = i;
      break;
    }
  }
  if (closeBracket <= start + 1 || text[closeBracket + 1] !== "(") return null;
  let depth = 1;
  let closeParen = -1;
  for (let i = closeBracket + 2; i < text.length; i += 1) {
    const ch = text[i];
    if (ch === "(") depth += 1;
    else if (ch === ")") {
      depth -= 1;
      if (depth === 0) {
        closeParen = i;
        break;
      }
    }
  }
  if (closeParen < 0) return null;
  return {
    label: text.slice(start + 1, closeBracket),
    url: text.slice(closeBracket + 2, closeParen),
    end: closeParen + 1,
  };
}

/** Finds a bare `http://` or `https://` URL starting at `start`. */
function matchAutoLink(text: string, start: number): string | null {
  if (start > 0) {
    const prev = text[start - 1] ?? "";
    if (!/[\s([<]/.test(prev)) return null;
  }
  const rest = text.slice(start);
  if (!rest.startsWith("https://") && !rest.startsWith("http://")) return null;
  let end = start;
  while (end < text.length) {
    const ch = text[end] ?? "";
    if (/[\s<>[\]"'`]/.test(ch)) break;
    end += 1;
  }
  let candidate = text.slice(start, end);
  while (candidate.length > 0) {
    const last = candidate[candidate.length - 1] ?? "";
    if (/[.,;:!?]/.test(last)) {
      candidate = candidate.slice(0, -1);
      continue;
    }
    if (last === ")") {
      const opens = (candidate.match(/\(/g) ?? []).length;
      const closes = (candidate.match(/\)/g) ?? []).length;
      if (closes > opens) {
        candidate = candidate.slice(0, -1);
        continue;
      }
    }
    break;
  }
  return candidate.length > "http://".length ? candidate : null;
}

/** Finds a single-asterisk italic closing `*` (not part of `**`) starting after `start`. */
function findItalicEnd(text: string, start: number): number {
  for (let i = start + 1; i < text.length; i += 1) {
    if (text[i] === "*") {
      if (text[i + 1] === "*") {
        i += 1;
        continue;
      }
      if (text[i - 1] !== " ") return i;
    }
  }
  return -1;
}

function renderInline(text: string, allowLinks: boolean, depth: number): ReactNode[] {
  const nodes: ReactNode[] = [];
  let buf = "";
  let key = 0;
  let i = 0;

  const flush = () => {
    if (buf !== "") {
      nodes.push(buf);
      buf = "";
    }
  };

  while (i < text.length) {
    const ch = text[i] ?? "";

    // Inline code: literal text inside backticks.
    if (ch === "`") {
      const end = text.indexOf("`", i + 1);
      if (end > i + 1) {
        flush();
        nodes.push(
          <code className="md-code" key={`c-${String(key++)}`}>
            {text.slice(i + 1, end)}
          </code>,
        );
        i = end + 1;
        continue;
      }
    }

    // Markdown link: [label](url), strictly http(s) only.
    if (allowLinks && ch === "[") {
      const link = matchMarkdownLink(text, i);
      if (link !== null) {
        flush();
        const safe = safeHttpUrl(link.url);
        const labelNodes = renderInline(link.label, false, depth + 1);
        if (safe !== null) {
          nodes.push(
            <a
              className="md-link"
              href={safe}
              target="_blank"
              rel="noopener noreferrer"
              key={`a-${String(key++)}`}
            >
              {labelNodes}
            </a>,
          );
        } else {
          // Blocked scheme (e.g. javascript:, data:): keep readable label as plain text, never a link.
          nodes.push(<Fragment key={`t-${String(key++)}`}>{labelNodes}</Fragment>);
        }
        i = link.end;
        continue;
      }
    }

    // Bold: **text**
    if (depth < MAX_INLINE_DEPTH && ch === "*" && text[i + 1] === "*") {
      const end = text.indexOf("**", i + 2);
      if (end > i + 2) {
        flush();
        nodes.push(
          <strong key={`b-${String(key++)}`}>
            {renderInline(text.slice(i + 2, end), allowLinks, depth + 1)}
          </strong>,
        );
        i = end + 2;
        continue;
      }
    }

    // Italic: *text*
    if (depth < MAX_INLINE_DEPTH && ch === "*" && text[i + 1] !== "*" && text[i + 1] !== " ") {
      const end = findItalicEnd(text, i);
      if (end > i + 1) {
        flush();
        nodes.push(
          <em key={`e-${String(key++)}`}>
            {renderInline(text.slice(i + 1, end), allowLinks, depth + 1)}
          </em>,
        );
        i = end + 1;
        continue;
      }
    }

    // Autolinked bare http:// or https:// URL.
    if (allowLinks && ch === "h") {
      const candidate = matchAutoLink(text, i);
      if (candidate !== null) {
        const safe = safeHttpUrl(candidate);
        if (safe !== null) {
          flush();
          nodes.push(
            <a
              className="md-link"
              href={safe}
              target="_blank"
              rel="noopener noreferrer"
              key={`u-${String(key++)}`}
            >
              {candidate}
            </a>,
          );
          i += candidate.length;
          continue;
        }
      }
    }

    buf += ch;
    i += 1;
  }

  flush();
  return nodes;
}

function renderBlocks(text: string, depth: number): ReactNode[] {
  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let key = 0;
  let i = 0;

  while (i < lines.length) {
    const line = lines[i] ?? "";
    if (line.trim() === "") {
      i += 1;
      continue;
    }

    // Fenced code block
    if (FENCE_RE.test(line)) {
      const codeLines: string[] = [];
      i += 1;
      while (i < lines.length) {
        const next = lines[i] ?? "";
        if (/^\s*```\s*$/.test(next)) {
          i += 1;
          break;
        }
        codeLines.push(next);
        i += 1;
      }
      blocks.push(
        <pre className="md-pre" key={`pre-${String(key++)}`}>
          <code>{codeLines.join("\n")}</code>
        </pre>,
      );
      continue;
    }

    // Heading (#, ##, ### -> h4, h5, h6 to preserve dialog heading hierarchy)
    const heading = HEADING_RE.exec(line);
    if (heading !== null) {
      const hashes = heading[1] ?? "#";
      const content = (heading[2] ?? "").replace(/\s+#+\s*$/, "");
      const level = Math.min(hashes.length, 3);
      const children = renderInline(content, true, 0);
      const id = `h-${String(key++)}`;
      if (level === 1) {
        blocks.push(
          <h4 className="md-h1" key={id}>
            {children}
          </h4>,
        );
      } else if (level === 2) {
        blocks.push(
          <h5 className="md-h2" key={id}>
            {children}
          </h5>,
        );
      } else {
        blocks.push(
          <h6 className="md-h3" key={id}>
            {children}
          </h6>,
        );
      }
      i += 1;
      continue;
    }

    // Blockquote
    if (QUOTE_RE.test(line)) {
      const quoted: string[] = [];
      while (i < lines.length) {
        const match = QUOTE_RE.exec(lines[i] ?? "");
        if (match === null) break;
        quoted.push(match[1] ?? "");
        i += 1;
      }
      const inner = quoted.join("\n");
      blocks.push(
        <blockquote className="md-quote" key={`q-${String(key++)}`}>
          {depth < MAX_QUOTE_DEPTH ? (
            renderBlocks(inner, depth + 1)
          ) : (
            <p className="md-p">{renderInline(inner, true, 0)}</p>
          )}
        </blockquote>,
      );
      continue;
    }

    // Unordered list
    if (UL_RE.test(line)) {
      const items: string[] = [];
      while (i < lines.length) {
        const match = UL_RE.exec(lines[i] ?? "");
        if (match === null) break;
        items.push(match[1] ?? "");
        i += 1;
      }
      blocks.push(
        <ul className="md-ul" key={`ul-${String(key++)}`}>
          {items.map((item, idx) => (
            <li key={idx}>{renderInline(item, true, 0)}</li>
          ))}
        </ul>,
      );
      continue;
    }

    // Ordered list
    if (OL_RE.test(line)) {
      const items: string[] = [];
      while (i < lines.length) {
        const match = OL_RE.exec(lines[i] ?? "");
        if (match === null) break;
        items.push(match[1] ?? "");
        i += 1;
      }
      blocks.push(
        <ol className="md-ol" key={`ol-${String(key++)}`}>
          {items.map((item, idx) => (
            <li key={idx}>{renderInline(item, true, 0)}</li>
          ))}
        </ol>,
      );
      continue;
    }

    // Paragraph (consecutive plain lines)
    const para: string[] = [line];
    i += 1;
    while (i < lines.length && !isBlockStart(lines[i] ?? "")) {
      para.push(lines[i] ?? "");
      i += 1;
    }
    blocks.push(
      <p className="md-p" key={`p-${String(key++)}`}>
        {para.map((part, idx) => (
          <Fragment key={idx}>
            {idx > 0 ? <br /> : null}
            {renderInline(part, true, 0)}
          </Fragment>
        ))}
      </p>,
    );
  }

  return blocks;
}

/**
 * Pure-React, zero-dependency Markdown renderer. Never injects raw HTML; only `http:` and `https:`
 * links become anchors, always opening safely in a new tab.
 */
export function MarkdownView({ text, className }: { text: string; className?: string }) {
  if (text.trim() === "") return null;
  const classes = className === undefined ? "md" : `md ${className}`;
  return (
    <div className={classes} dir="auto">
      {renderBlocks(text, 0)}
    </div>
  );
}
