import { describe, expect, test } from "vitest";
import { bodyProblem, dutyNameProblem, textProblem, titleProblem } from "./text";

const bad: [string, string][] = [
  ["U+0000", "a\u0000b"],
  ["a tab", "a\tb"],
  ["a line feed", "a\nb"],
  ["U+007F", "a\u007Fb"],
  ["U+0085", "a\u0085b"],
  ["U+009F", "a\u009Fb"],
  ["U+2028", "a\u2028b"],
  ["U+2029", "a\u2029b"],
  ["a lone high surrogate", "a\uD83Db"],
  ["a lone low surrogate", "a\uDC69b"],
];

test.each(bad)("flags %s", (_name, value) => {
  expect(textProblem(value)).toBeTypeOf("string");
});

test("accepts accents, emoji and a zero-width joiner", () => {
  expect(textProblem("Café déjà vu 👩\u200d💻")).toBeUndefined();
});

test("accepts plain text with spaces", () => {
  expect(textProblem("Fix the login page")).toBeUndefined();
});

test("a title that is blank is required, and a tab is a control character", () => {
  expect(titleProblem("   ")).toBe("A title is required.");
  expect(titleProblem("")).toBe("A title is required.");
  expect(titleProblem("\t")).toBe(
    "Contains a control character or a line break, which cannot be sent.",
  );
  expect(titleProblem("Pick a store")).toBeUndefined();
});

test("a duty name is needed and holds no whitespace", () => {
  expect(dutyNameProblem("")).toBe("A duty needs a name.");
  expect(dutyNameProblem("  ")).toBe("A duty needs a name.");
  expect(dutyNameProblem("night check")).toBe("A duty name cannot contain spaces.");
  expect(dutyNameProblem("a\u00a0b")).toBe("A duty name cannot contain spaces.");
  expect(dutyNameProblem("a\u0007")).toBe(
    "Contains a control character or a line break, which cannot be sent.",
  );
  expect(dutyNameProblem(" triage ")).toBeUndefined();
});

describe("the text of a card", () => {
  test("allows tabs, line feeds, carriage returns and the line separators", () => {
    expect(bodyProblem("a\tb\nc\r\nd\u2028e")).toBeUndefined();
    expect(bodyProblem("")).toBeUndefined();
  });

  test.each([
    ["U+0000", "a\u0000b"],
    ["U+0007", "Ring\u0007"],
    ["U+007F", "a\u007Fb"],
    ["U+0085", "a\u0085b"],
    ["U+009F", "a\u009Fb"],
  ])("refuses %s as a control character", (_name, value) => {
    expect(bodyProblem(value)).toBe("Contains a control character, which cannot be sent.");
  });

  test("refuses an unpaired surrogate as a broken character", () => {
    expect(bodyProblem("a\uD83Db")).toBe("Contains a broken character, which cannot be sent.");
  });

  test("accepts accents, emoji and a zero-width joiner", () => {
    expect(bodyProblem("Café déjà vu 👩\u200d💻")).toBeUndefined();
  });
});
