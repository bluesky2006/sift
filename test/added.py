#!/usr/bin/env python3
"""bin/added.py: the permanent added.json (append, dedupe, atomic write, newest first)."""
import json, os, sys, tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin"))
import added

T = tempfile.mkdtemp(prefix="sift-added-")
P = f"{T}/added.json"
failures = 0


def check(cond, what):
    global failures
    print(("  ok   " if cond else "  FAIL ") + what)
    failures += not cond


def raises(fn, *a, **k):
    try:
        fn(*a, **k)
    except ValueError:
        return True
    return False


check(added.load(P) == [] and added.newest(P) == [], "no file yet: an empty list")

check(added.add("Art", "Old", "ledger", "/m/FLAC/Art/Old (2001)", date="2026-09-20T10:00:00", mbid="mb-old", path=P),
      "first album is added")
check(added.add("Art", "New", "keep", "/m/FLAC/Art/New/", path=P), "second album, dated now, is added")
check(not added.add("Art", "New", "import", "/m/FLAC/Art/New", path=P), "same folder again is ignored")
check(not added.add("Art", "Old", "add", "/m/FLAC/Art/Old", date="2026-12-01T00:00:00", mbid="mb-old", path=P),
      "same MusicBrainz id in another folder is ignored")

got = added.newest(P)
check([e["title"] for e in got] == ["New", "Old"], "newest first")
check(got[1]["date"] == "2026-09-20T10:00:00" and got[1]["how"] == "ledger", "first add's date and way in are kept")
check(got[0]["_dest"] == "/m/FLAC/Art/New" and got[0]["mbid"] is None, "folder normalised, missing mbid is None")
check(all(k.startswith("_") or "/" not in str(v) for e in got for k, v in e.items()), "the path is only under a _ key")

n = added.add_many([dict(artist="B", title="One", how="queue", dest="/m/FLAC/B/One", date="2026-10-01T00:00:00"),
                    dict(artist="B", title="One", how="queue", dest="/m/FLAC/B/One", date="2026-10-01T00:00:00"),
                    dict(artist="Art", title="Old", how="ledger", dest="/m/FLAC/Art/Old (2001)")], path=P)
check(n == 1 and len(added.load(P)) == 3, "add_many: dedupes within the batch and against the file")

before = open(P).read()
check(raises(added.add_many, [dict(artist="C", title="Two", how="hand", dest="/m/FLAC/C/Two"),
                              dict(artist="C", title="Three", how="upgrade", dest="/m/FLAC/C/Three")], path=P),
      "an unknown way in is refused")
check(raises(added.add, "", "X", "hand", "/m/FLAC/X", path=P), "an album with no artist is refused")
check(open(P).read() == before, "a refused batch writes nothing, not even its good albums")
check(not [f for f in os.listdir(T) if f.endswith(".tmp")], "no temp file left behind")

check(added.remove("/m/FLAC/Art/New/", path=P) and [e["title"] for e in added.newest(P)] == ["One", "Old"],
      "remove takes an album off by folder")
check(not added.remove("/m/FLAC/Art/New", path=P), "removing an unlisted folder says so")

with open(P, "w") as f:
    f.write("{broken")
try:
    added.add("D", "Four", "hand", "/m/FLAC/D/Four", path=P)
    check(False, "a damaged added.json is never overwritten")
except json.JSONDecodeError:
    check(open(P).read() == "{broken", "a damaged added.json is never overwritten")

# backfill from the ledger: new albums only, real dates, idempotent, dry run writes nothing
L, B = f"{T}/flac-migrated.json", f"{T}/backfill.json"
with open(L, "w") as f:
    json.dump({
        "1": dict(artist="Up", title="Grade", dest="/m/FLAC/Up/Grade (1999)", done="2026-09-16T14:07:33",
                  mbid="mb-up", mp3_dirs=["/m/MP3/Up/Grade"], status="retire"),
        "2": dict(artist="Neu", title="Album", dest="/m/FLAC/Neu/Album (2024)", done="2026-10-15T03:11:14",
                  mbid="mb-neu", mp3_dirs=[], status="sift_keep_flac"),
        "3": dict(artist="Neu", title="Other", dest="/m/FLAC/Neu/Other (2020)", done="2026-11-02T09:00:00",
                  mbid=None, mp3_dirs=[], status="no_mp3"),
    }, f)
added.add("Neu", "Album", "import", "/m/FLAC/Neu/Album (2024)", date="2026-10-15T03:11:20", mbid="mb-neu", path=B)
check(added.backfill(L, B, dry=True) == (1, 2) and len(added.load(B)) == 1, "dry run counts 1 of 2 new, writes nothing")
check(added.backfill(L, B) == (1, 2), "backfill adds the one album not yet listed")
got = added.newest(B)
check([(e["title"], e["date"], e["how"]) for e in got] == [("Other", "2026-11-02T09:00:00", "ledger"),
                                                           ("Album", "2026-10-15T03:11:20", "import")],
      "ledger date kept, an album already listed keeps its own entry")
check(all(e["artist"] != "Up" for e in got), "an upgrade (mp3_dirs set) is left out")
check(added.backfill(L, B) == (0, 2) and len(added.load(B)) == 2, "running it again adds nothing")

print("all passed" if not failures else f"{failures} FAILED")
sys.exit(1 if failures else 0)
