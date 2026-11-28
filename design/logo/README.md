# Kaban logo

The approved logo, as of 2026-11-27: a bold dark K on a yellow sticky note with a folded corner, tilted 5 degrees. It comes in two versions, on a white tile (light) and on a black tile (dark).

![The mark](mark.svg)

## Palette

| Role | Hex |
| --- | --- |
| Note | `#F7CD3E` |
| Note rim | `#CF9E14` |
| Fold | `#D9A617` |
| Ink (the K, and the dark tile) | `#1B1E24` |
| Light tile | `#FFFFFF` |
| Light tile edge | `#DDD9D0` |

The note has a thin darker rim, so its outline holds on white; at 16 px the dark K carries the icon. The light tile has a hairline warm-grey edge so it stays visible on a white page or a light dock.

## Files

`-light` means the white tile, `-dark` the black tile.

| File | What it is |
| --- | --- |
| [mark.svg](mark.svg) | The mark alone, on a transparent background |
| [favicon.svg](favicon.svg), [png/favicon-32.png](png/favicon-32.png) | The browser tab icon: the transparent mark |
| [mono.svg](mono.svg) | Single colour; uses `currentColor`, so it takes the surrounding text colour when inlined |
| [app-icon-light.svg](app-icon-light.svg), [app-icon-dark.svg](app-icon-dark.svg) | The app tile in each version |
| [touch-icon-light.svg](touch-icon-light.svg), [touch-icon-dark.svg](touch-icon-dark.svg) | Full-bleed touch icons (the device rounds the corners) |
| `png/apple-touch-icon-180-{light,dark}.png`, `png/icon-192-{light,dark}.png`, `png/icon-512-{light,dark}.png` | PNG renderings for touch and web app icons |
| [Kaban-light.icns](Kaban-light.icns), [Kaban-dark.icns](Kaban-dark.icns) | macOS icon files, 16 to 1024 px, for builds that do not use Icon Composer |
| `icon-composer/1-note.svg`, `2-fold.svg`, `3-k.svg` | Foreground layers for a macOS Icon Composer file, back to front, with no background |

Each PNG was rendered from its SVG at that exact size.

## Which version where

- **Browser tab:** `favicon.svg` (with `png/favicon-32.png` as a fallback), the transparent mark. It works on light and dark tab strips without a tile.
- **Web app icon** (touch icon, web manifest): the dark version, which gives the yellow note the most contrast and has no white-on-white edge to lose.
- **macOS app:** both versions, through one Icon Composer file built from the `icon-composer/` layers, with the background set to `#FFFFFF` for the default appearance and `#1B1E24` for dark, so the system picks the one matching the user's setting. If a build can take only one `.icns`, use `Kaban-dark.icns`.
- **Inside the web app's top bar:** `mark.svg`.
