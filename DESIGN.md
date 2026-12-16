---
name: Sift
description: Review queue for Soularr's FLACs; each album is a pass, each queue a board.
colors:
  ground: "#eef0f3"
  panel: "#ffffff"
  panel-2: "#f6f7f9"
  ink: "#15171a"
  muted: "#5f6670"
  line: "#d5d9de"
  alert: "#e5482a"
  alert-text: "#b3301a"
  good: "#1a7346"
  flac-teal: "#0f6b73"
  mp3-slate: "#56606c"
  night-ground: "#0f1114"
  night-panel: "#181b1f"
  night-panel-2: "#20242a"
  night-ink: "#e9ebee"
  night-muted: "#9aa1ab"
  night-line: "#2c3137"
  night-alert: "#ff6a4d"
  night-alert-text: "#ff8a70"
  night-good: "#4cc38a"
  night-flac-teal: "#3fb8c0"
  night-mp3-slate: "#9aa5b1"
typography:
  brand:
    fontFamily: "Public Sans, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "21px"
    fontWeight: 750
    letterSpacing: "-0.02em"
  headline:
    fontFamily: "Public Sans, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "22px"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.015em"
  title:
    fontFamily: "Public Sans, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "19px"
    fontWeight: 700
    letterSpacing: "-0.015em"
  body:
    fontFamily: "Public Sans, -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.45
    fontFeature: "tnum"
  label:
    fontFamily: "JetBrains Mono, ui-monospace, monospace"
    fontSize: "11px"
    fontWeight: 500
    lineHeight: 1.4
    letterSpacing: "0.08em"
  figure:
    fontFamily: "JetBrains Mono, ui-monospace, monospace"
    fontSize: "13px"
    fontWeight: 600
    fontFeature: "tnum"
rounded:
  badge: "4px"
  tab: "6px"
  control: "8px"
  panel: "10px"
  round: "50%"
spacing:
  xs: "4px"
  sm: "6px"
  md: "8px"
  lg: "10px"
  xl: "14px"
components:
  button:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "9px 15px"
  button-hover:
    backgroundColor: "{colors.panel-2}"
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.panel}"
    rounded: "{rounded.control}"
    padding: "9px 15px"
  button-danger:
    backgroundColor: "{colors.alert-text}"
    textColor: "{colors.panel}"
    rounded: "{rounded.control}"
  decision-button:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    height: "48px"
  tab:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    typography: "{typography.label}"
    rounded: "{rounded.tab}"
    padding: "7px 11px"
  tab-selected:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.panel}"
  bandhead:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.panel}"
    typography: "{typography.label}"
    padding: "7px 12px"
  badge-flac:
    textColor: "{colors.flac-teal}"
    rounded: "{rounded.badge}"
    padding: "0 6px"
  badge-mp3:
    textColor: "{colors.mp3-slate}"
    rounded: "{rounded.badge}"
    padding: "0 6px"
---

# Design System: Sift

## Overview

**Creative North Star: "The Pass and the Board"**

Every album is a boarding pass from the copy Simon already has to the copy he might keep, and every queue is a departures board ranked by arrival. The pass is printed matter: a white panel on a light grey ground, segments split by dashed perforations, round ticket notches where the tear line meets the edge, small uppercase mono captions over plain figures. The board is ruled: an ink header band, hairline rows, fixed columns, mono numbers that line up.

The system is flat and literal. Depth comes from the ground/panel contrast and hairlines, never from shadow, glow, blur or gradient. One alert colour carries everything that needs attention (a sharp cut, a new row, a verdict that says listen first); the two formats have their own fixed colours, FLAC teal and MP3 slate. Everything else is ink, grey and white. Dark mode is the night board: ink ground, slate panels, the same alert, brighter.

Density is a working tool's: 15px body, 4 to 14px rhythm, a full-width decision bar fixed to the bottom on every screen size.

**Key Characteristics:**
- The pass header: album with a short line of formats, size and arrival dates, then the evidence as segments behind dashed perforations (MATCH, CUT, SOURCE), then a tinted VERDICT led by the measurement.
- The track board: fixed columns (no. | track and length | ends at, with a cut bar of what is missing against Sift's line | LUFS).
- Ruled boards with an ink header band; a new row stays lit in the alert colour until seen.
- Mono only for labels and figures; Public Sans for everything that is read.
- Flat: hairlines and tonal ground, no gradients, glow, blur or floating cards.

## Colors

Ink on grey and white, one alert, two format colours.

### Primary
- **Ink** (ink / night-ink): the "accent" of this world. Text, outlined button borders, the filled primary button, the selected tab, the board's header band, Sift's dashed line on the cut bar, focus rings. In dark mode it inverts to near-white and fills read as light-on-dark.

### Secondary
- **Departure Alert** (alert / night-alert): bars and marks only. The missing band of a sharp cut, the legend key, a lit row's border and 6% tint, the verdict segment's 7% tint, the selection highlight. Never used for text.
- **Alert Text** (alert-text / night-alert-text): the alert as text and as a fill behind white text. Verdict headline and label, sharp-cut figures, "low" readings, the danger button, NEW badges, the fresh status pill. `--warn` is the same value; there is no separate yellow.

### Tertiary
- **FLAC Teal** (flac-teal / night-flac-teal): the FLAC side everywhere: FLAC badges and side tags. Nothing else is teal; a gentle fade is drawn hatched grey, not teal.
- **MP3 Slate** (mp3-slate / night-mp3-slate): the MP3 side: MP3 badges and side tags.
- **Matched Green** (good / night-good): a confirmed pair (the match mark between MP3 and FLAC) and the staged note's tint. Rare.

### Neutral
- **Terminal Grey** (ground / night-ground): page ground, and the fill of the ticket notches so they read as holes.
- **Pass White** (panel / night-panel): every pass, board, dialog, top bar and bottom bar.
- **Stub Grey** (panel-2 / night-panel-2): table header row, button hover, empty cut-bar track, empty covers.
- **Caption Grey** (muted / night-muted): segment labels, secondary figures, blurbs, track lengths.
- **Hairline** (line / night-line): all borders, perforations and row rules.

### Named Rules
**The One Alert Rule.** There is one attention colour. Bars and marks use `alert`; text in that colour, and fills behind white text, use `alert-text`. A second warning hue is not added.

**The Two Sides Rule.** FLAC is always teal and MP3 always slate, in badges, tags, bars and the pass. Neither colour is reused for anything else.

## Typography

**Body Font:** Public Sans (self-hosted, variable 400 to 700, with system sans fallbacks)
**Label/Mono Font:** JetBrains Mono (self-hosted, 400 to 600, with ui-monospace fallback)

**Character:** A plain civic sans for anything read as words, and a ticket-printer mono for captions and numbers. Tabular figures are on for the whole page.

### Hierarchy
- **Brand** (750, 21px; 18px on a phone, -0.02em): the Sift wordmark beside the icon in the top-left corner; the way back (All albums) follows it after a hairline.
- **Headline** (700, 22px; 19px on a phone, line-height 1.2, balanced): the album title on the pass.
- **Title** (700, 19px): a queue's heading on the list; board headings (16px) on the album page.
- **Body** (400, 15px, 1.45): everything read. Row titles at 650, reasons and blurbs at 13px in Caption Grey. The verdict headline is 17px/650 in Alert Text.
- **Label** (mono 500, 11px, 0.08em, uppercase): segment captions (MATCH, CUT, SOURCE, VERDICT), board header bands, table column heads. Queue tabs use the same voice at 12px, 0.04em.
- **Figure** (mono, 11 to 17px, 500 to 700): every measurement and count. Cut-off kHz (13px/600), LUFS, track lengths (11.5px), format lines, dates on the pass (15px/600), tile totals (22px/600), counts beside headings.

### Named Rules
**The Mono Is Data Rule.** JetBrains Mono appears only on labels and figures. Sentences, titles and buttons are Public Sans.

## Layout

A single centred column, 900px max, with 12px side padding. The top bar and the bottom bar run the full window width behind it (the bottom bar's content aligns to the same column via a computed gutter). Lists are boards: one panel, rows ruled inside it. The album page reads top to bottom: pager, pass, board heading with its legend, track board, then release details and history below the evidence.

Spacing steps are small and frequent: 4, 6, 8, 10, 12, 14px, with 22px between queues. Breakpoints: at 720px and up the pass turns sideways (album left, segments right, the perforation running down between them, the verdict across the bottom); under 560px the track board narrows, spectrograms stack one per row, and decision buttons drop their hints; under 480px the top bar's links lose their icons to stay on one line. The decision bar is always one row: on a phone at most three decisions and a More button (Put in the bin and Looks fine open as a second row), long labels wrapping to two lines rather than clipping; wider screens show every decision. Under 560px the two-sided track board keeps only length and where the sound ends in each half. Small controls carry an invisible hit area so each is about 44px to a finger.

## Elevation & Depth

Flat. Panels sit on the grey ground with a 1px hairline and no shadow (`--shadow: none`). Hierarchy comes from ground versus panel, the ink header band, and the alert tint.

One shadow exists, for things that genuinely sit above the page: dialogs, the menu popover, the toast, the sign-in card and the bottom bars (player, selection, decisions).

### Shadow Vocabulary
- **Overlay lift** (`0 10px 30px rgba(21,23,26,.14)`; dark `rgba(0,0,0,.5)`): overlays and fixed bars only.

### Named Rules
**The Paper Rule.** Panels in the page flow are paper on a counter: hairline, no shadow. Only overlays lift.

## Shapes

Gently rounded rectangles: panels 10px, controls and inputs 8px, tabs 6px, cover thumbnails 6px, badges 4px, the cut bar 1px. Circles for play and transport buttons. The signature forms are the dashed 1px perforation between pass segments (and between history tiles), the 14px ticket notches punched where a perforation meets the pass edge, and the dashed vertical tick of Sift's line on each cut bar. The cut bar draws what a track is missing: grey for the sound it has, then the band from its cut to the top, solid alert for a sharp cut, hatched grey for a gentle fade, almost nothing for a full track, so the lowest cut is the biggest mark.

## Components

### Buttons
- **Shape:** gently rounded (8px), 1.5px ink outline on Pass White, 500 weight, 9px 15px.
- **Primary:** filled ink with Pass White text, no border (inverts in dark mode).
- **Danger:** filled Alert Text with white text, for emptying the bin.
- **Ghost:** transparent, used for the top bar's links and the menu.
- **Hover / Press:** hover fills Stub Grey (primary brightens 8%); press scales to 0.97; focus is a 2px ink outline, 2px offset.

### Decision Bar (signature)
Fixed full-width at the bottom, flat Pass White with a hairline top border. One row of ink-outlined text buttons (Keep FLAC, Get a better FLAC, Put in the bin), 48px tall, 600 weight, no icons.

### The Pass (signature)
A Pass White panel (10px) with the cover (104px; 80px on a phone), title, artist and a short mono line of formats (MP3 → FLAC), size and arrival dates; then the evidence as segments behind a dashed perforation with two ticket notches: MATCH (tracks matching the MP3, e.g. 8/8), CUT (where the sound stops, with how many tracks cut sharp), SOURCE (the Soulseek user and their record). A segment carrying bad news turns Alert Text. The queue's name rides in the pager above. The VERDICT segment closes the pass, tinted 7% alert when the album needs a careful look; its headline is the measurement ("6 of 8 tracks cut sharp at 16.0 kHz, level with the MP3") and no reason repeats it.

### Track Board (signature)
A ruled panel with a Stub Grey header row of mono column labels. Rows: round play button, mono track number, title over mono length, "ends at" (kind word, kHz figure, and the cut bar of what is missing on a 12 to 22 kHz scale crossed by Sift's dashed line), LUFS. A legend above names the three marks: sharp cut, gentle fade, Sift's line. With an MP3 present it becomes MP3 | match | FLAC, the match mark green when the pair agrees.

### Boards / Lists
A Pass White panel with an ink header band (mono labels, count right-aligned; in dark mode a tone above the slate panels, #262b31 with #d5d9de labels, so it still reads) and hairline-ruled rows: 56px cover, title, reason, then badges. Recently added is one such board per week, the band naming the week by its Monday; its titles wrap to two lines rather than end in an ellipsis, and a square with no cover reads "No artwork" in small muted mono, or, when it is a link to that album's Edit artwork, a single "Tap to fix" in accent sans (its label for screen readers still says No artwork) with a dashed accent border. Each row ends in a small Play button, its "Roon doesn't have this album." line in bad red under the reason, and the "Play in" zone picker sits right of the heading. A lit row has an inset 1.5px alert border and a 6% alert tint until it has been seen.

### Chips
- **Badges:** 11px, 4px radius, a 10% tint of their colour with a 28 to 35% border. FLAC and MP3 badges are mono. NEW is a solid Alert Text fill.
- **Status pills:** small Pass White pills with mono counts; one turns solid alert when new albums arrived.
- **Queue tabs:** mono uppercase tabs in a sticky strip on the ground; selected is filled ink.

### Inputs / Fields
Pass White fields, 1px hairline, 8px radius, 9px 12px. Focus moves the border to ink with a 3px 22% ink ring. Selects draw their own chevron.

### Spectrograms
Black-ground plots stretched to their box (8:3; 5:2 on a phone), with faint dashed kHz ticks, Sift's line as a dashed pale-yellow rule (chosen for legibility on black; plot-only), and a solid white line where the sound stops. Mark labels sit on dark translucent chips.

## Do's and Don'ts

### Do:
- **Do** split pass segments with a 1px dashed hairline and punch ticket notches where the perforation meets the edge.
- **Do** use the alert colour for bars and marks and Alert Text for alert-coloured words and fills; nothing else gets a warning hue.
- **Do** keep FLAC teal and MP3 slate on every surface that names a format.
- **Do** set every figure and caption in JetBrains Mono with tabular numbers, and every sentence in Public Sans.
- **Do** head boards with an ink band and rule their rows with hairlines.
- **Do** keep the decision bar flat, full width and one row.
- **Do** keep the brand icon (`public/icon.svg`, with its PNGs rendered from it): a white funnel on ink with an alert-orange line across its mouth, Sift's line. It holds the top-left corner of the bar.

### Don't:
- **Don't** use gradients, glow, glass or blur on any surface.
- **Don't** shadow panels in the page flow; the overlay lift is for overlays and fixed bars only.
- **Don't** add a second warning colour (yellow, amber) to the interface; `--warn` is the alert. The spectrogram's pale-yellow line lives only on the black plot.
- **Don't** set sentences, titles or buttons in mono.
