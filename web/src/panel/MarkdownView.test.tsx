import { render, screen, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { MarkdownView, safeHttpUrl } from "./MarkdownView";

describe("safeHttpUrl", () => {
  test("accepts http and https URLs", () => {
    expect(safeHttpUrl("https://example.com/path?a=1#h")).toBe("https://example.com/path?a=1#h");
    expect(safeHttpUrl("  http://localhost:8000/docs  ")).toBe("http://localhost:8000/docs");
  });

  test.each([
    "",
    "   ",
    "chat",
    "javascript:alert(1)",
    "JAVASCRIPT:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "vbscript:msgbox(1)",
    "file:///etc/passwd",
    "//example.com/protocol-relative",
    "/relative/path",
    "https://example.com/bad\u0007char",
  ])("rejects %j", (raw) => {
    expect(safeHttpUrl(raw)).toBeNull();
  });
});

describe("MarkdownView", () => {
  test("renders headings, paragraphs, inline emphasis, code, lists, blockquotes and fences", () => {
    const markdown = [
      "# Heading One",
      "## Heading Two",
      "### Heading Three",
      "",
      "A **bold**, *italic*, and `inline_code` line.",
      "",
      "- Bullet one",
      "* Bullet two",
      "",
      "1. First step",
      "2. Second step",
      "",
      "> Quoted note with **emphasis**",
      "",
      "```ts",
      "const x = 1 < 2;",
      "```",
    ].join("\n");

    const { container } = render(<MarkdownView text={markdown} />);
    expect(screen.getByRole("heading", { name: "Heading One" }).tagName).toBe("H4");
    expect(screen.getByRole("heading", { name: "Heading Two" }).tagName).toBe("H5");
    expect(screen.getByRole("heading", { name: "Heading Three" }).tagName).toBe("H6");

    expect(container.querySelector("strong")?.textContent).toBe("bold");
    expect(container.querySelector("em")?.textContent).toBe("italic");
    expect(container.querySelector("code.md-code")?.textContent).toBe("inline_code");

    const ul = container.querySelector("ul.md-ul") as HTMLElement;
    expect(
      within(ul)
        .getAllByRole("listitem")
        .map((el) => el.textContent),
    ).toEqual(["Bullet one", "Bullet two"]);

    const ol = container.querySelector("ol.md-ol") as HTMLElement;
    expect(
      within(ol)
        .getAllByRole("listitem")
        .map((el) => el.textContent),
    ).toEqual(["First step", "Second step"]);

    const quote = container.querySelector("blockquote.md-quote") as HTMLElement;
    expect(quote.textContent).toContain("Quoted note with emphasis");
    expect(quote.querySelector("strong")?.textContent).toBe("emphasis");

    const pre = container.querySelector("pre.md-pre code") as HTMLElement;
    expect(pre.textContent).toBe("const x = 1 < 2;");
  });

  test("renders http(s) markdown links and autolinks with target=_blank and rel=noopener noreferrer", () => {
    const markdown = "See [Docs](https://example.com/guide) and visit http://example.org/status.";
    render(<MarkdownView text={markdown} />);
    const links = screen.getAllByRole("link");
    expect(links).toHaveLength(2);
    expect(links[0]?.textContent).toBe("Docs");
    expect(links[0]?.getAttribute("href")).toBe("https://example.com/guide");
    expect(links[0]?.getAttribute("target")).toBe("_blank");
    expect(links[0]?.getAttribute("rel")).toBe("noopener noreferrer");

    expect(links[1]?.textContent).toBe("http://example.org/status");
    expect(links[1]?.getAttribute("href")).toBe("http://example.org/status");
    expect(links[1]?.getAttribute("target")).toBe("_blank");
    expect(links[1]?.getAttribute("rel")).toBe("noopener noreferrer");
  });

  test("rejects javascript:, data:, and vbscript: links and never injects raw HTML", () => {
    const payload = [
      "[js](javascript:alert(1))",
      "[JS](JAVASCRIPT:alert(2))",
      "[data](data:text/html,<script>alert(3)</script>)",
      "[vb](vbscript:msgbox(4))",
      '<img src="/evil.png" onerror="alert(5)">',
      "<script>window.pwned = true</script>",
    ].join("\n\n");

    const { container } = render(<MarkdownView text={payload} />);
    expect(container.querySelectorAll("a")).toHaveLength(0);
    expect(container.querySelectorAll("img")).toHaveLength(0);
    expect(container.querySelectorAll("script")).toHaveLength(0);
    expect(container.textContent).toContain("js");
    expect(container.textContent).toContain("data");
    expect(container.textContent).toContain('<img src="/evil.png" onerror="alert(5)">');
  });
});
