# Sift

A review queue for Soularr's FLACs, at **http://100.70.110.7:8305**. The design was in
`~/notes/sift-review-plan.md`, retired on 22 Sep 2026 (in `~/notes`' git history only).

Every FLAC album in Lidarr-FLAC's library (`/mnt/roon-data/music-flac`) is checked against
the MP3 you already have and sorted into a queue:

| Queue | Meaning |
|---|---|
| Ready | Exact match: every FLAC file passes `flac -t`, every MP3 track matches a FLAC track by fingerprint, and the FLAC isn't suspect. Albums with **no MP3 to replace** wait here too, badged: nothing confirms them, so Stage all leaves them out and each is decided on its own. A **refetched** album (sent back from Library health) is fingerprint-checked instead against the copy it replaced, the MP3 it was first retired against or else the old library FLAC, while that copy is still in the bin: matching, it is Ready and goes through Stage all; not, it goes to Different; with both gone, it waits here badged Refetched to be decided on its own |
| Suspect FLAC | Most FLAC tracks stop below 20.5 kHz with a sharp edge, as a FLAC made from an MP3 does (`SUSPECT_HZ`, `SHARP_EDGE` in `bin/sift.py`); a gentle tape-style roll-off is not counted |
| Different or unconfirmed version | Some MP3 tracks have no fingerprint match in the FLAC |
| Doesn't line up | Fewer tracks, a noticeably different length, or an MP3 folder shared with another album |
| Damaged FLAC | FLAC files fail `flac -t`, including the 20 albums held in `/mnt/roon-music/FLAC-damaged` |
| Needs a look | FLAC folder holds another album's audio, spans folders, or the destination already exists |
| Library health | An album already in `/mnt/roon-music/FLAC` whose files fail `flac -t` or mostly stop short, from the nightly health check |
| Library duplicates | An album in both `/mnt/roon-music/FLAC` and `/mnt/roon-music/MP3`, matched by folder name |
| Arriving | Imported in the last 30 minutes; checked next time (every 30 minutes) |
| Downloads | Folders downloaded by hand in slskd (`/DATA/AppData/slskd/downloads`, except `_keep` and folders Sleeve's Send to Soulseek has claimed, which Sleeve files itself). Soularr only imports what it fetched itself, so these wait here. Each shows how Lidarr-FLAC would file it; **Import** hands the whole folder to Lidarr in one `ManualImport` command (importMode move), which renames it into the library, and the album then arrives in the queue. **Add to Lidarr** adds an album Lidarr doesn't have, unmonitored. **Import anyway** (password) overrides Lidarr's advice for a knowingly partial album. **Keep as is** is for a FLAC folder Lidarr doesn't know and MusicBrainz can't match: it moves the folder untouched into `/mnt/roon-music/FLAC/Artist/Album` (no year), named from its tags, bypassing Lidarr, and puts it on Recently added; Undo moves it back and takes it off that list. An MP3 folder gets **Keep as is** too, into `/mnt/roon-music/MP3`, since Lidarr-MP3 can't see downloads; its dialog also offers **Keep it and look for a FLAC**, which marks the album wanted in Lidarr-FLAC (found by name, else added from MusicBrainz) and clears it from the returned ledger, so Soularr fetches a FLAC. It refuses before moving anything when neither knows the album; Undo moves the folder back and unmonitors the album. **Change release** sits with the tools, beside Spectrograms. A download page also lists files Soulseek gave up on (from slskd's transfer history), counting only users who delivered something to that folder. After the import a `cover.jpg` is put beside the files if the folder has no picture, from Lidarr's image of the album or else the Cover Art Archive. The emptied folder goes in the bin; an import can't be undone from there, the album is decided in the queue instead. MP3 folders wait until Lidarr-MP3 has a mount for the downloads folder (`downloads_in` in `bin/sift.py`) |
| Still wanted | The albums Soularr is still looking for, which is Lidarr-FLAC's monitored missing list (its `search_source`), read at each check into `soularr-wanted.json`, with a cover for each fetched once into `covers/w<id>.jpg` (Lidarr's picture, else the Cover Art Archive's). **Remove** (`sift.py unwant ID`) unmonitors the album in Lidarr-FLAC so Soularr stops looking; it is a bin entry, and Undo monitors it again. **Add an album** (also in the ⋯ menu, `#/want`) searches MusicBrainz through Lidarr-FLAC's `/album/lookup` (`sift.py want-search`, results kept server-side in `want-search.json`, each shown with the Cover Art Archive's cover for its release group, fetched on first view into `covers/s-<mbid>.jpg`); **Look for it** sends only the search's id and the result's number (`sift.py want-add SEARCH N`), which adds the album to Lidarr-FLAC if needed (`flac_album()`, shared with Keep it and look for a FLAC), monitors its artist (Lidarr leaves an unmonitored artist's albums off the missing list), monitors the album and clears it from the returned ledger and from Soularr's failed-import denylist (`/DATA/AppData/soularr/failed_imports.json`, which Soularr otherwise skips for good). An album on that denylist is marked **Skipped after a failed import** and offers **Try again** (`sift.py want-retry ID`), which takes it off the denylist; Keep it and look for a FLAC clears it too. It is a bin entry; Undo puts monitoring and both ledgers back, while an added album and a monitored artist stay |

**Artwork.** Drop a JPEG or PNG on an album or download page (or press Edit artwork, then Set artwork from a file) and it is
written into every file on the FLAC side as the embedded picture, resized to 1500 px at most, with
a `cover.jpg` beside them. Each file's old pictures and any old cover file go in the bin with the
entry, so Undo puts them back. The picture is the one thing the browser sends that is not an id;
the server keeps it under `~/.local/state/sift/uploads/` and the engine reads it from there only.
**Edit artwork** on an album or download page searches as Missing
artwork does (below) for that album, by its release's MusicBrainz ids where it has them, and
opens the same picker at `#/art/q<id>` (queue album) or `#/art/d<id>` (download). Its search is
kept in `artwork/found.json` under that key until the album or download leaves its list; it is
never searched or used in bulk.

**Missing artwork.** Every check lists the albums in `/mnt/roon-music/FLAC` with no picture at
all (no image beside the files, none embedded in any of them) in `artwork.json`, as the
**Missing artwork** tab; an album the health check found damaged is left out. Each album's
answer is kept against its files, so the scan rereads only albums that changed. The server
(`lib/artwork.js`, adapted from Crate's) finds pictures online: the Cover Art Archive by the
MusicBrainz release and release group from the files' tags or Lidarr-FLAC, else MusicBrainz by
name, plus Apple (asked for its largest, which it never scales up) and Deezer by artist and
album. Only those services' image hosts are fetched from, and only pictures at least 1000 px on
their shorter side and near square are offered; other artists' albums from a name search are
dropped. After each check (when `artwork.json` is written anew) the server searches every album
not yet searched in the background, one about every three seconds, and suggests a picture that
is surely this album (by MusicBrainz id, or same title and artist); **Find artwork for all** does
the same on demand, and a search stopped by hand waits for the next check. The tab lists
suggestions first, then albums with pictures to choose from, then the rest. **Select** works
there too, with its own actions on the ticked albums: **Use suggestions**, **Find artwork**
(searches them again, next in a search already running), **Skip** and **Suggest again**, and
quick picks to tick a group (Suggested, To choose, Nothing found, Not searched). Pictures are kept in `artwork/cand/`, searches in `artwork/found.json`. The browser sends
an album id and a candidate's index; the server copies that picture into `uploads/` and the
engine writes it as it writes a dropped one (`art`, or `art-many` for **Use suggestions**, one
bin entry per album). Undo puts the album back in the list.

Nothing moves until you approve a decision in the app. Nothing is deleted until you empty the bin.
The one move Sift doesn't make itself is a download's import, which Lidarr does; it is recorded
in the bin all the same.

`sift.py vet <folder>` runs the quality checks (`flac -t`, the spectrum cut-off) on one folder, read-only,
and prints JSON. Sleeve runs it on a Send to Soulseek download before filing it, then `sift.py sleeve-file <folder> <artist> <album> <year>`
files it by the same naming rule as Keep as is, as a bin entry ("Filed for Sleeve") that Undo reverses. It only accepts
a folder Sleeve has claimed. The albums Sift asks Lidarr-FLAC to search for are listed in `wanted.json`, which
`soularr_maintenance.py` reads so it doesn't unmonitor them.

## Pieces

- `server.js`: the web app (Node, no dependencies). Own password in `auth.json`, set on the
  first visit and changed from ⋯ > Change password. Bound to `127.0.0.1` and the tailnet address only.
- `bin/sift.py`: the engine. It builds the queue and carries out decisions. Classification is
  `bin/flac_migrate.py`'s `build_plan()`, the same code the migration used.
- `bin/added.py`: `added.json`, the permanent list of albums Simon added himself (not FLAC
  upgrades), for the Recently added page. Entries leave it only through Undo and the nightly
  `drop_flacless` below; one entry per folder or
  MusicBrainz id, written atomically under its own lock. Separate from `flac-migrated.json`.
  `sift.py` adds to it on Keep FLAC for an album with no MP3 behind it (marked as a Downloads
  import, Add an album or Soularr) and on Keep as is; the bin entry's `added` step takes it
  off again on Undo. `python3 bin/added.py backfill [--dry-run]` adds the ledger's new albums
  (entries with no `mp3_dirs`), dated by when each moved in; running it again adds nothing.
  Each night's health run first catches up what Sift didn't see arrive (`catch_up`): the
  ledger's new albums again, Keep as is records still in `bin.json` (made before Keep as is
  listed itself; each such record gets an `added` step with the entry's id, so its Undo takes it
  off the list too), and folders in `/mnt/roon-music/FLAC` copied in by hand (`hand`: in no ledger
  entry, holding a `.flac` (disc subfolders count; empty folders stay off), made on or after `SINCE`, 16 Sep 2026, so the older library stays off), then takes off
  any `hand` entry whose folder is there but holds no `.flac` (`drop_flacless`: listed before that
  check, or emptied since; a folder that is gone stays listed). A hand-copied
  album is named by its folders (less a trailing `(YYYY)`) and dated by when its folder was
  made (`stat %W`), not its mtime, which artwork writes bump.
  The server reads it for `GET /api/added` (newest first: id, artist, title, date, how, mbid and
  a cover URL; never `_dest`; the id is 16 random hex characters stored in the entry when it arrives and never
  changed, so it stays the same when an Undo takes another album off the list or a name is corrected, and an album
  that later reuses a folder freed by Undo gets a new one. The bin entry's `added` step keeps the id, so Undo takes off
  that arrival only. Entries from before stored ids get the old hash of folder, date, artist and title written in
  when the server starts (`python3 bin/added.py ids`, run only if some entry has none), so links already on a page keep working) and `GET /api/added/cover/ID`, which serves the Cover Art Archive's
  cover by MusicBrainz id (kept in `covers/s-<mbid>.jpg`, 250 px), else a picture in the album's folder
  if it lies inside the music roots, shrunk by ffmpeg to 250 px (two at a time, the name read as it is, never as a %d sequence) and kept in `covers/f-<hash>.jpg`
  (named after the file, size and time; revalidated by the original's ETag), else a blank one.
- `lib/roon.js`: Sift's own Roon extension ("Sift" in Roon's Settings → Extensions, enabled
  once by hand), for playing an album from Recently added. A trimmed copy of Sleeve's (why: wiki Sift/roon), sending
  only browse calls (Play Album → Play Now) and `get_zones`; its token is kept in `roon.json`.
  `GET /api/zones` lists the zones awake now as `{ zones: [{ id, name, state }] }` (empty, with
  an `error` saying why, when Roon is down or Sift isn't enabled there), for Play's zone picker.
  `POST /api/added/play/ID` (CSRF) takes `{ zone }`, which must be a zone Roon lists right now;
  an id no longer on the list is a 404, never another album. Roon is asked for the album by artist and title only, and the answer is
  `{ result: 'found' }` (playing), `'not_found'` or `'no_zone'` (no zone awake). Any `error` the
  browser gets is one of Sift's own fixed lines (`plain()` in `lib/roon.js`); Roon's own text or a
  Node error, which can quote a file path, goes to `audit.log` as `roon-error` instead. `SIFT_NO_ROON=1`
  keeps Sift from connecting (the server tests use it).
- `~/.local/state/sift/`: `queue.json`, `bin.json`, `overrides.json`, `history.json` (what left
  the bin: emptied, undone, failed in a batch), `notify.json` (the last jot), `covers/`,
  `spectra/`, `sift.log`, `audit.log`, `health.json`, `artwork.json` (library albums with no
  artwork), `artwork/` (pictures found online, and the searches), `settings.json`, `staged.json` (decisions
  waiting for approval), `added.json` (albums added by hand, see `bin/added.py`), `roon.json` (Roon's token for the Sift extension), `refetched.json` (library albums refetched from Library health and
  the copies they replaced), `pending/` (decisions in
  progress), the `lock` files and the two cron logs.
- Cron runs `sift.py check` every 30 minutes (at :25 and :55), just after `soularr_maintenance.py`.
  If albums have arrived that weren't there at the last jot, it leaves Simon a jot in
  Jot, at most once a day. The first run only records what is already waiting.

## Checks on every album

- `flac -t` on every FLAC file, and fingerprint pairing of MP3 and FLAC tracks (`flac_migrate.py`).
  A file `flac -t` objects to is only damaged if its decoded audio fails the MD5 in its own
  header: old rips with an ID3v1 tag stuck on the end trip the decoder after the last frame
  with every sample intact. The track badge says where a corrupt file loses sync, or how much
  of a truncated one decodes. `bin/sift.py strip-id3 [folder…]` cuts such tags off (one bin
  entry per album, undoable).
- One ffmpeg decode per file (FLAC and MP3) measures where the spectrum stops and the
  integrated loudness (EBU R128). Both are cached in `flac-check-cache.json` with the file's
  other facts. About 0.3 s a file.
- Release details from each Lidarr's database (the release the files were imported as) and
  the first file's tags, shown side by side with both covers.
- Spectrograms are drawn on request by the server and kept in `spectra/`. Starting any job
  stops one being drawn, so no file is held open during a move.

- A one-line diagnosis for albums in the review queues, with a suggested decision: tracks
  missing, different edits, a same-length track to pair, a different recording. A shared MP3
  folder whose every file matches the FLAC is this album, so Keep FLAC opens for it.
- The Soulseek user each album came from, from slskd's `transfers.db`, with how their other
  albums here fared. **Block** adds them to Soularr's `ignored_users` (Undo removes them).
- Cron runs `sift.py health 150` at 01:10 under `nice`/`ionice`: 150 minutes a night of
  `flac -t` and spectrum checks over the FLAC library, never-checked folders first, results in
  `health.json`. **Looks fine** dismisses an album until its files change. Before that it puts
  albums that came in outside Sift on Recently added (see `bin/added.py`).

## In the app

- After a decision, the next album in the queue opens. **Get a better FLAC** can choose the
  release Soularr looks for (Soularr's `use_selected_lidarr_release` is on for this).
- The bin can keep entries for a set number of days and empty only the older ones, still
  with the password. The daily jot says how re-fetched albums came back.
- **Staging.** Keep FLAC, Keep MP3, Get a better FLAC and Put in the bin don't run when
  pressed: the album moves to the **Staged** tab and the next one opens. There every decision
  starts ticked; untick any you're unsure of, or **Remove** one to send the album back to its
  queue, then **Approve** runs the ticked ones as one job, one bin entry per album. An album
  that fails is skipped and named, and the rest go ahead. Stage all (Ready), Select and the
  1/2/3 keys stage too. Watch, Looks fine, Block and the track tools still act at once, since
  they move no album. The server alone writes `staged.json` and drops an entry whose album
  has left the queue or no longer allows the decision.
- Search, sort (artist, newest, reason), and **Select** to stage one decision for several albums.
- **Previous** and **Next** in the player step through the album's tracks (↑/↓ on a keyboard).
- **Match volume** in the player turns the louder version down to the quieter one's loudness
  (Web Audio, built on the first tap that needs it).
- **History**: every decision and what became of it, with totals.
- **Recently added** (⋯ menu, `#/added`): the albums you brought in yourself (`added.json`, read
  through `GET /api/added`), newest first, a board per week (headed by its Monday), each row
  with its cover (or a "No artwork" mark, "Tap to fix" when it can be fixed), how it came in and the day; a long title wraps to two
  lines. FLAC upgrades of MP3s are never listed. Each row has **Play**, which plays the album in
  Roon in the zone picked at the top (**Play in**, as Sleeve's: zones awake now, the last choice
  kept on that phone). Playing shows as a toast; "Roon doesn't have this album.", or a zone that has gone to
  sleep, shows on the row. With no zone awake the picker says why, and Play looks again first.
  An album whose files have no picture (its folder is in Missing artwork, `artwork.json`) gets
  that album's Missing artwork id as `art`, and its cover space reads "Tap to fix" (its label
  still says No artwork), linking to `#/art/<id>`, the
  same Edit artwork page as the Missing artwork tab: the picture is written by `sift.py art`
  (Undo from the bin), and the page goes back to Recently added, where the row shows the cover.
  Any `sift.py` run that puts an album on the list (Keep, Add, Import) lists Missing artwork
  again as it ends, so a new album with no picture links straight away; one copied in by hand
  is listed by the nightly health run, which does the same.
- An album's header says when each side's files arrived (their newest mtime, which Lidarr's
  import and rsync keep), Release details give the time too, and Newest first shows it on
  each row.
- **Show file paths** (⋯ menu) puts each track's path inside its music folder under it, so a
  split or misfiled MP3 folder is plain to see. Library duplicates always show them.
- Keyboard: Space, A, ←/→, ↑/↓, J/K, 1/2/3, Esc; `?` lists them.

## Decisions

| Button | Files | Lidarr |
|---|---|---|
| Keep FLAC | FLAC → `/mnt/roon-music/FLAC`; MP3 → bin | FLAC unmonitored, recorded in `flac-migrated.json`; MP3 unmonitored |
| Keep MP3 | FLAC → bin | FLAC unmonitored, recorded in `flac-returned.json` so nothing re-monitors it |
| Get a better FLAC | FLAC → bin | FLAC monitored, so Soularr searches again |
| Watch for a better copy | none | FLAC monitoring on or off |
| Keep FLAC (duplicate) | MP3 → bin; the FLAC stays | MP3 unmonitored if Lidarr-MP3 has it |
| Keep MP3 (duplicate) | FLAC → bin | none |
| Put in the bin (no MP3) | FLAC → bin | FLAC unmonitored, recorded in `flac-returned.json` so nothing re-monitors it |
| Put in the bin (health) | FLAC → bin | none |
| Get a better FLAC (health) | FLAC → bin | migration record dropped and the album monitored, if Lidarr-FLAC has it; the replaced copies recorded in `refetched.json` |
| Block this user | none | Soularr's `ignored_users` gains the user |

Every decision is recorded step by step in `bin.json`, so **Undo** reverses it exactly:
files, monitoring and ledger entries. Bins are `/mnt/roon-music/Sift-bin` and
`/mnt/roon-data/Sift-bin`, so a move into the bin stays on the same drive and is instant. Slskd's downloads
(`/DATA/AppData/slskd`) have a third, `/DATA/AppData/slskd/Sift-bin`, on the root disk, so it has no mount to check.
**Empty bin** asks for the password again and is the only delete. It leaves any entry with a move still to finish (an album split between folders): undo those first.

Undo checks everything first and changes nothing if it can't finish: a file already back in
place, a drive not mounted, or a later decision on the same album still in the bin (undo that
one first). Each step of a decision is written to `pending/` as it starts, so one cut off by a
restart or crash lands in the bin marked *interrupted* the next time Sift runs, and Undo puts
the half-moved files back together. So does a failed decision whose rollback couldn't put
everything back, marked *rollback incomplete*. An undo that stops partway records each step it
finished, and Undo again carries on from there.

A decision is refused if the album's audio files changed since they were checked (Soularr
replaced them, say): the album is skipped and named, and **Check now** checks it again.
`bin.json` and the ledgers are never treated as empty when they won't parse: every job stops
until the file is fixed or restored.

## Safety

The browser sends album ids or a bin entry id and a decision name from a fixed list, nothing
else. The server checks the id against `queue.json`/`bin.json` and runs `sift.py` with a
fixed argv. Absolute file paths never leave the server (an album shows each file's path
inside its music folder, e.g. `FLAC/Artist/Album/01.flac`, and nothing outside them: always for
Library duplicates, elsewhere behind **Show file paths** in the ⋯ menu), and audio and spectrograms are only served
from the four music folders (symlinks resolved first).

Nothing moves unless both drives it touches are mounted: an unmounted drive's mount point is
an ordinary folder on the root disk. Library health measures one album at a time under the
same lock as decisions, so it never has files open that a decision is moving. Wrong passwords,
at sign-in, when emptying the bin or when changing the password, share one lockout: 10 in 5
minutes. **Sign out** ends every session, on every device. **Change password** (in the ⋯ menu)
asks for the current one, writes a new salt and hash into `auth.json` (keeping the secret) and
raises its `gen`, which signs every other device out; the one that changed it stays signed in. Engine output shown in the page has its paths replaced with
`…`; the full text is in `audit.log`. Requests for any host name other than Sift's own
addresses are refused.

## Shell

```
python3 ~/sift/bin/sift.py check                    # re-check now
python3 ~/sift/bin/sift.py resolve-many keep_mp3 1,2 # one decision for several albums
python3 ~/sift/bin/sift.py apply-staged 1:keep_flac,2:refetch:0  # what Approve runs
python3 ~/sift/bin/sift.py adopt PATH "label"       # put an existing folder in the bin
python3 ~/sift/bin/sift.py strip-id3 [FOLDER...]    # cut ID3v1 tags off intact library FLACs
systemctl --user restart sift
npm test                                            # server, Roon and artwork tests, then engine and added.json tests in a sandbox
npm run ui                                          # the page in headless Chrome
```
