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

print("all passed" if not failures else f"{failures} FAILED")
sys.exit(1 if failures else 0)
