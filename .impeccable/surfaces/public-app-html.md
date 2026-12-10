---
version: 1
slug: "public-app-html"
primary_target: "public/app.html"
related_targets: ["public/style.css","public/app.js"]
---

# Surface brief: Sift app (queue list, album page, and the pages around them)

Scope: the whole signed-in app (`public/app.html`, `app.js`, `style.css`), plus the sign-in page.
Mode: Operate. Audience and job: Simon alone, on phone and desk equally, judging whether each
downloaded FLAC is a genuine replacement and staging a decision. Constraints confirmed 5 Dec 2026:
keep light and dark, one column, cover art up front; must not feel gimmicky, plain, dark/moody or
technical. Features, wording, buttons, staging and Undo stay exactly as they are.

## Direction contract

THESIS: Each album is a pass from the copy Simon has to the copy he might keep; the queue is a
board ranked by arrival where a changed row stays lit until seen. Refuses the SaaS default of
gradient pills, glow, glass and soft floating cards.

OWN-WORLD: Light grey ground, white pass panels, near-black ink, mid-grey uppercase mono labels,
dashed perforation rules between segments, one alert orange-red reserved for what needs attention
(sharp cuts, new or changed rows, the verdict segment), FLAC in deep teal, MP3 in slate. Public
Sans for text, JetBrains Mono for labels and every figure, tabular. Flat: hairline borders, no
gradients, no glow, no blur. Dark mode is the matte-panel night board: ink ground, slate panels,
the same alert.

STORY: Simon opens an album, reads the pass (from what, to what, which gate, when it arrived, the
verdict), scans the board of tracks for sharp cuts against Sift's 20.5 kHz line, listens if
unsure, then stages Keep FLAC, Get a better FLAC or Put in the bin from the bottom bar, and
approves later from Staged.

FIRST VIEWPORT: Album page on a phone: top bar (All albums, Sift, menu), pager row; the pass card
(cover, title, artist; FROM → TO segment; QUEUE; ARRIVED; tinted VERDICT segment); the track board
with fixed columns (no. | track and length | ends at, with a small cut-off bar against Sift's
line | LUFS); the decision bar fixed at the bottom, one row. On the list: the board of albums with
mono figures, a lit row for anything new.

FORM: challenger world vernacular-ephemera-boarding-pass-and-gate-board, chosen by Simon over the
assigned crate-divider direction (assigned #5 of the grounded list) and the lab-report pick;
seed:2089b226694e7b18. Signature move: the segmented pass header, with the board's lit-until-seen
change state.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
