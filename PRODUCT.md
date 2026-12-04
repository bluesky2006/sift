# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

One user: Simon, the owner of the music library on roon. Nobody else reviews or approves
albums; the password only keeps the app safe on the tailnet.

He uses it on his phone (installed to the home screen, over Tailscale) and at a desktop
about equally: the phone for quick decisions, the desktop for longer listening and
side-by-side comparison with the keyboard shortcuts.

## Product Purpose

Sift is the review queue for FLAC albums that Soularr downloads into Lidarr-FLAC's library.
Each FLAC is checked against the MP3 copy already owned (`flac -t`, fingerprint pairing,
spectrum cut-off, loudness, track count and length) and sorted into a queue that says what
is wrong, if anything. Simon listens, compares and decides: keep the FLAC, keep the MP3,
get a better FLAC, or put it in the bin.

Success is a library that ends up with genuine, intact FLACs replacing the MP3s, with no
album lost or wrongly replaced on the way, and a queue that does not pile up.

It also covers the library itself: the nightly health check (damaged or short FLACs already
filed), duplicates held as both FLAC and MP3, albums with no artwork, and folders downloaded
by hand in Soulseek that Soularr will not import.

## Positioning

Sift exists because nothing else in the Lidarr/Soularr chain checks whether a downloaded FLAC
is the same recording as the MP3 it replaces, or whether it is a transcode. It answers that
with evidence (fingerprints, spectrograms, A/B playback at matched loudness), and every file
it touches can be put back exactly.

## Operating Context

- Runs on roon (home server) at http://100.70.110.7:8305, Node with no dependencies;
  the engine is `bin/sift.py`.
- Fed by Soularr and two Lidarr instances (FLAC and MP3), slskd for downloads, and a cron
  check every two hours plus a nightly health check.
- Leaves Simon a jot in Jot when new albums arrive, at most once a day.
- Review involves listening: the built-in player switches between the FLAC and MP3 of the
  same track, with Match volume.
- Music lives on `/mnt/roon-music` and `/mnt/roon-data` (NTFS); playback must stop before
  files move.

## Capabilities and Constraints

- Queues: Ready, Suspect FLAC, Different or unconfirmed version, Doesn't line up, Damaged
  FLAC, Needs a look, Library health, Library duplicates, Arriving, Downloads, Missing
  artwork, Staged, plus History and the bin. Their exact rules are in `README.md`.
- Decisions that move albums are **staged** first and only run on **Approve**; every file
  change is recorded in `bin.json` for **Undo**. Emptying the bin is the only delete and asks
  for the password again.
- The browser sends ids, decision names and indexes only; paths stay on the server (Library
  duplicates show paths relative to the music folder, never absolute).
- Terminology to keep: Keep FLAC, Keep MP3, Get a better FLAC, Watch for a better copy, Put
  in the bin, Stage, Approve, Undo, Looks fine, Block, Import, Keep as is.
- Keyboard: Space, A, ←/→, ↑/↓, J/K, 1/2/3, Esc, `?`. Touch must do everything the keyboard does.

## Brand Commitments

- Name: Sift. Icons in `public/` (`icon.svg`, `icon-192.png`, `icon-512.png`,
  `apple-touch-icon.png`).
- Voice: plain, literal English that says what will happen to the files ("FLAC → bin",
  "Undo moves it back"). No jargon the README does not already use.

## Evidence on Hand

Real data only: the live queue, the library, spectrograms and covers the server draws or
fetches. There are no other users, testimonials or metrics, and none should be invented.

## Product Principles

1. **Safety over speed.** Never lose or wrongly replace music. When fast and safe pull apart,
   choose clear evidence, staging and Undo, even if reviewing takes longer.
2. **Show the evidence, then the decision.** The reason an album is in its queue, and the
   proof (fingerprints, cut-off, spectrogram, the two recordings), come before the buttons.
3. **Say what will happen to the files.** Every action names what moves where and whether it
   can be undone.
4. **Equal on phone and desktop.** A quick decision on the phone and a long listening session
   at the desk are both first-class.
