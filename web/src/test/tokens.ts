/** A token of the right form, made up at run time for a test. */
export function madeUpToken(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  return `kaban_${Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("")}`;
}
