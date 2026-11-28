import { expect, test } from "vitest";
import { textProblem } from "./text";

const bad: [string, string][] = [
  ["U+0000", "a\u0000b"],
  ["a tab", "a\tb"],
  ["a line feed", "a\nb"],
  ["U+007F", "a\u007Fb"],
  ["U+0085", "a\u0085b"],
  ["U+009F", "a\u009Fb"],
  ["U+2028", "a b"],
  ["U+2029", "a b"],
  ["a lone high surrogate", "a\uD83Db"],
  ["a lone low surrogate", "a\uDC69b"],
];

test.each(bad)("flags %s", (_name, value) => {
  expect(textProblem(value)).toBeTypeOf("string");
});

test("accepts accents, emoji and a zero-width joiner", () => {
  expect(textProblem("Café déjà vu 👩‍💻")).toBeUndefined();
});

test("accepts plain text with spaces", () => {
  expect(textProblem("Fix the login page")).toBeUndefined();
});
