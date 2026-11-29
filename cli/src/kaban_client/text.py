"""The characters that are never shown raw, in one place.

The command line writes them as escapes in its text output (`kaban_cli.output`)
and the MCP program writes them as JSON escapes on its protocol channel
(`kaban_mcp.results`), so both use this one set.
"""

# What could rewrite a terminal or the order of text: control characters, and
# the direction embeddings, overrides and isolates.
_CODES = set(range(0x20)) | set(range(0x7F, 0xA0))
_CODES |= set(range(0x202A, 0x202F)) | set(range(0x2066, 0x206A))
# Direction marks (LRM, RLM, ALM) reorder a line; the line and paragraph
# separators can pass for a line break and fake a `name: value` line.
_CODES |= {0x200E, 0x200F, 0x061C, 0x2028, 0x2029}
# Invisible characters (zero-width space, non-joiner and joiner, word joiner,
# the invisible operators, the byte order mark) cannot break a line but can
# hide text from a person reading it.
_CODES |= {0x200B, 0x200C, 0x200D, 0xFEFF} | set(range(0x2060, 0x2065))

ESCAPED: frozenset[int] = frozenset(_CODES)
"""Code points of the characters that are written as `\\uXXXX` escapes."""
