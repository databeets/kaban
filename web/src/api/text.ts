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
