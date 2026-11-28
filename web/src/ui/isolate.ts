/** First strong isolate and pop directional isolate, built from their code points. */
const FSI = String.fromCodePoint(0x2068);
const PDI = String.fromCodePoint(0x2069);

/**
 * A name that comes from the server, wrapped so that its own direction controls cannot reorder the
 * text around it. For text that is built as a string (a notice); in markup use `<bdi>`.
 */
export function isolate(name: string): string {
  return `${FSI}${name}${PDI}`;
}
