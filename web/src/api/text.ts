// Mirrors the server's rules for single-line text, so a message shows at the field instead of a 400.

function isForbidden(code: number): boolean {
  return code <= 0x1f || (code >= 0x7f && code <= 0x9f) || code === 0x2028 || code === 0x2029;
}

/** Returns why the text cannot be sent, or undefined when it is fine. */
export function textProblem(value: string): string | undefined {
  for (let index = 0; index < value.length; index += 1) {
    if (isForbidden(value.charCodeAt(index))) {
      return "Contains a control character or a line break, which cannot be sent.";
    }
  }
  if (!value.isWellFormed()) {
    return "Contains a broken character, which cannot be sent.";
  }
  return undefined;
}

/** Returns why a title cannot be sent, or undefined when it is fine. */
export function titleProblem(value: string): string | undefined {
  const problem = textProblem(value);
  if (problem !== undefined) return problem;
  return value.trim() === "" ? "A title is required." : undefined;
}

/** Returns why a duty name cannot be sent, or undefined when it is fine. */
export function dutyNameProblem(value: string): string | undefined {
  const problem = textProblem(value);
  if (problem !== undefined) return problem;
  const name = value.trim();
  if (name === "") return "A duty needs a name.";
  if (/\s/u.test(name)) return "A duty name cannot contain spaces.";
  return undefined;
}

/**
 * Returns why a card's text cannot be sent, or undefined when it is fine. Tabs and line breaks are
 * allowed; the other control characters are not.
 */
export function bodyProblem(value: string): string | undefined {
  for (let index = 0; index < value.length; index += 1) {
    const code = value.charCodeAt(index);
    const control = code <= 0x1f || (code >= 0x7f && code <= 0x9f);
    if (control && code !== 0x09 && code !== 0x0a && code !== 0x0d) {
      return "Contains a control character, which cannot be sent.";
    }
  }
  if (!value.isWellFormed()) {
    return "Contains a broken character, which cannot be sent.";
  }
  return undefined;
}
