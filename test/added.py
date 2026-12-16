#!/usr/bin/env python3
"""bin/added.py: the permanent added.json (append, dedupe, atomic write, newest first)."""
import json, os, re, sys, tempfile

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
check(all(re.fullmatch(r"[0-9a-f]{16}", e["id"]) for e in got) and got[0]["id"] != got[1]["id"],
      "each arrival is given its own 16-hex id")
ids = {e["title"]: e["id"] for e in got}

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

check({e["title"]: e["id"] for e in added.load(P) if e["title"] in ids} == ids, "ids never change as albums are added")
check(not added.remove("/m/FLAC/Art/New", path=P, id="0000000000000000") and len(added.load(P)) == 3,
      "an Undo by id takes off that arrival only, never another in the same folder")
check(added.remove("/m/FLAC/elsewhere", path=P, id=ids["Old"]) and [e["title"] for e in added.newest(P)] == ["New", "One"],
      "remove by id finds the arrival wherever its folder is")
added.add("Art", "Old", "ledger", "/m/FLAC/Art/Old (2001)", date="2026-09-20T10:00:00", mbid="mb-old", path=P)
check(added.load(P)[-1]["id"] != ids["Old"], "the same album listed again after an Undo gets a new id")
check(added.remove("/m/FLAC/Art/New/", path=P) and [e["title"] for e in added.newest(P)] == ["One", "Old"],
      "remove takes an album off by folder")
check(not added.remove("/m/FLAC/Art/New", path=P), "removing an unlisted folder says so")

# entries from before stored ids get the server's old hash written in at the next change
old = {"artist": "Bjørk", "title": "T\tx", "date": "2026-09-20T10:00:00", "how": "hand", "mbid": None, "_dest": '/m/FLAC/Ünï "q"/A'}
O = f"{T}/old.json"
json.dump([old], open(O, "w"))
added.add("Z", "Z", "hand", "/m/FLAC/Z", path=O)
check(added.load(O)[0] == {**old, "id": "5a93f09d87769aa9"}, "an old entry keeps the id the page already used (same hash as server.js)")
json.dump([old, {**old, "_dest": "/m/FLAC/B", "id": "keepme"}], open(O, "w"))
check(added.write_ids(O) == 1 and [e["id"] for e in added.load(O)] == ["5a93f09d87769aa9", "keepme"],
      "write_ids (run at server start) writes the old hash into entries without an id and leaves the rest")
check(added.write_ids(O) == 0 and added.write_ids(f"{T}/none.json") == 0 and not os.path.exists(f"{T}/none.json"),
      "write_ids again, or with no added.json, writes nothing")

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

# the nightly catch-up: ledger, Keep as is records in bin.json, hand-copied folders
LIB, C = f"{T}/lib", f"{T}/catch.json"
ledger = {"1": dict(artist="Up", title="Grade", dest=f"{LIB}/Up/Grade (1999)", done="2026-09-16T14:07:33", mp3_dirs=["/m/MP3/x"]),
          "2": dict(artist="Neu", title="Album", dest=f"{LIB}/Neu/Album (2024)", done="2026-10-15T03:11:14", mp3_dirs=[]),
          "3": dict(artist="Cut", title="Off", dest=f"{LIB}/Cut/Off", mp3_dirs=[])}
for d in ("Up/Grade (1999)", "Neu/Album (2024)", "Hand/Copied (2023)", "Kept/As Is", "Its Name/(2020)/CD1", "Empty/Folder", "Art/Only"):
    os.makedirs(f"{LIB}/{d}")
for f in ("Hand/Copied (2023)/01.flac", "Kept/As Is/01.FLAC", "Its Name/(2020)/CD1/01.flac", "Art/Only/cover.jpg", "Art/Only/._01.flac"):
    open(f"{LIB}/{f}", "w").close()
folders = [(a, d, f"{LIB}/{a}/{d}") for a in sorted(os.listdir(LIB)) for d in os.listdir(f"{LIB}/{a}")]
keep = lambda label, to: {"decision": "keep_download", "at": "2026-11-05T10:00:00", "label": label,
                          "ops": [{"op": "move", "from": "/dl/x", "to": to}, {"op": "added", "dest": to}]}
bin_entries = [keep("Kept — As Is (interrupted: undo to put it back)", f"{LIB}/Kept/As Is"), keep("Gone — Since", f"{LIB}/Gone/Since"),
               {"decision": "keep_flac", "at": "2026-11-06T10:00:00", "label": "Not — Keep", "ops": [{"op": "move", "from": "/a", "to": f"{LIB}/Hand/Copied (2023)"}]}]
check(added.catch_up(folders, ledger, bin_entries, path=C) == 4, "catch-up adds the ledger's new album, the Keep as is and two hand-copied folders")
got = {e["_dest"]: e for e in added.load(C)}
check(got[f"{LIB}/Neu/Album (2024)"]["how"] == "ledger" and f"{LIB}/Up/Grade (1999)" not in got, "a ledger upgrade is left out, its new album listed as ledger")
check((got[f"{LIB}/Kept/As Is"]["how"], got[f"{LIB}/Kept/As Is"]["date"], got[f"{LIB}/Kept/As Is"]["artist"]) == ("keep", "2026-11-05T10:00:00", "Kept"),
      "Keep as is is listed as keep, not hand, dated when it was kept")
check(got[f"{LIB}/Kept/As Is"]["title"] == "As Is", "an interrupted Keep as is is listed without the interrupted note")
check(f"{LIB}/Cut/Off" not in got, "a ledger entry cut off before its done date is skipped, not a crash")
check(f"{LIB}/Gone/Since" not in got, "a Keep as is whose folder has left the library is skipped")
h = got[f"{LIB}/Hand/Copied (2023)"]
check((h["how"], h["artist"], h["title"], h["date"][:10]) == ("hand", "Hand", "Copied", added.datetime.now().date().isoformat()),
      "a hand-copied folder is named by its folders, less the year, and dated when it was made")
check(got[f"{LIB}/Its Name/(2020)"]["title"] == "(2020)", "a folder named only by its year keeps that name, its FLAC in a disc folder")
check(f"{LIB}/Empty/Folder" not in got and f"{LIB}/Art/Only" not in got, "an empty folder and one with no FLAC (art, a ._ file) are left out")
check(added.catch_up(folders, ledger, bin_entries, path=C) == 0, "running it again adds nothing")
old_keep = {"decision": "keep_download", "at": "2026-11-04T10:00:00", "label": "Kept — As Is",
            "ops": [{"op": "move", "from": "/dl/y", "to": f"{LIB}/Kept/As Is"}]}
others = [keep("Hand — Copied", f"{LIB}/Hand/Copied (2023)"), bin_entries[2], {**old_keep, "label": "Gone — Since", "ops": [{"op": "move", "from": "/dl/z", "to": f"{LIB}/Gone/Since"}]}]
check(added.link_undo([old_keep, *others], path=C) == 1 and old_keep["ops"][-1] == {"op": "added", "dest": f"{LIB}/Kept/As Is", "id": got[f"{LIB}/Kept/As Is"]["id"]},
      "an older Keep as is gets an added step with its entry's id")
check([len(e["ops"]) for e in others] == [2, 1, 1], "one with an added step, another decision or an unlisted folder is left alone")
check(added.link_undo([old_keep], path=C) == 0, "linking again adds nothing")
check(added.remove(f"{LIB}/Kept/As Is", path=C, id=old_keep["ops"][-1]["id"]) and f"{LIB}/Kept/As Is" not in {e["_dest"] for e in added.load(C)},
      "its Undo step takes the album off the list")
# hand entries listed before the FLAC check (#88), or whose FLACs left since, come off
added.add("Art", "Only", "hand", f"{LIB}/Art/Only", path=C)
added.add("Empty", "Folder", "hand", f"{LIB}/Empty/Folder", path=C)
added.add("Gone", "Hand", "hand", f"{LIB}/Gone/Hand", path=C)
added.add("Empty", "Folder", "keep", f"{LIB}/Empty/Kept", path=C)
os.makedirs(f"{LIB}/Empty/Kept")
before = {e["_dest"] for e in added.load(C)}
check(added.drop_flacless(path=C) == 2, "two FLAC-less hand folders taken off")
after = {e["_dest"] for e in added.load(C)}
check(before - after == {f"{LIB}/Art/Only", f"{LIB}/Empty/Folder"}, "only those; a gone hand folder, a keep entry and FLAC folders stay")
check(added.drop_flacless(path=C) == 0, "running it again takes off nothing")
check(added.from_folders(folders, ledger, since="2999-01-01") == [], "a folder made before the cut-off is the old library: left out")

print("all passed" if not failures else f"{failures} FAILED")
sys.exit(1 if failures else 0)
