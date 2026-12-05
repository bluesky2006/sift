---
name: Sift
description: Review queue for Soularr's FLACs; evidence first, then the decision.
colors:
  signal-violet: "#5b4ce6"
  signal-azure: "#2b6cd4"
  signal-violet-dark: "#8b7cff"
  signal-azure-dark: "#4f9bff"
  master-violet: "#7050e2"
  tape-amber: "#985a08"
  master-violet-dark: "#a58bff"
  tape-amber-dark: "#f0b252"
  good: "#1f9d63"
  warn: "#736a00"
  bad: "#c4303f"
  good-dark: "#45d08e"
  warn-dark: "#e8d84a"
  bad-dark: "#ff6b7a"
  lavender-paper: "#f4f3f8"
  panel: "#ffffff"
  panel-2: "#f8f7fc"
  ink: "#1a1830"
  muted: "#6c6981"
  line: "#e3e1ec"
  night-paper: "#0e0d16"
  night-panel: "#181725"
  night-panel-2: "#1f1e2e"
  night-ink: "#eceaf6"
  night-muted: "#9d99b3"
  night-line: "#2b2a3d"
typography:
  display:
    fontFamily: "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "24px"
    fontWeight: 750
    lineHeight: 1.2
    letterSpacing: "-0.02em"
  headline:
    fontFamily: "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "23px"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.015em"
  title:
    fontFamily: "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "19px"
    fontWeight: 700
    lineHeight: 1.3
    letterSpacing: "-0.015em"
  body:
    fontFamily: "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.45
    fontFeature: "\"cv11\", \"ss01\", \"tnum\""
  body-strong:
    fontFamily: "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "15px"
    fontWeight: 650
    lineHeight: 1.45
  meta:
    fontFamily: "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.45
  label:
    fontFamily: "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "11px"
    fontWeight: 650
    lineHeight: 1.3
    letterSpacing: "0.08em"
  mono:
    fontFamily: "ui-monospace, monospace"
    fontSize: "11px"
    fontWeight: 400
    lineHeight: 1.35
rounded:
  tag: "6px"
  sm: "8px"
  thumb: "10px"
  control: "11px"
  md: "14px"
  lg: "20px"
  pill: "999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "22px"
components:
  button:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "9px 15px"
  button-small:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "4px 9px"
  button-primary:
    backgroundColor: "{colors.signal-violet}"
    textColor: "{colors.panel}"
    rounded: "{rounded.control}"
    padding: "9px 15px"
  button-danger:
    backgroundColor: "{colors.bad}"
    textColor: "{colors.panel}"
    rounded: "{rounded.control}"
    padding: "9px 15px"
  button-ghost:
    textColor: "{colors.signal-violet}"
    rounded: "{rounded.control}"
    padding: "9px 15px"
  queue-tab:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    padding: "6px 12px"
  queue-tab-selected:
    backgroundColor: "{colors.signal-violet}"
    textColor: "{colors.panel}"
    rounded: "{rounded.pill}"
    padding: "6px 12px"
  badge:
    backgroundColor: "{colors.panel-2}"
    textColor: "{colors.muted}"
    rounded: "{rounded.pill}"
    padding: "1px 8px"
  badge-flac:
    textColor: "{colors.master-violet}"
    rounded: "{rounded.pill}"
    padding: "1px 8px"
  badge-mp3:
    textColor: "{colors.tape-amber}"
    rounded: "{rounded.pill}"
    padding: "1px 8px"
  album-row:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "10px"
  input-search:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "9px 12px"
  player:
    rounded: "{rounded.lg}"
    padding: "10px 12px"
  play-button:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    size: "32px"
---

# Design System: Sift

## Overview

**Creative North Star: "The Quiet Console"**

Sift is an instrument for judging recordings. Its surfaces are calm and precise: cool lavender-tinted
paper in light mode, deep violet-black in dark mode, white or near-black panels with hairline borders,
and readings set in tabular figures. The interface should feel like a well-made console. Things stay
quiet until one of them matters, and then that one thing lights up.

Colour carries meaning, never decoration. The violet-to-azure signal marks whatever is live or about
to act: the decision button, the selected queue, the playing track. Master Violet and Tape Amber mark
which recording you are looking at or hearing. Green, amber and red report a check's result. Everything
else is ink, muted grey and line.

Density is moderate: a single centred column, at most 900px wide, that works the same on a phone and at
a desk. Light and dark follow the system setting, and both are first-class.

**Key Characteristics:**
- One centred column (max 900px), equally usable by thumb and keyboard.
- Quiet surfaces, with lift and colour kept for the live element.
- FLAC and MP3 always identifiable by colour as well as by label.
- Tabular figures everywhere, so durations, counts and Hz line up.
- Light and dark modes are complete pairs, not one mode inverted.

## Colors

A cool, low-chroma neutral base, one signal gradient, two format colours and three status colours.

### Primary
- **Signal Violet → Azure** (`signal-violet` → `signal-azure`, 135° gradient; `-dark` pair in dark mode): the live element only. That means the primary decision button, the selected queue tab, the playing track's button, the player's play/pause, a checked switch, "new" and decision badges, focus rings and links.

### Secondary
- **Master Violet** (`master-violet`, `master-violet-dark`): the FLAC side. FLAC badges are tinted with it, and so is the player's FLAC tag.
- **Tape Amber** (`tape-amber`, `tape-amber-dark`): the MP3 side, used the same way.

### Tertiary
- **Good / Warn / Bad** (`good`, `warn`, `bad` and their `-dark` pairs): check results only. A track match, a differing release fact, a damaged file, a failed staged decision. Bad also fills the danger button. Status colours are always used as text, a 10% tint behind it and a 28–35% border, never as a solid block, except on the danger button.

### Neutral
- **Lavender Paper** (`lavender-paper` / `night-paper`): the page. In the top corners, a soft radial wash of the signal colours (14–16%) is the only atmosphere.
- **Panel** (`panel` / `night-panel`): rows, the track table, dialogs, menus and tabs.
- **Panel 2** (`panel-2` / `night-panel-2`): recessed surfaces. Table header, inputs, neutral badges, `kbd`.
- **Ink** (`ink` / `night-ink`): text.
- **Muted** (`muted` / `night-muted`): secondary text, counts, blurbs, table headings.
- **Line** (`line` / `night-line`): every border and divider. Also the empty switch track and the placeholder behind images.

### Text on colour
Every fill carries its text at 4.5:1 or better. In light mode the fills are dark enough for white text, and each status or format colour is dark enough to read as text on its own 10% tint. In dark mode the fills are bright, so text on them (`--accent-text`) is the page's near-black ink, never white.

### Named Rules
**The One Signal Rule.** The violet-to-azure gradient and its glow mark the element that is live or about to act. If two gradients compete in one view, one of them is wrong.

**The Two Sides Rule.** Master Violet always means FLAC and Tape Amber always means MP3. Never use either for anything else, and never swap them. Warn is yellow, kept well clear of Tape Amber, so a warning never reads as an MP3 badge.

## Typography

**Body Font:** Inter, falling back to the system UI font (-apple-system, BlinkMacSystemFont, Segoe UI, Roboto). Inter is not shipped, so most devices show the system font. Treat the system font as the real face.
**Mono Font:** ui-monospace, for file paths and key caps.

**Character:** A single sans family. Hierarchy comes from weight (400, 500, 650, 700, 750) and small size steps, never from a second face. Tabular figures are on globally (`font-variant-numeric: tabular-nums`), with Inter's `cv11`/`ss01` when it is present.

### Hierarchy
- **Display** (750, 24px, −0.02em): History totals. The brand wordmark uses the same weight at 21px.
- **Headline** (700, 23px / 20px on a phone, line-height 1.2): the album title on an album page.
- **Title** (700, 19px): queue headings.
- **Body** (400, 15px, line-height 1.45): everything else. Album rows use it at 650 for the album name.
- **Meta** (400, 13px, muted): reasons, blurbs, status line, release details, track titles at 14px.
- **Label** (650, 11px, 0.06–0.08em, uppercase): the queue name above an album title (in signal violet) and the track-table heading (muted).
- **Mono** (11px, line-height 1.35): file paths under tracks. `kbd` uses 12px.

### Named Rules
**The Aligned Readings Rule.** Durations, counts, Hz and LUFS line up in tabular figures. Never switch them back to proportional figures.

## Layout

A single column, centred, at most 900px wide (`main` pads 12px a side; the header and status line pad 16px). Lists are vertical stacks of album rows 8px apart. The album page is a header (cover, queue label, title, artist, totals), then the diagnosis, decisions, tools, and a three-column track table: MP3 | match | FLAC, with a 22px middle column.

Fixed at the bottom is a **dock**, at most 760px wide and 8px from the edges and the safe area. It holds the player and the selection bar in one stack, so neither hides the other. The body reserves 128px at the bottom for it. The queue tabs are a sticky, horizontally scrolling strip under a frosted band that fades out at its edges.

Breakpoints: **560px** narrows the track table's middle column to 16px, shrinks the cover to 92px and gives close-set controls 40px tap areas. **480px** fits the header links on one line by dropping their icons. Small controls carry an invisible hit area of about 44px.

Spacing is set by hand, not a scale. It clusters at 4 / 8 / 12 / 16 / 22px, with 10px and 14px common inside rows and panels.

## Elevation & Depth

Lift is soft and low: two ambient shadows, plus a coloured glow reserved for the signal. Rows, tables, tiles and inputs sit on the resting shadow. Menus, the player, the selection bar, toasts and the sign-in card use the lifted shadow. Glass (panel at 78–88% with an 12–18px backdrop blur) is used only for things that float over content: the dock, toasts, the sticky tab strip and dialog backdrops. In dark mode the shadows deepen to plain black.

### Shadow Vocabulary
- **Resting** (`0 1px 2px rgba(26,24,48,.05), 0 4px 14px rgba(26,24,48,.06)`): rows, the track table, tiles, release details.
- **Lifted** (`0 2px 4px rgba(26,24,48,.06), 0 12px 28px rgba(26,24,48,.12)`): menus, player, toasts, a row on hover.
- **Signal glow** (`0 4px 16px` signal violet at 35%): only on gradient-filled elements.
- **Dialog** (`0 24px 60px rgba(0,0,0,.35)`): dialogs only.

### Named Rules
**The Float-Means-Glass Rule.** Only elements that float over scrolling content get backdrop blur. Panels in the flow are opaque.

## Shapes

Gently rounded, never sharp and never blobby. Six radii, each tied to a size of thing: 6px for the player's tiny FLAC/MP3 tags, 8px for spectrograms, side covers and the brand mark, 10px for thumbnails, 11px for every control (buttons, inputs, selects), 14px for rows, panels and the cover, and 20px for the floating surfaces (player, selection bar, dialogs, sign-in card). Pills (999px) are for tabs, badges and status chips. Circles are for play, skip and the ⋯ menu. Borders are always 1px `line`. The diagnosis box alone adds a 3px signal-violet left edge.

## Components

### Buttons
Restrained by default. The colour belongs to the decision.
- **Shape:** gently rounded (11px), 1px line border, 9px × 15px padding, weight 500. Small buttons are 4px × 9px at 13px.
- **Default:** panel background, ink text, a hairline shadow. On hover only the border tints toward violet (40%). On press the button scales to 0.97.
- **Primary:** signal gradient with white text and the signal glow. On hover, brightness rises 8%.
- **Danger:** the bad colour fading toward orange, with a matching glow. Only for the bin's destructive confirmations.
- **Ghost:** transparent, violet text. On hover, a 10% violet wash. Used for the header links and menu items.
- **Disabled:** 40% opacity.

### Queue tabs and status chips
- **Queue tab:** pill, panel background, 13px/500, with the count after the name. The selected tab takes the signal gradient and glow, and its count drops to 85% opacity.
- **Status chip** (header): a smaller pill (12px, muted, bold count). A **fresh** chip takes the signal gradient.

### Badges
Pills at 11px/500, 1px × 8px. Neutral badges are panel-2 with muted text. A semantic badge (FLAC, MP3, warn, bad) is that colour as text, a 10% tint behind it and a 28–35% border. Decision and new badges take the signal gradient.

### Album rows
- **Corner Style:** 14px. **Background:** panel. **Border:** 1px line. **Shadow:** resting.
- A 56px thumbnail (10px radius), then the title (650, ellipsised), the reason (13px muted) and badges.
- A linked row lifts 1px on hover to the lifted shadow, and its border tints violet (35%).
- A missing cover shows a soft violet-to-azure tint with a ♪.

### Track table
The core comparison. The MP3 column, a 22px match column, then the FLAC column, with a panel-2 uppercase header. The match mark is bold: good for the same recording, warn for a different one. Rows tint 4% violet on hover. Spectrograms sit in the same three columns on black, 8px radius.

### Inputs / Fields
- **Style:** 11px radius, 1px line, 9px × 12px. Search and select sit on panel with the resting shadow; password and dialog selects sit on panel-2.
- **Focus:** the border turns signal violet, with a 3px violet ring at 22%. Elsewhere, focus is a 2px violet outline offset 2px.
- **Select:** the native arrow is replaced by a 16px chevron icon, with light and dark versions.
- **Switch:** a 38 × 22 track in line colour, turning to the signal gradient when on, with a white 18px knob.

### Navigation
The header is the brand (icon plus 21px/750 wordmark), then ghost links and a circular ⋯ menu in the signal gradient that rotates 90° when open. Under it is the muted status line with chips. On a phone (≤480px) the links lose their icons so all of them fit on one line.

### Player (signature)
A frosted glass bar docked at the bottom (20px radius, lifted shadow). It has a 44px gradient play/pause, 34px skip circles, the track label with a solid **FLAC** or **MP3** tag (Master Violet / Tape Amber, white 10px/750 text), and a progress slider. While a track buffers, its glyph is replaced by a turning ring. This is where the two sides meet, and it is the one place the format colours are solid.

## Do's and Don'ts

### Do:
- **Do** keep the signal gradient for the one live or acting element in a view: the primary decision, the selected tab, the playing track.
- **Do** mark every FLAC/MP3 distinction with Master Violet / Tape Amber and a text label, never colour alone.
- **Do** report check results as tinted text plus a border (10% fill, 28–35% border), keeping solid fills for the danger button.
- **Do** design every new screen in both light and dark, using the existing variable pairs.
- **Do** give every small control a hit area of about 44px, and make sure it works the same by tap and by key.
- **Do** honour `prefers-reduced-motion`: animations off, with spinners slowed rather than removed.

### Don't:
- **Don't** add a second accent hue or a second font family.
- **Don't** put glass or backdrop blur on panels that scroll with the content.
- **Don't** use colour as decoration. Every coloured thing either acts, identifies a side, or reports a result. (The always-glowing ⋯ button and brand-icon glow are older exceptions to this.)
- **Don't** show proportional figures in durations, counts or measurements.
- **Don't** add motion beyond short state feedback: about 0.12–0.35s eases, a 1px lift and a 0.97 press.
