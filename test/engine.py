import base64
import mutagen, mutagen.flac, mutagen.id3
#!/usr/bin/env python3
"""Sift engine tests, in a throwaway sandbox: real moves, real rsync, fake Lidarr.

Two directories stand in for the two drives, so a FLAC moving into the library takes the
cross-drive rsync path exactly as it does on roon. Nothing under /mnt is touched.
"""
import json, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SIFT = os.path.join(HERE, "..", "bin", "sift.py")
T = tempfile.mkdtemp(prefix="sift-test-")
MUSIC, DATA = f"{T}/music", f"{T}/data"          # "/mnt/roon-music" and "/mnt/roon-data"
STATE, API = f"{T}/state", f"{T}/api.log"
conf = {
    "flac_src": f"{DATA}/music-flac", "mp3_root": f"{MUSIC}/MP3", "flac_dest": f"{MUSIC}/FLAC",
    "bins": {MUSIC: f"{MUSIC}/Sift-bin", DATA: f"{DATA}/Sift-bin"},
    "migrated": f"{T}/migrated.json", "returned": f"{T}/returned.json", "denylist": f"{T}/failed_imports.json",
    "damaged": f"{T}/damaged.json",
    "check_mounts": False,                       # sandbox folders are not mount points
    "ntfs_bins": [DATA],
}
failures = 0


def check(cond, what):
    global failures
    print(("  ok   " if cond else "  FAIL ") + what)
    failures += not cond


def tone(path, fmt):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
                    "-c:a", fmt, path], check=True)


def sift(*args, ok=True):
    env = {**os.environ, "SIFT_STATE": STATE, "SIFT_CONF": f"{T}/conf.json", "SIFT_CACHE": f"{T}/cache.json",
           "SIFT_FAKE_API": API, "SIFT_NO_REBUILD": "1"}
    r = subprocess.run([sys.executable, SIFT, *args], env=env, capture_output=True, text=True)
    if ok and r.returncode:
        print(r.stdout, r.stderr)
    return r


def load(p, default=None):
    try:
        return json.load(open(p))
    except OSError:
        return default


def write_queue():
    flac_dir, mp3_dir = f"{DATA}/music-flac/Art/Alb", f"{MUSIC}/MP3/Art/Alb"
    items = [
        {"id": 1, "artist": "Art", "title": "Alb", "queue": "ready", "status": "retire",
         "allowed": ["keep_flac", "keep_mp3", "refetch", "watch"], "watch": True,
         "_do": {"flac_dir": flac_dir, "dest": f"{MUSIC}/FLAC/Art/Alb", "mp3_dirs": [mp3_dir],
                 "mp3_id": 11, "mbid": "mb-1", "hold": None}},
        {"id": 2, "artist": "Art2", "title": "Alb2", "queue": "damaged", "status": "damaged",
         "allowed": ["keep_mp3", "refetch", "watch"], "watch": True,
         "_do": {"flac_dir": None, "dest": None, "mp3_dirs": [f"{MUSIC}/MP3/Art2/Alb2"],
                 "mp3_id": 12, "mbid": "mb-2", "hold": f"{MUSIC}/FLAC-damaged/Art2/Alb2"}},
        {"id": 4, "artist": "Art4", "title": "Lone", "queue": "ready", "status": "no_mp3",
         "allowed": ["keep_flac", "bin_album", "refetch", "watch"], "watch": False,
         "_do": {"flac_dir": f"{DATA}/music-flac/Art4/Lone", "dest": f"{MUSIC}/FLAC/Art4/Lone",
                 "mp3_dirs": [], "mp3_id": None, "mbid": "mb-4", "hold": None}},
        {"id": 3, "artist": "Art3", "title": "Shared", "queue": "lineup", "status": "keep_mp3",
         "allowed": ["keep_mp3", "refetch", "watch"], "watch": False,
         "_do": {"flac_dir": f"{DATA}/music-flac/Art3/Shared", "dest": f"{MUSIC}/FLAC/Art3/Shared",
                 "mp3_dirs": [], "mp3_id": None, "mbid": "mb-3", "hold": None}},
    ]
    os.makedirs(STATE, exist_ok=True)
    json.dump({"items": items}, open(f"{STATE}/queue.json", "w"))


def setup():
    for i in (1, 2):
        tone(f"{DATA}/music-flac/Art/Alb/0{i}.flac", "flac")
        tone(f"{MUSIC}/MP3/Art/Alb/0{i}.mp3", "libmp3lame")
    tone(f"{MUSIC}/MP3/Art/Other/01.mp3", "libmp3lame")          # a sibling album that must survive
    tone(f"{MUSIC}/FLAC-damaged/Art2/Alb2/01.flac", "flac")
    tone(f"{MUSIC}/MP3/Art2/Alb2/01.mp3", "libmp3lame")
    tone(f"{DATA}/music-flac/Art3/Shared/01.flac", "flac")
    tone(f"{DATA}/music-flac/Art4/Lone/01.flac", "flac")
    os.makedirs(f"{MUSIC}/FLAC", exist_ok=True)
    json.dump(conf, open(f"{T}/conf.json", "w"))
    json.dump({"2": {"artist": "Art2", "title": "Alb2", "mbid": "mb-2", "mp3_id": 12,
                     "mp3_dirs": [f"{MUSIC}/MP3/Art2/Alb2"],
                     "hold": f"{MUSIC}/FLAC-damaged/Art2/Alb2"}}, open(conf["damaged"], "w"))
    json.dump({"1": {"mbid": "mb-1", "status": "keep_mp3"}}, open(conf["returned"], "w"))
    write_queue()


def snapshot():
    return sorted(os.path.relpath(os.path.join(dp, f), T)
                  for dp, _, fs in os.walk(T) for f in fs
                  if "/state" not in dp and not f.endswith(".json") and not f.endswith(".log"))


setup()
before = snapshot()
returned_before = load(conf["returned"])

print("keep FLAC")
r = sift("resolve", "1", "keep_flac")
check(r.returncode == 0, "succeeds")
check(os.path.isfile(f"{MUSIC}/FLAC/Art/Alb/01.flac"), "FLAC is in the library")
check(not os.path.exists(f"{DATA}/music-flac/Art"), "source folder gone, empty artist folder pruned")
check(os.path.isdir(f"{DATA}/music-flac"), "library root kept")
entry = load(f"{STATE}/bin.json")["entries"][-1]
check(os.path.isfile(f"{MUSIC}/Sift-bin/{entry['id']}/MP3/Art/Alb/01.mp3"), "MP3 is in the bin")
check(os.path.isfile(f"{MUSIC}/MP3/Art/Other/01.mp3"), "sibling MP3 album untouched")
m = load(conf["migrated"])["1"]
check(m["status"] == "sift_keep_flac" and m["tracks"] == 2 and "done" in m, "migrated ledger records arrival")
check("1" not in load(conf["returned"]), "removed from returned ledger")
calls = [json.loads(l) for l in open(API)]
check(["flac", "PUT", "/album/monitor", {"albumIds": [1], "monitored": False}] in calls, "Lidarr-FLAC unmonitored")
check(["mp3", "PUT", "/album/monitor", {"albumIds": [11], "monitored": False}] in calls, "MP3 Lidarr unmonitored")
check(entry["bytes"] > 0, "bin entry has a size")
check(all(i["id"] != 1 for i in load(f"{STATE}/queue.json")["items"]), "album leaves the queue")

print("undo keep FLAC")
open(API, "w").close()
r = sift("undo", entry["id"])
check(r.returncode == 0, "succeeds")
check(snapshot() == before, "every file back where it was")
check("1" not in load(conf["migrated"], {}), "migrated ledger entry removed")
check(load(conf["returned"]) == returned_before, "returned ledger restored")
calls = [json.loads(l) for l in open(API)]
check(["flac", "PUT", "/album/monitor", {"albumIds": [1], "monitored": True}] in calls, "monitoring restored")
check(load(f"{STATE}/bin.json")["entries"] == [], "bin entry gone")
check(load(f"{STATE}/added.json", []) == [], "an upgrade of an MP3 never goes on the Recently added list")

print("binning an album with no MP3 behind it")
before4 = snapshot()
r = sift("resolve", "4", "bin_album")
check(r.returncode == 0, "succeeds")
check(not os.path.exists(f"{DATA}/music-flac/Art4/Lone"), "the FLAC leaves the queue folder")
check(not os.path.exists(f"{MUSIC}/FLAC/Art4/Lone"), "and nothing is put in the library")
calls = [json.loads(l) for l in open(API)]
check(["flac", "PUT", "/album/monitor", {"albumIds": [4], "monitored": False}] in calls,
      "unmonitored, so Soularr doesn't fetch it again")
check(load(conf["returned"])["4"]["decision"] == "sift_bin_album", "recorded in the returned ledger")
e4 = load(f"{STATE}/bin.json")["entries"][-1]
check(e4["decision"] == "bin_album", "the bin entry says what it was")
r = sift("undo", e4["id"])
check(r.returncode == 0 and snapshot() == before4, "undo puts it back")
check("4" not in load(conf["returned"]), "and the ledger entry goes with it")
write_queue()

print("keeping an album with no MP3 behind it puts it on the Recently added list")
json.dump({"4": "2026-12-01T10:00:00"}, open(f"{STATE}/wanted.json", "w"))   # as Add an album leaves it
r = sift("resolve", "4", "keep_flac")
got = load(f"{STATE}/added.json", [])
check(r.returncode == 0 and len(got) == 1 and got[0]["how"] == "add" and got[0]["mbid"] == "mb-4"
      and got[0]["artist"] == "Art4" and got[0]["_dest"] == f"{MUSIC}/FLAC/Art4/Lone", "listed as added, at its library folder")
e4 = load(f"{STATE}/bin.json")["entries"][-1]
check(r.returncode == 0 and sift("undo", e4["id"]).returncode == 0 and load(f"{STATE}/added.json") == []
      and snapshot() == before4 and "4" in load(f"{STATE}/wanted.json"), "undo takes it off the list again")
os.remove(f"{STATE}/wanted.json")
write_queue()

def keep4_then_undo():
    """Keep FLAC on album 4 (no MP3 behind it), then Undo; returns (resolve result, its bin entry)."""
    r = sift("resolve", "4", "keep_flac")
    e = load(f"{STATE}/bin.json")["entries"][-1]
    check(r.returncode == 0 and os.path.isfile(f"{MUSIC}/FLAC/Art4/Lone/01.flac"), "the album moves into the library")
    check(sift("undo", e["id"]).returncode == 0 and snapshot() == before4, "undo puts it back")
    write_queue()
    return r, e

print("an album Soularr fetched, kept from the queue, is listed as kept from the queue")
r = sift("resolve", "4", "keep_flac")
got = load(f"{STATE}/added.json", [])
check(r.returncode == 0 and [e["how"] for e in got] == ["queue"], "listed with way in 'queue'")
sift("undo", load(f"{STATE}/bin.json")["entries"][-1]["id"])
write_queue()

print("an album brought in by Downloads → Import is listed as an import")
bins = load(f"{STATE}/bin.json")
bins["entries"].append({"id": "imp4", "decision": "import", "ops": [{"op": "import", "inst": "flac", "album": 4}]})
json.dump(bins, open(f"{STATE}/bin.json", "w"))
r = sift("resolve", "4", "keep_flac")
check(r.returncode == 0 and [e["how"] for e in load(f"{STATE}/added.json", [])] == ["import"], "listed with way in 'import'")
sift("undo", load(f"{STATE}/bin.json")["entries"][-1]["id"])
bins = load(f"{STATE}/bin.json")
bins["entries"] = [e for e in bins["entries"] if e["id"] != "imp4"]
json.dump(bins, open(f"{STATE}/bin.json", "w"))
write_queue()

print("a damaged added.json doesn't stop the album moving")
open(f"{STATE}/added.json", "w").write("{broken")
r, e = keep4_then_undo()
check(not any(o["op"] == "added" for o in e["ops"]) and open(f"{STATE}/added.json").read() == "{broken",
      "the list is left alone and the bin entry has no 'added' step")
os.remove(f"{STATE}/added.json")

print("an album already on the list keeps its entry when the keep is undone")
listed = [{"artist": "Art4", "title": "Lone", "date": "2026-11-01T00:00:00", "how": "hand", "mbid": None,
           "_dest": f"{MUSIC}/FLAC/Art4/Lone"}]
json.dump(listed, open(f"{STATE}/added.json", "w"))
r, e = keep4_then_undo()
check(not any(o["op"] == "added" for o in e["ops"])
      and [{k: v for k, v in x.items() if k != "id"} for x in load(f"{STATE}/added.json")] == listed,
      "the earlier entry stays, unchanged but for its id written in")
os.remove(f"{STATE}/added.json")

print("keep MP3 on a damaged hold")
write_queue()
r = sift("resolve", "2", "keep_mp3")
check(r.returncode == 0, "succeeds")
check(not os.path.exists(f"{MUSIC}/FLAC-damaged/Art2"), "damaged FLAC out of holding")
check(os.path.isfile(f"{MUSIC}/MP3/Art2/Alb2/01.mp3"), "MP3 stays")
check("2" not in load(conf["damaged"]), "damaged ledger cleared")
check(load(conf["returned"])["2"]["decision"] == "sift_keep_mp3", "recorded as kept MP3")
e2 = load(f"{STATE}/bin.json")["entries"][-1]
r = sift("undo", e2["id"])
check(r.returncode == 0 and snapshot() == before, "undo restores it")
check("2" in load(conf["damaged"]), "damaged ledger restored")

print("get a better FLAC")
write_queue()
open(API, "w").close()
r = sift("resolve", "1", "refetch")
check(r.returncode == 0, "succeeds")
check(not os.path.exists(f"{DATA}/music-flac/Art/Alb"), "FLAC in the bin")
check(os.path.isfile(f"{MUSIC}/MP3/Art/Alb/01.mp3"), "MP3 stays")
calls = [json.loads(l) for l in open(API)]
check(["flac", "PUT", "/album/monitor", {"albumIds": [1], "monitored": True}] in calls, "monitored again")

print("re-fetch a chosen release")
write_queue()
q0 = load(f"{STATE}/queue.json")
q0["items"][0]["releases"] = [{"release": "rel-a"}, {"release": "rel-b"}]
json.dump(q0, open(f"{STATE}/queue.json", "w"))
tone(f"{DATA}/music-flac/Art/Alb/01.flac", "flac") if not os.path.exists(f"{DATA}/music-flac/Art/Alb/01.flac") else None
open(API, "w").close()
r = sift("resolve", "1", "refetch", "1")
calls = [json.loads(l) for l in open(API)]
put = [c for c in calls if c[1] == "PUT" and c[2] == "/album/1"]
check(r.returncode == 0 and put and [x["monitored"] for x in put[0][3]["releases"]] == [False, True]
      and put[0][3]["anyReleaseOk"] is False, "the chosen release is selected in Lidarr-FLAC")
check(sift("resolve", "1", "refetch", "5", ok=False).returncode != 0, "a release index past the list is refused")
open(API, "w").close()
sift("undo", load(f"{STATE}/bin.json")["entries"][-1]["id"])
calls = [json.loads(l) for l in open(API)]
check(any(c[1] == "PUT" and c[2] == "/album/1" and [x["monitored"] for x in c[3]["releases"]] == [True, False] for c in calls),
      "undo selects the old release again")
check(any(c[1] == "PUT" and c[2] == "/album/1" and c[3]["anyReleaseOk"] is True for c in calls),
      "and turns any-release-OK back on")

print("refusals")
write_queue()
r = sift("resolve", "3", "keep_flac", ok=False)
check(r.returncode != 0 and os.path.isdir(f"{DATA}/music-flac/Art3/Shared"), "a decision the album does not allow is refused")
r = sift("resolve", "99", "keep_mp3", ok=False)
check(r.returncode != 0, "an album not in the queue is refused")
os.makedirs(f"{MUSIC}/FLAC/Art3/Shared")
json.dump({"items": [{**load(f"{STATE}/queue.json")["items"][2], "allowed": ["keep_flac"],
                      "_do": {"flac_dir": f"{DATA}/music-flac/Art3/Shared", "dest": f"{MUSIC}/FLAC/Art3/Shared",
                              "mp3_dirs": [], "mp3_id": None, "mbid": "mb-3", "hold": None}}]},
          open(f"{STATE}/queue.json", "w"))
r = sift("resolve", "3", "keep_flac", ok=False)
check(r.returncode != 0 and os.path.isfile(f"{DATA}/music-flac/Art3/Shared/01.flac"), "an existing destination is refused, nothing moved")
check("3" not in load(conf["migrated"], {}), "and nothing recorded")
os.rmdir(f"{MUSIC}/FLAC/Art3/Shared"); os.rmdir(f"{MUSIC}/FLAC/Art3")

print("watch")
write_queue()
open(API, "w").close()
r = sift("resolve", "2", "watch_off")
calls = [json.loads(l) for l in open(API)]
check(r.returncode == 0 and ["flac", "PUT", "/album/monitor", {"albumIds": [2], "monitored": False}] in calls, "watch off unmonitors")
check(load(conf["damaged"])["2"]["watch"] is False, "and is remembered")

print("approving staged decisions")
write_queue()
n_before = len(load(f"{STATE}/bin.json")["entries"])
r = sift("apply-staged", "1:keep_flac,99:keep_mp3,2:keep_mp3")
check(r.returncode == 0, "succeeds when some go ahead")
check(os.path.isfile(f"{MUSIC}/FLAC/Art/Alb/01.flac") and not os.path.exists(f"{MUSIC}/FLAC-damaged/Art2"), "both albums carried out")
check("skipped [99] album 99: no longer in the queue" in r.stdout and "done [1] keep_flac" in r.stdout, "an album gone from the queue is skipped and said")
entries = load(f"{STATE}/bin.json")["entries"]
check(len(entries) == n_before + 2, "each gets its own bin entry")
check(sift("apply-staged", "1:watch_on", ok=False).returncode != 0, "only album decisions can be staged")
check(sift("apply-staged", "1:keep_flac;ls", ok=False).returncode != 0, "a malformed list is refused")
for e in reversed(entries[n_before:]):
    sift("undo", e["id"])
check(os.path.isfile(f"{DATA}/music-flac/Art/Alb/01.flac") and os.path.isdir(f"{MUSIC}/FLAC-damaged/Art2"), "and each undoes on its own")

print("empty bin")
r = sift("empty-bin")
check(r.returncode == 0, "succeeds")
check(os.listdir(f"{DATA}/Sift-bin") == [], "bin emptied")
check(load(f"{STATE}/bin.json")["entries"] == [], "entries cleared")
check(os.path.isfile(f"{MUSIC}/MP3/Art/Alb/01.mp3") and os.path.isdir(f"{MUSIC}/FLAC"), "library untouched")
conf2 = {**conf, "bins": {MUSIC: f"{MUSIC}/FLAC", DATA: f"{DATA}/Sift-bin"}}
json.dump(conf2, open(f"{T}/conf.json", "w"))
r = sift("empty-bin", ok=False)
check(r.returncode != 0 and os.path.isdir(f"{MUSIC}/FLAC"), "refuses to empty a bin that is not named Sift-bin")

print("moves that go wrong")
json.dump(conf, open(f"{T}/conf.json", "w"))
tone(f"{DATA}/music-flac/Busy/Alb/01.flac", "flac")
tone(f"{MUSIC}/MP3/Busy/Alb/01.mp3", "libmp3lame")
open(f"{DATA}/music-flac/Busy/Alb/.fuse_hidden0001", "w").write("deleted but still open")
busy = {"id": 8, "artist": "Busy", "title": "Alb", "queue": "ready", "status": "retire",
        "allowed": ["keep_flac"], "_do": {"flac_dir": f"{DATA}/music-flac/Busy/Alb", "dest": f"{MUSIC}/FLAC/Busy/Alb",
        "mp3_dirs": [f"{MUSIC}/MP3/Busy/Alb"], "mp3_id": 18, "mbid": "mb-8", "hold": None, "foreign_ids": []}}
json.dump({"items": [busy]}, open(f"{STATE}/queue.json", "w"))
r = sift("resolve", "8", "keep_flac")
check(r.returncode == 0 and os.path.isfile(f"{MUSIC}/FLAC/Busy/Alb/01.flac"), "a .fuse_hidden leftover does not fail the move")
check(not os.path.exists(f"{MUSIC}/FLAC/Busy/Alb/.fuse_hidden0001"), "and is not copied into the library")

tone(f"{DATA}/music-flac/Stuck/Alb/01.flac", "flac")
tone(f"{DATA}/music-flac/Stuck/Alb/02.flac", "flac")
tone(f"{MUSIC}/MP3/Stuck/Alb/01.mp3", "libmp3lame")
os.chmod(f"{DATA}/music-flac/Stuck/Alb/02.flac", 0)
stuck = {**busy, "id": 9, "artist": "Stuck", "_do": {**busy["_do"], "flac_dir": f"{DATA}/music-flac/Stuck/Alb",
         "dest": f"{MUSIC}/FLAC/Stuck/Alb", "mp3_dirs": [f"{MUSIC}/MP3/Stuck/Alb"], "mp3_id": 19, "mbid": "mb-9"}}
json.dump({"items": [stuck]}, open(f"{STATE}/queue.json", "w"))
migrated_before = load(conf["migrated"], {})
r = sift("resolve", "9", "keep_flac", ok=False)
os.chmod(f"{DATA}/music-flac/Stuck/Alb/02.flac", 0o644)
check(r.returncode != 0, "a move that cannot finish fails")
check(sorted(os.listdir(f"{DATA}/music-flac/Stuck/Alb")) == ["01.flac", "02.flac"], "every file is back in the source")
check(not os.path.exists(f"{MUSIC}/FLAC/Stuck"), "nothing is left in the library")
check(os.path.isfile(f"{MUSIC}/MP3/Stuck/Alb/01.mp3") and load(conf["migrated"], {}) == migrated_before, "MP3 and ledger untouched")

print("track tools")
json.dump(conf, open(f"{T}/conf.json", "w"))
tone(f"{DATA}/music-flac/Tools/Alb/Tools - Alb - 01 - One.flac", "flac")
tone(f"{DATA}/music-flac/Tools/Alb/Tools - Alb - 02 - Three.flac", "flac")
tone(f"{DATA}/music-flac/Tools/Alb/Tools - Alb - 03 - Two.flac", "flac")
tone(f"{DATA}/music-flac/Tools/Alb/Tools - Alb - 04 - Two again.flac", "flac")
for n in (1, 2, 3):
    tone(f"{MUSIC}/MP3/Tools/Alb/0{n}.mp3", "libmp3lame")
import mutagen
d = f"{DATA}/music-flac/Tools/Alb"
names = sorted(os.listdir(d))
for n, name in enumerate(names, 1):
    m = mutagen.File(f"{d}/{name}", easy=True); m["tracknumber"] = str(n); m.save()
tool_item = {"id": 5, "artist": "Tools", "title": "Alb", "queue": "different", "status": "unconfirmed",
    "_status": "unconfirmed", "_reasons": ["1 MP3 track doesn't match by fingerprint"],
    "allowed": ["keep_flac", "keep_mp3", "refetch", "watch"], "watch": True, "reorder": True,
    "pairs": [{"m": 0, "f": 0, "sim": .97, "same": True}, {"m": 1, "f": 2, "sim": .97, "same": True},
              {"m": 2, "f": 3, "sim": .6, "same": False}],
    "_do": {"flac_dir": d, "dest": f"{MUSIC}/FLAC/Tools/Alb", "mp3_dirs": [f"{MUSIC}/MP3/Tools/Alb"],
            "mp3_id": 15, "mbid": "mb-5", "hold": None, "foreign_ids": [77]},
    "_files": {"flac": [f"{d}/{x}" for x in names], "mp3": [f"{MUSIC}/MP3/Tools/Alb/0{n}.mp3" for n in (1, 2, 3)]}}
json.dump({"items": [tool_item]}, open(f"{STATE}/queue.json", "w"))
qi = lambda: load(f"{STATE}/queue.json")["items"][0]

r = sift("pair", "5", "2", "1")
item = qi()
check(r.returncode == 0 and item["pairs"][2] == {"m": 2, "f": 1, "sim": None, "same": True, "manual": True}, "pair by hand is recorded")
check(item["queue"] == "ready" and "set by hand" in " ".join(item["reasons"]), "an album confirmed by hand moves to Ready")
check(load(f"{STATE}/overrides.json")["5"]["pairs"] == [{"mp3": "03.mp3", "flac": names[1]}], "stored by filename")
r = sift("unpair", "5", "2")
check(r.returncode == 0 and qi()["queue"] == "different" and "5" not in load(f"{STATE}/overrides.json"), "unpair puts it back")

sift("pair", "5", "2", "1")
r = sift("reorder", "5", "0,2,1,3")
after = sorted(os.listdir(d))
check(r.returncode == 0 and after == ["Tools - Alb - 01 - One.flac", "Tools - Alb - 02 - Two.flac",
      "Tools - Alb - 03 - Three.flac", "Tools - Alb - 04 - Two again.flac"], "reorder renames files")
check(mutagen.File(f"{d}/Tools - Alb - 02 - Two.flac", easy=True)["tracknumber"] == ["2"], "and renumbers tags")
check(load(f"{STATE}/overrides.json")["5"]["pairs"][0]["flac"] == "Tools - Alb - 03 - Three.flac", "hand pairs follow the rename")
check(sift("reorder", "5", "0,0,1,2", ok=False).returncode != 0, "an order that repeats a track is refused")
re_entry = load(f"{STATE}/bin.json")["entries"][-1]
r = sift("undo", re_entry["id"])
check(r.returncode == 0 and sorted(os.listdir(d)) == names, "undo restores the names")
check(mutagen.File(f"{d}/{names[1]}", easy=True)["tracknumber"] == ["2"], "and the tags")
check(load(f"{STATE}/overrides.json")["5"]["pairs"][0]["flac"] == names[1], "and the hand pairs")

json.dump({"items": [tool_item]}, open(f"{STATE}/queue.json", "w"))
r = sift("bin-track", "5", "3")
bt = load(f"{STATE}/bin.json")["entries"][-1]
check(r.returncode == 0 and not os.path.exists(f"{d}/{names[3]}")
      and os.path.isfile(f"{DATA}/Sift-bin/{bt['id']}/music-flac/Tools/Alb/{names[3]}"), "a single track goes to the bin")
r = sift("undo", bt["id"])
check(r.returncode == 0 and os.path.isfile(f"{d}/{names[3]}"), "and comes back on undo")
check(sift("bin-track", "5", "9", ok=False).returncode != 0, "a track index past the end is refused")

json.dump({"items": [tool_item]}, open(f"{STATE}/queue.json", "w"))
r = sift("one-album", "5", "on")
check(r.returncode == 0 and load(f"{STATE}/overrides.json")["5"]["one_album"] is True, "one album is recorded")
json.dump({"items": [{**tool_item, "one_album": True}]}, open(f"{STATE}/queue.json", "w"))
open(API, "w").close()
r = sift("resolve", "5", "keep_mp3")
calls = [json.loads(l) for l in open(API)]
check(r.returncode == 0 and ["flac", "PUT", "/album/monitor", {"albumIds": [77], "monitored": False}] in calls,
      "deciding a one-album folder unmonitors the entry that held its stray tracks")

print("measuring")
# stand-ins for the calibration: broadband noise as a genuine CD rip, and the same noise
# through a 128 kbps MP3 and back to FLAC, which is what a converted download is
os.environ.update({"SIFT_STATE": STATE, "SIFT_CONF": f"{T}/conf.json"})
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
json.dump(conf, open(f"{T}/conf.json", "w"))
import sift as S
import urllib.error
S.fm.CACHE = f"{T}/cache.json"                     # never the real check cache
M = f"{T}/measure"
os.makedirs(M, exist_ok=True)
noise = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anoisesrc=d=8:c=pink:r=44100:a=0.3"]
subprocess.run(noise + [f"{M}/real.flac"], check=True)
subprocess.run(noise + ["-af", "volume=-6dB", f"{M}/quiet.flac"], check=True)
subprocess.run(["ffmpeg", "-v", "error", "-i", f"{M}/real.flac", "-b:a", "128k", "-cutoff", "16000", f"{M}/lossy.mp3"], check=True)
subprocess.run(["ffmpeg", "-v", "error", "-i", f"{M}/lossy.mp3", f"{M}/fake.flac"], check=True)
# a tape-like recording: the same noise fading out gently, over kilohertz, from 6 kHz
subprocess.run(noise + ["-af", "lowpass=f=6000,lowpass=f=6000,lowpass=f=6000", f"{M}/tape.flac"], check=True)
real, fake, quiet, tape = (S.measure(f"{M}/{n}.flac") for n in ("real", "fake", "quiet", "tape"))
check(real["cutoff"] > 21000, f"a genuine FLAC reaches the top ({real['cutoff']} Hz)")
check(fake["cutoff"] < S.SUSPECT_HZ, f"a FLAC made from an MP3 stops short ({fake['cutoff']} Hz)")
check(real["lufs"] is not None and abs(real["lufs"] - quiet["lufs"] - 6) < 0.5,
      f"loudness measured ({real['lufs']} and {quiet['lufs']} LUFS)")
check(S.fm.file_entry(f"{M}/fake.flac")["cutoff"] == fake["cutoff"], "and cached with the file")
check(S.stops_short(fake), f"an MP3's lowpass is a sharp edge ({fake['edge']})")
check(S.stops_below(tape["cutoff"]) and not S.stops_short(tape),
      f"a gentle roll-off is not ({tape['cutoff']} Hz, edge {tape['edge']})")
e = S.fm.file_entry(f"{M}/fake.flac"); del e["edge"]
check(S.measure(f"{M}/fake.flac").get("edge") == fake["edge"], "a short track cached before the edge was measured is measured again")

tr = lambda c, edge=0.5: {"name": "x", "cutoff": c, "edge": edge}
sus = {"flac": {"tracks": [tr(16000), tr(16100), tr(22050)]}, "mp3": {"tracks": [tr(16000)]},
       "reasons": ["Every track matches"], "_reasons": ["Every track matches"]}
S.suspect(sus)
check(sus["suspect"] == {"low": 2, "of": 3, "hz": 16100, "mp3_hz": 16000} and "converted MP3" in sus["reasons"][0],
      "an album whose FLAC tracks mostly stop short is flagged")
ok_album = {"flac": {"tracks": [tr(16000), tr(22050), tr(22050)]}, "mp3": None, "reasons": [], "_reasons": []}
check(S.suspect(ok_album)["suspect"] is None, "one short track is not enough")
faded = {"flac": {"tracks": [tr(9000, 0.06), tr(13000, 0.08), tr(16000)]}, "mp3": None, "reasons": [], "_reasons": []}
check(S.suspect(faded)["suspect"] is None, "tracks that fade out gently are not counted")
over = {**sus, "id": 40, "queue": "ready", "_status": "retire", "pairs": [{"m": 0, "f": 0, "sim": .9, "same": True}],
        "_files": {"flac": ["a.flac"], "mp3": ["a.mp3"]}}
check(S.apply_overrides(over, None)["queue"] == "suspect", "a suspect album never lands in Ready")

print("diagnosis")
def diag_item(mp3_secs, flac_secs, pairs, queue="lineup", status="keep_mp3", shared=False):
    t = lambda k, secs, side: {"name": f"{side}{k}", "title": f"T{k}", "secs": secs}
    return {"id": 50, "queue": queue, "_status": status, "_reasons": ["r"], "reasons": ["r"],
            "allowed": ["keep_mp3", "refetch", "watch"],
            "mp3": {"tracks": [t(k, x, "m") for k, x in enumerate(mp3_secs)]},
            "flac": {"tracks": [t(k, x, "f") for k, x in enumerate(flac_secs)]},
            "pairs": pairs, "_do": {"shared_ok": shared, "mp3_id": 1},
            "_files": {"flac": [f"f{k}" for k in range(len(flac_secs))], "mp3": [f"m{k}" for k in range(len(mp3_secs))]}}
P = lambda m, f, same=True: {"m": m, "f": f, "sim": .9 if same else .5, "same": same}
dg = S.apply_overrides(diag_item([100, 200], [100, 200], [P(0, 0), P(1, 1)], shared=True), None)
check(dg["diagnosis"]["kind"] == "shared" and dg["allowed"][0] == "keep_flac",
      "a shared MP3 folder whose every file matches opens Keep FLAC")
dg = S.apply_overrides(diag_item([100, 200], [100, 200], [P(0, 0), P(1, None, False)], shared=True), None)
check("keep_flac" not in dg["allowed"], "but not while a file in it is unmatched")
dg = S.apply_overrides(diag_item([100, 200, 300], [100, 200], [P(0, 0), P(1, 1), P(2, None, False)]), None)
check(dg["diagnosis"]["kind"] == "missing" and "T2" in dg["diagnosis"]["text"] and dg["diagnosis"]["suggest"] == "refetch",
      "a FLAC short of tracks names them and suggests a re-fetch")
dg = S.apply_overrides(diag_item([100, 200], [100, 260], [P(0, 0), P(1, 1)]), None)
check(dg["diagnosis"]["kind"] == "edits" and "+60 s" in dg["diagnosis"]["text"], "matching tracks of different lengths are called edits")
dg = S.apply_overrides(diag_item([100, 200, 300, 400], [100, 200, 300, 401], [P(0, 0), P(1, 1), P(2, 2), P(3, None, False)],
                                 queue="different", status="unconfirmed"), None)
check(dg["diagnosis"]["kind"] == "pair" and dg["diagnosis"]["suggest"] == "pair", "an unmatched track with a same-length spare suggests pairing")
dupe = diag_item([100, 200, 300], [100], [P(0, 0), P(1, None, False), P(2, None, False)], queue="dupes", status="dupe")
dupe["allowed"] = ["keep_flac", "keep_mp3"]
dg = S.apply_overrides(dupe, None)
check(dg["diagnosis"]["kind"] == "missing" and dg["diagnosis"]["suggest"] == "keep_mp3",
      "a duplicate whose FLAC is missing tracks suggests keeping the MP3, not a re-fetch it can't have")
other = diag_item([100, 200], [150, 250], [P(0, None, False), P(1, None, False)], queue="dupes", status="dupe")
other["allowed"] = ["keep_flac", "keep_mp3"]
check(S.apply_overrides(other, None)["diagnosis"]["suggest"] is None, "and suggests nothing when it can't take the suggestion")

print("what an album with no MP3 may be decided")
lone_plan = {"status": "no_mp3", "notes": [], "flac_files": [], "mp3_files": [],
             "flac_dir": f"{DATA}/music-flac/Art4/Lone", "dest": f"{MUSIC}/FLAC/Art4/Lone",
             "mbid": "mb-4", "flac_id": 4, "artist": "Art4", "title": "Lone", "monitored": False}
S.CONF["flac_db"] = f"file:{T}/none.db?mode=ro"        # never the real Lidarr database
lone = S.item_from_plan(lone_plan, None)
S._releases.clear()                                    # the release test below reads its own
check(lone["queue"] == "ready" and lone["allowed"] == ["keep_flac", "bin_album", "refetch", "watch"],
      "Put in the bin stands in for the Keep MP3 it can't have")

print("a refetched library album is checked against the copy it replaced")
tone(f"{DATA}/music-flac/Again/Alb/01.flac", "flac")
tone(f"{MUSIC}/Sift-bin/old1/MP3-superseded/Again/Alb/01.mp3", "libmp3lame")
tone(f"{MUSIC}/Sift-bin/rf1/FLAC/Again/Alb/01.flac", "flac")
json.dump({"entries": [{"id": "old1", "at": "2026-09-16T20:00:00", "decision": "adopted", "label": "x", "ops": [
    {"op": "move", "from": f"{MUSIC}/MP3-superseded", "to": f"{MUSIC}/Sift-bin/old1/MP3-superseded"}]}]},
    open(S.BIN, "w"))
S.CONF["quarantine"] = f"{MUSIC}/MP3-superseded"
json.dump({"30": {"at": "2026-09-21T12:52:00", "mp3_dirs": [f"{MUSIC}/MP3/Again/Alb"],
                  "old_flac": f"{MUSIC}/Sift-bin/rf1/FLAC/Again/Alb"}}, open(S.CONF["refetched"], "w"))
again_plan = {**lone_plan, "flac_id": 30, "artist": "Again", "title": "Alb", "mbid": "mb-30",
              "flac_dir": f"{DATA}/music-flac/Again/Alb", "dest": f"{MUSIC}/FLAC/Again/Alb",
              "flac_files": [f"{DATA}/music-flac/Again/Alb/01.flac"]}
real_match, compared = S.fm.match_tracks, []
def fake_match(ref, flac, same=True):
    compared.append(ref)
    return [{"m": 0, "f": 0, "mp3": os.path.basename(ref[0]), "sim": 1, "same": same}]
S.fm.match_tracks = fake_match
ag = S.item_from_plan(dict(again_plan), None)
check(ag["queue"] == "ready" and ag["status"] == "refetched" and ag["refetched"]["checked"]
      and compared[-1] == [f"{MUSIC}/Sift-bin/old1/MP3-superseded/Again/Alb/01.mp3"]
      and "keep_flac" in ag["allowed"] and "bin_album" in ag["allowed"],
      "matched against the MP3 it first replaced, found in the bin, it is Ready and not badged as having no MP3")
shutil.rmtree(f"{MUSIC}/Sift-bin/old1")
ag = S.item_from_plan(dict(again_plan), None)
check(ag["status"] == "refetched" and compared[-1] == [f"{MUSIC}/Sift-bin/rf1/FLAC/Again/Alb/01.flac"],
      "with that MP3 gone, against the library FLAC it replaced")
S.fm.match_tracks = lambda ref, flac: fake_match(ref, flac, same=False)
ag = S.item_from_plan(dict(again_plan), None)
check(ag["queue"] == "different" and any("no fingerprint match" in r for r in ag["reasons"]), "a copy that doesn't match goes to Different")
shutil.rmtree(f"{MUSIC}/Sift-bin/rf1")
ag = S.item_from_plan(dict(again_plan), None)
check(ag["status"] == "no_mp3" and ag["queue"] == "ready" and ag["refetched"] == {"on": "2026-09-21T12:52:00", "checked": False}
      and any("nothing to compare" in r for r in ag["reasons"]), "with both copies gone it waits to be decided on its own, still badged Refetched")
S.fm.match_tracks = real_match
os.remove(S.CONF["refetched"]); os.remove(S.BIN)
shutil.rmtree(f"{DATA}/music-flac/Again")
S._releases.clear()

print("shared MP3 folder, Keep FLAC")
tone(f"{DATA}/music-flac/Shared2/Alb/01.flac", "flac")
tone(f"{MUSIC}/MP3/Shared2/Alb/01.mp3", "libmp3lame")
sh = {"id": 51, "artist": "Shared2", "title": "Alb", "queue": "lineup", "status": "keep_mp3",
      "allowed": ["keep_flac", "keep_mp3"], "_do": {"flac_dir": f"{DATA}/music-flac/Shared2/Alb",
      "dest": f"{MUSIC}/FLAC/Shared2/Alb", "mp3_dirs": [f"{MUSIC}/MP3/Shared2/Alb"], "mp3_id": 61, "mbid": "mb-51",
      "hold": None, "foreign_ids": [], "shared_ok": True, "mp3_foreign_ids": [62]}}
json.dump({"items": [sh]}, open(f"{STATE}/queue.json", "w"))
open(API, "w").close()
r = sift("resolve", "51", "keep_flac")
calls = [json.loads(l) for l in open(API)]
check(r.returncode == 0 and ["mp3", "PUT", "/album/monitor", {"albumIds": [62], "monitored": False}] in calls,
      "Keep FLAC also unmonitors the MP3 entry that held some of the folder")
sift("undo", load(f"{STATE}/bin.json")["entries"][-1]["id"])

print("where it came from")
import sqlite3
tdb = f"{T}/transfers.db"
c = sqlite3.connect(tdb)
c.executescript("""create table Transfers (Username, Direction, Filename, State, EndedAt);
insert into Transfers values ('baduser', 'Download', 'music\\Zed - Blue (2001) [FLAC]\\01 One.flac', 48, '2026-09-01');
insert into Transfers values ('other', 'Download', 'share\\Zed\\Blue\\01 One.flac', 80, '2026-09-02');
insert into Transfers values ('gooduser', 'Download', 'share\\Quill\\Green\\01.flac', 48, '2026-09-03');""")
c.commit()
cfg = f"{T}/soularr.ini"
open(cfg, "w").write("[Search Settings]\nignored_users = someone\nsearch_type = x\n")
S.CONF.update(transfers_db=f"file:{tdb}?mode=ro", soularr_config=cfg)
src = S.add_sources([{"id": 1, "artist": "Zed", "title": "Blue", "queue": "suspect", "flac": {"tracks": []}},
                     {"id": 2, "artist": "Quill", "title": "Green", "queue": "ready", "flac": {"tracks": []}}])
check(src[0]["source"] == {"user": "baduser", "albums": 1, "bad": 1, "blocked": False}, "a finished download names its user, not a cancelled one")
check(src[1]["source"]["user"] == "gooduser", "found by the artist folder above the album too")
sq, w = S.fm.squash, S.words
remix = "Perel - Matrix (Sofia Kourtesis Remix)"
check(not S.source_match(sq("Sofia Kourtesis"), sq("Sofia Kourtesis"), sq(remix), w(remix), w("Sofia Kourtesis"))
      and S.source_match(sq("Sofia Kourtesis"), sq("Sofia Kourtesis"), sq("Sofia Kourtesis - Sofia Kourtesis (BARN058) FLAC"), w(""), w("Sofia Kourtesis")),
      "a self-titled album needs the name twice, so a remix folder isn't its source")
check(not S.source_match(sq("Angel 1"), sq("Fy"), sq("Angel 1 Fyodor Live"), w("Fyodor Live"), w("Fy"))
      and S.source_match(sq("Angel 1"), sq("Fy"), sq("Angel 1 - Fy [FLAC]"), w("Angel 1 - Fy [FLAC]"), w("Fy")),
      "a short title must be a whole word in the folder's name")
json.dump(conf, open(f"{T}/conf.json", "w"))
json.dump({**conf, "soularr_config": cfg}, open(f"{T}/conf.json", "w"))
json.dump({"items": [{"id": 1, "artist": "Zed", "title": "Blue", "queue": "suspect", "source": src[0]["source"], "_do": {}}]},
          open(f"{STATE}/queue.json", "w"))
r = sift("block-user", "1")
check(r.returncode == 0 and "ignored_users = someone,baduser\n" in open(cfg).read() and "search_type = x" in open(cfg).read(),
      "Block adds them to Soularr's ignored users, leaving the rest")
sift("undo", load(f"{STATE}/bin.json")["entries"][-1]["id"])
check("ignored_users = someone\n" in open(cfg).read(), "and undo takes them off again")
json.dump(conf, open(f"{T}/conf.json", "w"))

print("release details")
import sqlite3
db = f"{T}/lidarr.db"
c = sqlite3.connect(db)
c.executescript("""
create table Albums (Id, ForeignAlbumId, ReleaseDate, AlbumType);
create table AlbumReleases (Id, AlbumId, ForeignReleaseId, Title, Disambiguation, ReleaseDate, Label, Country, Media, TrackCount, Status, Monitored);
create table Tracks (Id, AlbumReleaseId, TrackFileId);
insert into Albums values (7, 'rg-1', '1971-05-10 00:00:00Z', 'Album');
insert into AlbumReleases values (1, 7, 'rel-selected', 'Alb', '', '1971-05-10', '["Cotillion"]', '["United States"]', '[{"format":"Vinyl"}]', 9, 'Official', 1);
insert into AlbumReleases values (2, 7, 'rel-imported', 'Alb', 'remaster', '2012-01-01', '["Rhino"]', '["Europe"]', '[{"format":"CD"}]', 9, 'Official', 0);
insert into Tracks values (1, 2, 55);
""")
c.commit()
S.CONF["flac_db"] = f"file:{db}?mode=ro"
d = S.details("flac", 7, [f"{MUSIC}/MP3/Art/Alb/01.mp3"])
check(d["release"] == "rel-imported" and d["date"] == "2012-01-01" and d["label"] == "Rhino"
      and d["title"] == "Alb (remaster)" and d["original"] == "1971-05-10" and d["format"] == "CD",
      "the release the files were imported as, over the selected one")
check(isinstance(d["tags"], dict), "and the file's tags")

print("library duplicates")
tone(f"{MUSIC}/FLAC/Dupe Band/Twice/01.flac", "flac")
tone(f"{MUSIC}/FLAC/Dupe Band/Twice/02.flac", "flac")
tone(f"{MUSIC}/MP3/The Dupe Band/Twice (1999)/01.mp3", "libmp3lame")
tone(f"{MUSIC}/MP3/The Dupe Band/Twice (1999)/02.mp3", "libmp3lame")
tone(f"{MUSIC}/FLAC/Solo/Only FLAC/01.flac", "flac")
found = [f for f in S.find_dupes(set()) if f["artist"] == "Dupe Band"]
check(len(found) == 1 and found[0]["mp3_dirs"] == [f"{MUSIC}/MP3/The Dupe Band/Twice (1999)"],
      "a FLAC library album with an MP3 folder of the same name is found")
check(not any(f["artist"] == "Solo" for f in S.find_dupes(set())), "an album only in FLAC is not")
check(not any(f["artist"] == "Dupe Band" for f in S.find_dupes({f"{MUSIC}/FLAC/Dupe Band/Twice"})),
      "a folder the review queue already covers is left to it")
# the two Lidarrs, as far as duplicates read them
import sqlite3
for name, sql in (("mp3", "create table Albums (Id, Title); insert into Albums values (31, 'Twice'), (32, 'Something Else');"),
                  ("flac", """create table Albums (Id, Title, ArtistMetadataId, Monitored); create table ArtistMetadata (Id, Name);
                              insert into ArtistMetadata values (1, 'Dupe Band'); insert into Albums values (4400, 'Twice', 1, 0);""")):
    c = sqlite3.connect(f"{T}/dupe-{name}.db"); c.executescript(sql); c.commit(); c.close()
    S.CONF[f"{name}_db"] = f"file:{T}/dupe-{name}.db?mode=ro"
S._mp3_titles = S._flac_titles = None
mp3s = [f"{MUSIC}/MP3/The Dupe Band/Twice (1999)/01.mp3", f"{MUSIC}/MP3/The Dupe Band/Twice (1999)/02.mp3"]
dupe = S.item_from_dupe(found[0], {p: 31 for p in mp3s})
check(dupe["queue"] == "dupes" and dupe["id"] >= S.DUPE_BASE and set(dupe["allowed"]) == {"keep_flac", "keep_mp3", "refetch"},
      "it becomes a Library duplicates item")
check(dupe["_do"]["mp3_id"] == 31 and len(dupe["pairs"]) == 2, "with the MP3 Lidarr album and track pairs")
check(dupe["_do"]["flac_album"] == 4400 and dupe["lidarr_flac"] == {"monitored": False}, "and the Lidarr-FLAC album of the same name")
check(S.item_from_dupe(found[0], {p: 32 for p in mp3s})["_do"]["mp3_id"] is None,
      "an MP3 Lidarr album of another name is not taken for it")
S._flac_titles = None
S.CONF["flac_db"] = f"file:{T}/missing.db?mode=ro"
lonely = S.item_from_dupe(found[0], {})
check(lonely["_do"]["flac_album"] is None and lonely["lidarr_flac"] is None and "refetch" in lonely["allowed"],
      "without a Lidarr-FLAC album, Get a better FLAC is still offered")
json.dump({"items": [dupe]}, open(f"{STATE}/queue.json", "w"))
before_dupe = snapshot()
open(API, "w").close()
r = sift("resolve", str(dupe["id"]), "keep_flac")
calls = [json.loads(l) for l in open(API)]
check(r.returncode == 0 and os.path.isfile(f"{MUSIC}/FLAC/Dupe Band/Twice/01.flac")
      and not os.path.exists(f"{MUSIC}/MP3/The Dupe Band"), "Keep FLAC bins the MP3 and leaves the FLAC")
check(["mp3", "PUT", "/album/monitor", {"albumIds": [31], "monitored": False}] in calls
      and not any(c[0] == "flac" and c[2].startswith("/album") for c in calls), "and unmonitors only the MP3")
de = load(f"{STATE}/bin.json")["entries"][-1]
r = sift("undo", de["id"])
check(r.returncode == 0 and snapshot() == before_dupe, "undo puts the MP3 back")
json.dump({"items": [dupe]}, open(f"{STATE}/queue.json", "w"))
r = sift("resolve", str(dupe["id"]), "keep_mp3")
check(r.returncode == 0 and not os.path.exists(f"{MUSIC}/FLAC/Dupe Band")
      and os.path.isfile(f"{MUSIC}/MP3/The Dupe Band/Twice (1999)/01.mp3"), "Keep MP3 bins the FLAC")
check(os.path.isdir(f"{MUSIC}/FLAC"), "the FLAC library root stays")
sift("undo", load(f"{STATE}/bin.json")["entries"][-1]["id"])
check(snapshot() == before_dupe, "and undo restores it")
json.dump({"items": [dupe]}, open(f"{STATE}/queue.json", "w"))
open(API, "w").close()
r = sift("resolve", str(dupe["id"]), "refetch")
calls = [json.loads(l) for l in open(API)]
check(r.returncode == 0 and not os.path.exists(f"{MUSIC}/FLAC/Dupe Band")
      and os.path.isfile(f"{MUSIC}/MP3/The Dupe Band/Twice (1999)/01.mp3"), "Get a better FLAC bins the FLAC and keeps the MP3")
check(["flac", "PUT", "/album/monitor", {"albumIds": [4400], "monitored": True}] in calls, "and monitors the album in Lidarr-FLAC")
open(API, "w").close()
sift("undo", load(f"{STATE}/bin.json")["entries"][-1]["id"])
calls = [json.loads(l) for l in open(API)]
check(snapshot() == before_dupe and any(c[0] == "flac" and c[2] == "/album/monitor" for c in calls), "undo restores the FLAC and the monitoring")
json.dump({"items": [lonely]}, open(f"{STATE}/queue.json", "w"))
open(API, "w").close()
r = sift("resolve", str(lonely["id"]), "refetch")
check(r.returncode == 0 and not os.path.exists(f"{MUSIC}/FLAC/Dupe Band")
      and not any("/album" in c for c in open(API)), "without a Lidarr-FLAC album it only bins the FLAC")
sift("undo", load(f"{STATE}/bin.json")["entries"][-1]["id"])

print("several albums at once")
json.dump(conf, open(f"{T}/conf.json", "w"))
write_queue()
for i in (1, 2):
    if not os.path.exists(f"{DATA}/music-flac/Art/Alb/0{i}.flac"):
        tone(f"{DATA}/music-flac/Art/Alb/0{i}.flac", "flac")
r = sift("resolve-many", "keep_mp3", "1,3,2")
entries = load(f"{STATE}/bin.json")["entries"]
check(r.returncode == 0 and {e["album_id"] for e in entries[-3:]} == {1, 2, 3}, "each album gets its own bin entry")
write_queue()
r = sift("resolve-many", "keep_flac", "1,3")
hist = load(f"{STATE}/history.json", {})
check(r.returncode == 0 and any(f["album_id"] == 3 for f in hist.get("failed", [])),
      "an album that can't take the decision is recorded as failed")
check(sift("resolve-many", "rm", "1", ok=False).returncode != 0, "an unknown decision is refused")
check(sift("resolve-many", "keep_mp3", "1;2", ok=False).returncode != 0, "ids must be integers")
last = load(f"{STATE}/bin.json")["entries"][-1]
sift("undo", last["id"])
check(any(u["id"] == last["id"] for u in load(f"{STATE}/history.json")["undone"]), "undo is kept in the history")
n_before = len(load(f"{STATE}/bin.json")["entries"])
sift("empty-bin")
em = load(f"{STATE}/history.json")["emptied"][-1]
check(len(em["entries"]) == n_before and em["bytes"] > 0 and "ops" not in em["entries"][0],
      "emptying records what went and how much, without paths")

print("jot")
import http.server, threading, hmac as _hmac, hashlib as _hashlib, base64 as _b64
got = []


class Jot(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        got.append((self.headers["Cookie"], json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        self.send_response(201); self.end_headers(); self.wfile.write(b"{}")

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(("127.0.0.1", 0), Jot)
threading.Thread(target=srv.serve_forever, daemon=True).start()
json.dump({"secret": "abc123"}, open(f"{T}/jotauth.json", "w"))
S.CONF.update(jot_url=f"http://127.0.0.1:{srv.server_port}/api/jot", jot_auth=f"{T}/jotauth.json")
S.NOTIFY = f"{T}/notify.json"
q = lambda i, queue: {"id": i, "artist": f"A{i}", "title": "T", "queue": queue}
S.notify([q(1, "ready"), q(2, "lineup")])
check(not got and load(S.NOTIFY)["told"] == [1, 2], "the first check only records what is already waiting")
S.notify([q(1, "ready"), q(2, "lineup"), q(3, "ready"), q(4, "ready"), q(5, "damaged"), q(6, "arriving")])
check(len(got) == 1 and got[0][1]["subject"] == "Sift: 2 ready, 1 damaged", f"new albums are jotted ({got and got[0][1]['subject']})")
payload, mac = got[0][0].split("=", 1)[1].split(".")
want = _b64.urlsafe_b64encode(_hmac.new(b"abc123", payload.encode(), _hashlib.sha256).digest()).rstrip(b"=").decode()
check(got[0][0].startswith("mdedit_sid=") and mac == want, "with a session cookie signed as JotScribe signs one")
S.notify([q(1, "ready"), q(7, "ready")])
check(len(got) == 1, "at most once a day")
st = load(S.NOTIFY); st["sent"] = "2000-01-01T00:00:00"; json.dump(st, open(S.NOTIFY, "w"))
S.notify([q(1, "ready"), q(2, "lineup"), q(3, "ready"), q(4, "ready"), q(5, "damaged")])
check(len(got) == 1, "and only when something new has arrived")
S.notify([q(1, "ready"), q(7, "ready")])
check(len(got) == 2 and got[1][1]["subject"] == "Sift: 1 ready", "the next day, the next arrival is told")
print("digest")
S.HISTORY, S.BIN, S.SETTINGS = f"{T}/h.json", f"{T}/b.json", f"{T}/settings.json"
json.dump({"entries": [{"id": "rf", "at": "2026-09-01T10:00:00", "decision": "refetch", "album_id": 8, "bytes": 0},
                       {"id": "old", "at": "2000-01-01T10:00:00", "decision": "keep_flac", "album_id": 9, "bytes": 3e9}]},
          open(S.BIN, "w"))
json.dump({"retention_days": 30}, open(S.SETTINGS, "w"))
st = load(S.NOTIFY); st["sent"] = "2000-01-01T00:00:00"; json.dump(st, open(S.NOTIFY, "w"))
back = {**q(8, "ready"), "first_seen": "2026-09-10T10:00:00"}
S.notify([q(1, "ready"), q(7, "ready"), back])
body = got[-1][1]["body"]
check("A8 — T came back better: now Ready" in body, "a re-fetched album that came back is reported, with how it fared")
check("Bin: 3.0 GB is over 30 days old." in body, "and how much of the bin is past the retention setting")
st = load(S.NOTIFY); st["sent"] = "2000-01-01T00:00:00"; json.dump(st, open(S.NOTIFY, "w"))
S.notify([q(1, "ready"), q(7, "ready"), back, q(10, "suspect")])
check(got[-1][1]["subject"] == "Sift: 1 suspect" and "came back" not in got[-1][1]["body"], "a re-fetch is only reported once")
srv.shutdown()

print("library health")
json.dump(conf, open(f"{T}/conf.json", "w"))
S.CONF.update(conf)
S.HEALTH = f"{STATE}/health.json"
os.makedirs(f"{MUSIC}/FLAC/Well/Fine", exist_ok=True); shutil.copy(f"{M}/real.flac", f"{MUSIC}/FLAC/Well/Fine/01.flac")
os.makedirs(f"{MUSIC}/FLAC/Fake/Copy", exist_ok=True)
for n in (1, 2):
    shutil.copy(f"{M}/fake.flac", f"{MUSIC}/FLAC/Fake/Copy/0{n}.flac")
for x in ("Art", "Art3", "Busy", "Stuck", "Tools", "Dupe Band", "Solo"):
    shutil.rmtree(f"{MUSIC}/FLAC/{x}", ignore_errors=True)
os.makedirs(f"{MUSIC}/FLAC/Stray/Empty", exist_ok=True); open(f"{MUSIC}/FLAC/Stray/Empty/._.DS_Store", "w").write("x")
bin_before = open(S.BIN).read() if os.path.exists(S.BIN) else None
b = json.loads(bin_before or '{"entries": []}')
b["entries"].append({"decision": "keep_download", "at": "2026-11-04T10:00:00", "label": "Fake — Copy", "id": "old-keep",
                     "ops": [{"op": "move", "from": f"{T}/dl/Copy", "to": f"{MUSIC}/FLAC/Fake/Copy"}]})
json.dump(b, open(S.BIN, "w"))
S.added.add("Stray", "Empty", "hand", f"{MUSIC}/FLAC/Stray/Empty", path=S.ADDED)   # listed before the FLAC check
S.health(5)
step = next(e for e in load(S.BIN)["entries"] if e.get("id") == "old-keep")["ops"][-1]
check(step["op"] == "added" and step["id"] == next(e["id"] for e in json.load(open(S.ADDED)) if e["_dest"] == f"{MUSIC}/FLAC/Fake/Copy"),
      "an older Keep as is caught up by the nightly check gets an Undo step for its Recently added entry")
open(S.BIN, "w").write(bin_before) if bin_before is not None else os.remove(S.BIN)
hr = load(S.HEALTH)["albums"]
check(any(e["_dest"] == f"{MUSIC}/FLAC/Well/Fine" and e["how"] == "hand" for e in json.load(open(S.ADDED))),
      "the nightly check puts a folder copied in outside Sift on Recently added")
check(all(e["_dest"] != f"{MUSIC}/FLAC/Stray/Empty" for e in json.load(open(S.ADDED))), "and takes off a folder with no FLAC in it, listed before")
os.remove(S.ADDED); S.ARRIVED.clear()
S.added.SINCE = "2999-01-01"                  # the later health runs list no test folders
check(hr[f"{MUSIC}/FLAC/Fake/Copy"]["low"] == 2 and hr[f"{MUSIC}/FLAC/Well/Fine"]["low"] == 0, "the nightly check measures every album folder")
check(hr.get(f"{MUSIC}/FLAC/Stray/Empty", {}).get("tracks") == 0 and S.health_items(set()) and
      all(i["title"] != "Empty" for i in S.health_items(set())), "a folder with no audio is recorded, not retried every night, and never flagged")
shutil.rmtree(f"{MUSIC}/FLAC/Stray")
hi = S.health_items(set())
check([i["title"] for i in hi] == ["Copy"] and hi[0]["queue"] == "health" and hi[0]["suspect"], "only the suspect one comes up in Library health")
check(S.health_items({f"{MUSIC}/FLAC/Fake/Copy"}) == [], "not if another queue already covers the folder")
json.dump({"items": [hi[0]]}, open(f"{STATE}/queue.json", "w"))
r = sift("resolve", str(hi[0]["id"]), "dismiss")
check(r.returncode == 0 and S.health_items(set()) == [], "Looks fine dismisses it")
open(f"{MUSIC}/FLAC/Fake/Copy/02.flac", "ab").write(b"\0")
check(S.health_items(set()) == [], "a changed folder waits for the next night")
S.health(5)
check(len(S.health_items(set())) == 1, "and comes back if it's still bad")
hj = load(S.HEALTH)
check(hj["albums"][f"{MUSIC}/FLAC/Fake/Copy"]["rule"] == S.HEALTH_RULE, "each record notes the rule it was judged by")
hj["albums"][f"{MUSIC}/FLAC/Fake/Copy"].update(rule=[20500], low=0)
fine = hj["albums"][f"{MUSIC}/FLAC/Well/Fine"]; fine["low"] = fine["of"]       # a stale "bad" count
json.dump(hj, open(S.HEALTH, "w"))
check([i["title"] for i in S.health_items(set())] == [], "a stored count the fresh verdict disagrees with lists nothing")
S.health(5)
check(load(S.HEALTH)["albums"][f"{MUSIC}/FLAC/Fake/Copy"]["low"] == 2 and len(S.health_items(set())) == 1,
      "a record made under another rule is checked again, though its files haven't changed")
good = open(S.HEALTH).read()
open(S.HEALTH, "w").write(good[:len(good) // 2])             # cut off: won't parse
try:
    S.save_health({f"{MUSIC}/FLAC/Fake/Copy": None})
    refused = False
except RuntimeError:
    refused = True
check(refused and open(S.HEALTH).read() == good[:len(good) // 2], "a health.json that won't parse stops the save, never wiped")
open(S.HEALTH, "w").write(good)
h2 = S.health_items(set())[0]
json.dump({"items": [h2]}, open(f"{STATE}/queue.json", "w"))
r = sift("resolve", str(h2["id"]), "bin_album")
check(r.returncode == 0 and not os.path.exists(f"{MUSIC}/FLAC/Fake") and os.path.isdir(f"{MUSIC}/FLAC"), "Put in the bin bins the album")
sift("undo", load(f"{STATE}/bin.json")["entries"][-1]["id"])
check(os.path.isfile(f"{MUSIC}/FLAC/Fake/Copy/01.flac"), "and undo brings it back")
migrated0 = load(conf["migrated"], {})
json.dump({**migrated0, "77": {"artist": "Fake", "title": "Copy", "dest": f"{MUSIC}/FLAC/Fake/Copy", "status": "retire"}},
          open(conf["migrated"], "w"))
S._flac_titles = None
h3 = S.health_items(set())[0]
check("refetch" in h3["allowed"] and h3["_do"]["flac_album"] == 77 and h3["lidarr_flac"] is not None,
      "a library album the migration moved can Get a better FLAC, through its Lidarr-FLAC id")
json.dump({"items": [h3]}, open(f"{STATE}/queue.json", "w"))
open(API, "w").close()
r = sift("resolve", str(h3["id"]), "refetch")
calls = [json.loads(l) for l in open(API)]
check(r.returncode == 0 and not os.path.exists(f"{MUSIC}/FLAC/Fake") and "77" not in load(conf["migrated"])
      and ["flac", "PUT", "/album/monitor", {"albumIds": [77], "monitored": True}] in calls,
      "which bins it, forgets the migration and monitors the album again")
rf = load(S.CONF["refetched"], {}).get("77")
check(rf and rf["old_flac"].startswith(f"{MUSIC}/Sift-bin/") and rf["old_flac"].endswith("/FLAC/Fake/Copy")
      and os.path.isdir(rf["old_flac"]), "and remembers the copy it replaced, for the new one to be checked against")
sift("undo", load(f"{STATE}/bin.json")["entries"][-1]["id"])
check(os.path.isfile(f"{MUSIC}/FLAC/Fake/Copy/01.flac") and "77" in load(conf["migrated"])
      and "77" not in load(S.CONF["refetched"], {}), "and undo restores both")
json.dump(migrated0, open(conf["migrated"], "w"))
shutil.rmtree(f"{MUSIC}/FLAC/Fake"); shutil.rmtree(f"{MUSIC}/FLAC/Well")

print("empty only the old part of the bin")
json.dump(conf, open(f"{T}/conf.json", "w"))
os.makedirs(f"{MUSIC}/Sift-bin/oldentry/MP3/X", exist_ok=True); open(f"{MUSIC}/Sift-bin/oldentry/MP3/X/a", "w").write("x")
os.makedirs(f"{MUSIC}/Sift-bin/newentry/MP3/Y", exist_ok=True); open(f"{MUSIC}/Sift-bin/newentry/MP3/Y/a", "w").write("x")
json.dump({"entries": [{"id": "oldentry", "at": "2026-01-01T00:00:00", "decision": "keep_flac", "label": "Old", "bytes": 5, "ops": []},
                       {"id": "newentry", "at": S.now(), "decision": "keep_flac", "label": "New", "bytes": 7, "ops": []}]},
          open(f"{STATE}/bin.json", "w"))
r = sift("empty-bin", "30")
check(r.returncode == 0 and not os.path.exists(f"{MUSIC}/Sift-bin/oldentry") and os.path.isfile(f"{MUSIC}/Sift-bin/newentry/MP3/Y/a"),
      "entries older than the setting go, newer ones stay")
check([e["id"] for e in load(f"{STATE}/bin.json")["entries"]] == ["newentry"] and load(f"{STATE}/history.json")["emptied"][-1]["bytes"] == 5,
      "and only they are recorded as emptied")
check(sift("empty-bin", "0", ok=False).returncode != 0, "zero days is refused")

print("unmounted drives")
json.dump({"entries": []}, open(f"{STATE}/bin.json", "w"))
tone(f"{DATA}/music-flac/Mnt/Alb/01.flac", "flac")
mnt = {**busy, "id": 20, "artist": "Mnt", "_do": {**busy["_do"], "flac_dir": f"{DATA}/music-flac/Mnt/Alb",
       "dest": f"{MUSIC}/FLAC/Mnt/Alb", "mp3_dirs": [], "mp3_id": None, "mbid": "mb-20"}}
json.dump({"items": [mnt]}, open(f"{STATE}/queue.json", "w"))
json.dump({**conf, "check_mounts": True}, open(f"{T}/conf.json", "w"))    # sandbox drives are never mount points
migrated_before = load(conf["migrated"], {})
r = sift("resolve", "20", "keep_flac", ok=False)
check(r.returncode != 0 and "not mounted" in r.stdout + r.stderr, "a move onto a drive that isn't mounted is refused")
check(os.path.isfile(f"{DATA}/music-flac/Mnt/Alb/01.flac") and not os.path.exists(f"{MUSIC}/FLAC/Mnt")
      and load(conf["migrated"], {}) == migrated_before, "and nothing moved or changed")
json.dump({"entries": [{"id": "keepme", "at": S.now(), "decision": "keep_flac", "label": "K", "ops": []}]}, open(f"{STATE}/bin.json", "w"))
r = sift("empty-bin", ok=False)
check(r.returncode != 0 and len(load(f"{STATE}/bin.json")["entries"]) == 1, "emptying the bin refuses too, and forgets nothing")
json.dump(conf, open(f"{T}/conf.json", "w"))

print("a decision cut off partway")
# what a restart in the middle of Keep FLAC's rsync leaves: one track landed, one still in the source
json.dump({"entries": []}, open(f"{STATE}/bin.json", "w"))
os.makedirs(f"{MUSIC}/FLAC/Mnt/Alb", exist_ok=True)
shutil.move(f"{DATA}/music-flac/Mnt/Alb/01.flac", f"{MUSIC}/FLAC/Mnt/Alb/01.flac")
tone(f"{DATA}/music-flac/Mnt/Alb/02.flac", "flac")
led = load(conf["migrated"], {}); led["20"] = {"status": "sift_keep_flac", "started": S.now()}; json.dump(led, open(conf["migrated"], "w"))
os.makedirs(f"{STATE}/pending", exist_ok=True)
json.dump({"id": "20260917-000000-cutoff", "at": S.now(), "decision": "keep_flac", "album_id": 20, "label": "Mnt — Alb",
           "ops": [{"op": "ledger", "file": "migrated", "key": "20", "before": None},
                   {"op": "move", "from": f"{DATA}/music-flac/Mnt/Alb", "to": f"{MUSIC}/FLAC/Mnt/Alb", "pending": True}]},
          open(f"{STATE}/pending/20260917-000000-cutoff.json", "w"))
sift("undo", "no-such-entry", ok=False)                                   # any command that takes the lock
entries = load(f"{STATE}/bin.json")["entries"]
check([e["id"] for e in entries] == ["20260917-000000-cutoff"] and entries[0]["interrupted"]
      and not os.listdir(f"{STATE}/pending"), "the next command puts it in the bin, marked interrupted")
r = sift("undo", "20260917-000000-cutoff")
check(r.returncode == 0 and sorted(os.listdir(f"{DATA}/music-flac/Mnt/Alb")) == ["01.flac", "02.flac"]
      and not os.path.exists(f"{MUSIC}/FLAC/Mnt") and "20" not in load(conf["migrated"], {}),
      "and undo merges both halves back and clears the ledger")
check(not os.path.exists(f"{STATE}/pending") or not os.listdir(f"{STATE}/pending"), "a finished decision leaves no journal")

print("undo in the wrong order")
json.dump({"entries": []}, open(f"{STATE}/bin.json", "w"))
mnt2 = {**mnt, "allowed": ["keep_mp3"], "reorder": True, "_files": {"flac": [f"{DATA}/music-flac/Mnt/Alb/01.flac",
        f"{DATA}/music-flac/Mnt/Alb/02.flac"], "mp3": []}}
json.dump({"items": [mnt2]}, open(f"{STATE}/queue.json", "w"))
sift("bin-track", "20", "1")
json.dump({"items": [mnt2]}, open(f"{STATE}/queue.json", "w"))
sift("resolve", "20", "keep_mp3")
first, second = load(f"{STATE}/bin.json")["entries"]
r = sift("undo", first["id"], ok=False)
check(r.returncode != 0 and "first" in r.stdout + r.stderr, "undoing an older decision while a newer one on the album is in the bin is refused")
check(len(load(f"{STATE}/bin.json")["entries"]) == 2 and not os.path.exists(f"{DATA}/music-flac/Mnt"), "and nothing changed")
check(sift("undo", second["id"]).returncode == 0 and sift("undo", first["id"]).returncode == 0
      and sorted(os.listdir(f"{DATA}/music-flac/Mnt/Alb")) == ["01.flac", "02.flac"], "newest first, both undo cleanly")

print("renames that can't finish")
d = f"{DATA}/music-flac/Mnt/Alb"
changes = [{"from": "01.flac", "to": "02.flac", "tag": ["2"]}, {"from": "02.flac", "to": "01.flac", "tag": ["1"]},
           {"from": "03.flac", "to": "04.flac", "tag": ["4"]}]
try:
    S.retag(d, changes)
    raised = False
except RuntimeError:
    raised = True
check(raised and sorted(os.listdir(d)) == ["01.flac", "02.flac"], "a missing track is found before anything is renamed")
real_rename, calls = os.rename, []
def flaky(a, b):                                                         # the third rename fails
    calls.append(a)
    if len(calls) == 3:
        raise OSError("disk went away")
    real_rename(a, b)
os.rename = flaky
try:
    S.retag(d, changes[:2])
except OSError:
    pass
os.rename = real_rename
check(len(calls) >= 3 and sorted(os.listdir(d)) == ["01.flac", "02.flac"], "a rename that fails partway puts the others back")

print("blocked from two albums")
cfg2 = f"{T}/soularr2.ini"
open(cfg2, "w").write("[Search Settings]\nignored_users = \n")
json.dump({**conf, "soularr_config": cfg2}, open(f"{T}/conf.json", "w"))
json.dump({"entries": []}, open(f"{STATE}/bin.json", "w"))
for n in (1, 2):
    json.dump({"items": [{"id": n, "artist": "Zed", "title": f"T{n}", "queue": "suspect", "_do": {},
                          "source": {"user": "twice"}}]}, open(f"{STATE}/queue.json", "w"))
    sift("block-user", str(n))
e1, e2 = load(f"{STATE}/bin.json")["entries"]
sift("undo", e1["id"])
check("twice" in open(cfg2).read(), "undoing one block leaves the user blocked while the other still stands")
sift("undo", e2["id"])
check("twice" not in open(cfg2).read(), "and undoing the other unblocks them")
json.dump(conf, open(f"{T}/conf.json", "w"))

print("emptying that fails partway")
os.makedirs(f"{MUSIC}/Sift-bin/aaa/X", exist_ok=True); open(f"{MUSIC}/Sift-bin/aaa/X/f", "w").write("x")
os.makedirs(f"{MUSIC}/Sift-bin/bbb/Y", exist_ok=True); open(f"{MUSIC}/Sift-bin/bbb/Y/f", "w").write("x")
os.symlink(f"{T}/precious", f"{MUSIC}/Sift-bin/ccc"); os.makedirs(f"{T}/precious", exist_ok=True); open(f"{T}/precious/keep", "w").write("x")
json.dump({"entries": [{"id": i, "at": "2026-01-01T00:00:00", "decision": "keep_flac", "label": i, "bytes": 1, "ops": []}
                       for i in ("aaa", "bbb", "ccc")]}, open(f"{STATE}/bin.json", "w"))
os.chmod(f"{MUSIC}/Sift-bin/bbb/Y", 0o555)                               # its file can't be deleted
r = sift("empty-bin", ok=False)
os.chmod(f"{MUSIC}/Sift-bin/bbb/Y", 0o755)
check(r.returncode != 0 and [e["id"] for e in load(f"{STATE}/bin.json")["entries"]] == ["bbb", "ccc"]
      and not os.path.exists(f"{MUSIC}/Sift-bin/aaa"), "a failed delete stops there, and bin.json lists exactly what is left")
r = sift("empty-bin")
check(r.returncode == 0 and os.path.isfile(f"{T}/precious/keep") and not os.path.lexists(f"{MUSIC}/Sift-bin/ccc"),
      "a symlink in the bin is removed, never followed")

print("covers")
from PIL import Image
big = f"{T}/big.jpg"
Image.new("RGB", (3000, 3000), "red").save(big)
S.shrink(big)
check(max(Image.open(big).size) == S.COVER_PX, "a big cover is shrunk to phone size")

print("health keeps a dismissal made while it runs")
json.dump({"albums": {}, "dismissed": {"/x": [1, 2, 3]}}, open(S.HEALTH, "w"))
S.save_health({"/y": {"sig": [1]}})
hj = load(S.HEALTH)
check(hj["dismissed"] == {"/x": [1, 2, 3]} and "/y" in hj["albums"], "results merge into health.json as it is on disk")

print("damaged, or just an ID3v1 tag on the end")
D = f"{MUSIC}/FLAC/Old/Rip"
os.makedirs(D, exist_ok=True)
raw = open(f"{M}/real.flac", "rb").read()
tagged = raw + b"TAG" + b"Old Rip".ljust(125, b"\0")
open(f"{D}/01.flac", "wb").write(tagged)
cut = bytearray(raw); mid = len(cut) // 2; cut[mid:mid + 3000] = b"\0" * 3000
open(f"{D}/02.flac", "wb").write(bytes(cut))
open(f"{D}/03.flac", "wb").write(raw[:len(raw) * 2 // 3])
bad = S.fm.flac_damaged([f"{D}/0{n}.flac" for n in (1, 2, 3)])
check([os.path.basename(p) for p in bad] == ["02.flac", "03.flac"], "a tag on the end is not damage; corrupt and truncated files are")
e2, e3 = S.fm.file_entry(f"{D}/02.flac"), S.fm.file_entry(f"{D}/03.flac")
secs = S.fm.duration(f"{M}/real.flac")
check(e2["decoded_s"] >= secs - 1 and e2["bad_at"] and 2 <= e2["bad_at"][0] <= 5, f"a corrupt file decodes whole and says where ({e2['bad_at']})")
check(e3["decoded_s"] < secs - 1, "a truncated one decodes short")
check(S.tracks([f"{D}/02.flac"], flac=True, checks=False)[0]["bad_at"] == e2["bad_at"], "and the track says so")
json.dump({"items": []}, open(f"{STATE}/queue.json", "w"))
r = sift("strip-id3", D)
check(r.returncode == 0 and "1 file(s) trimmed" in r.stdout and open(f"{D}/01.flac", "rb").read() == raw
      and open(f"{D}/02.flac", "rb").read() == bytes(cut), f"strip-id3 cuts the tag off the intact file and nothing else ({r.stdout.strip()})")
en = load(f"{STATE}/bin.json")["entries"][-1]
check(en["decision"] == "strip_id3" and [o["op"] for o in en["ops"]] == ["id3v1"] and en["label"] == "Old — Rip", "recorded in the bin, one entry for the album")
check(S.fm.flac_damaged([f"{D}/01.flac"]) == [], "the trimmed file passes")
r = sift("undo", en["id"])
check(r.returncode == 0 and open(f"{D}/01.flac", "rb").read() == tagged, "undo puts the tag back byte for byte")
check(sift("strip-id3", D).returncode == 0 and open(f"{D}/01.flac", "rb").read() == raw, "and it can be cut again")

check(sift("strip-id3", f"{DATA}/music-flac", ok=False).returncode != 0, "strip-id3 refuses a folder outside the library")

print("a move that can't be put back")
json.dump(conf, open(f"{T}/conf.json", "w"))
S.CONF.update(conf)
S.BIN = f"{STATE}/bin.json"                                              # where the undo below looks
os.environ["SIFT_FAKE_API"] = API
json.dump({"entries": []}, open(f"{STATE}/bin.json", "w"))
tone(f"{DATA}/music-flac/Strand/Alb/01.flac", "flac")
tone(f"{DATA}/music-flac/Strand/Alb/02.flac", "flac")
tone(f"{MUSIC}/MP3/Strand/Alb/01.mp3", "libmp3lame")
os.chmod(f"{DATA}/music-flac/Strand/Alb/02.flac", 0)                     # 01 lands, 02 can't
strand = {**busy, "id": 30, "artist": "Strand", "_do": {**busy["_do"], "flac_dir": f"{DATA}/music-flac/Strand/Alb",
          "dest": f"{MUSIC}/FLAC/Strand/Alb", "mp3_dirs": [f"{MUSIC}/MP3/Strand/Alb"], "mp3_id": 31, "mbid": "mb-30"}}
migrated_before = load(conf["migrated"], {})
real_run = subprocess.run
def no_way_back(cmd, *a, **k):                                           # rsync out of the library fails
    if cmd[0] == "rsync" and cmd[-2].startswith(f"{MUSIC}/FLAC/"):
        return subprocess.CompletedProcess(cmd, 1, "", "the drive went away")
    return real_run(cmd, *a, **k)
subprocess.run = no_way_back
try:
    S.decide(strand, "keep_flac")
    raised = None
except Exception as e:
    raised = e
subprocess.run = real_run
os.chmod(f"{DATA}/music-flac/Strand/Alb/02.flac", 0o644)
check(isinstance(raised, S.Stranded), f"a cross-drive move whose copy back fails says so ({raised})")
entries = load(f"{STATE}/bin.json")["entries"]
check(len(entries) == 1 and entries[0]["interrupted"] and "rollback incomplete" in entries[0]["label"]
      and [(o["op"], o.get("pending")) for o in entries[0]["ops"]] == [("move", True)],
      "what the rollback couldn't put back stays in the bin, and only that")
check(not os.listdir(f"{STATE}/pending"), "with no journal left behind")
check(load(conf["migrated"], {}) == migrated_before and os.path.isfile(f"{MUSIC}/MP3/Strand/Alb/01.mp3"),
      "the rest was rolled back")
r = sift("undo", entries[0]["id"])
check(r.returncode == 0 and sorted(os.listdir(f"{DATA}/music-flac/Strand/Alb")) == ["01.flac", "02.flac"]
      and not os.path.exists(f"{MUSIC}/FLAC/Strand"), "Undo finishes putting it back")
del os.environ["SIFT_FAKE_API"]

print("an undo that stops partway")
json.dump({"entries": []}, open(f"{STATE}/bin.json", "w"))
tone(f"{DATA}/music-flac/Resume/Alb/01.flac", "flac")
tone(f"{DATA}/music-flac/Resume/Alb/02.flac", "flac")
tone(f"{MUSIC}/MP3/Resume/Alb/01.mp3", "libmp3lame")
resume = {**busy, "id": 32, "artist": "Resume", "_do": {**busy["_do"], "flac_dir": f"{DATA}/music-flac/Resume/Alb",
          "dest": f"{MUSIC}/FLAC/Resume/Alb", "mp3_dirs": [f"{MUSIC}/MP3/Resume/Alb"], "mp3_id": 33, "mbid": "mb-32"}}
json.dump({"items": [resume]}, open(f"{STATE}/queue.json", "w"))
check(sift("resolve", "32", "keep_flac").returncode == 0, "Keep FLAC")
eid = load(f"{STATE}/bin.json")["entries"][0]["id"]
os.chmod(f"{MUSIC}/FLAC/Resume/Alb/02.flac", 0)                          # the FLAC can't go back yet
r = sift("undo", eid, ok=False)
os.chmod(f"{MUSIC}/FLAC/Resume/Alb/02.flac", 0o644)
ops = load(f"{STATE}/bin.json")["entries"][0]["ops"]
check(r.returncode != 0 and os.path.isfile(f"{MUSIC}/MP3/Resume/Alb/01.mp3")
      and sorted(os.listdir(f"{MUSIC}/FLAC/Resume/Alb")) == ["01.flac", "02.flac"],
      "an undo that fails partway puts back what it can, and leaves the FLAC whole")
moves = {o["from"]: o for o in ops if o["op"] == "move"}
check(moves[f"{MUSIC}/MP3/Resume/Alb"].get("reversed") and not moves[f"{DATA}/music-flac/Resume/Alb"].get("reversed"),
      "bin.json records what is already put back")
r = sift("undo", eid)
check(r.returncode == 0 and sorted(os.listdir(f"{DATA}/music-flac/Resume/Alb")) == ["01.flac", "02.flac"]
      and not os.path.exists(f"{MUSIC}/FLAC/Resume") and load(f"{STATE}/bin.json")["entries"] == [],
      "Undo again finishes it, where it used to refuse")

print("files that change after the check")
tone(f"{DATA}/music-flac/Changed/Alb/01.flac", "flac")
tone(f"{MUSIC}/MP3/Changed/Alb/01.mp3", "libmp3lame")
changed = {**busy, "id": 34, "artist": "Changed", "_do": {**busy["_do"], "flac_dir": f"{DATA}/music-flac/Changed/Alb",
           "dest": f"{MUSIC}/FLAC/Changed/Alb", "mp3_dirs": [f"{MUSIC}/MP3/Changed/Alb"], "mp3_id": 35, "mbid": "mb-34"}}
changed["_do"]["files_sig"] = S.files_sig(changed["_do"])
json.dump({"items": [changed]}, open(f"{STATE}/queue.json", "w"))
tone(f"{DATA}/music-flac/Changed/Alb/02.flac", "flac")                   # Soularr drops in another track
r = sift("resolve", "34", "keep_flac", ok=False)
check(r.returncode != 0 and "changed since" in r.stdout + r.stderr and os.path.isdir(f"{DATA}/music-flac/Changed/Alb")
      and not os.path.exists(f"{MUSIC}/FLAC/Changed"), "a decision on files that changed since the check is refused")
changed["_do"]["files_sig"] = S.files_sig(changed["_do"])
json.dump({"items": [changed]}, open(f"{STATE}/queue.json", "w"))
check(sift("resolve", "34", "keep_flac").returncode == 0 and os.path.isfile(f"{MUSIC}/FLAC/Changed/Alb/02.flac"),
      "and goes ahead once checked again")

print("a record that won't parse")
tone(f"{DATA}/music-flac/Garbled/Alb/01.flac", "flac")
tone(f"{MUSIC}/MP3/Garbled/Alb/01.mp3", "libmp3lame")
garbled = {**busy, "id": 36, "artist": "Garbled", "_do": {**busy["_do"], "flac_dir": f"{DATA}/music-flac/Garbled/Alb",
           "dest": f"{MUSIC}/FLAC/Garbled/Alb", "mp3_dirs": [f"{MUSIC}/MP3/Garbled/Alb"], "mp3_id": 37, "mbid": "mb-36"}}
json.dump({"items": [garbled]}, open(f"{STATE}/queue.json", "w"))
good_bin = open(f"{STATE}/bin.json").read()
open(f"{STATE}/bin.json", "w").write('{"entries": [{"id": "half-writ')
r = sift("resolve", "36", "keep_flac", ok=False)
check(r.returncode != 0 and "won't parse" in r.stdout + r.stderr and open(f"{STATE}/bin.json").read() == '{"entries": [{"id": "half-writ'
      and os.path.isdir(f"{DATA}/music-flac/Garbled/Alb"), "a bin.json that won't parse stops a decision before anything moves, and is kept")
open(f"{STATE}/bin.json", "w").write(good_bin)
good_ledger = open(conf["migrated"]).read()
open(conf["migrated"], "w").write("{not json")
r = sift("resolve", "36", "keep_flac", ok=False)
check(r.returncode != 0 and open(conf["migrated"]).read() == "{not json" and os.path.isdir(f"{DATA}/music-flac/Garbled/Alb")
      and os.path.isdir(f"{MUSIC}/MP3/Garbled/Alb"), "so does a ledger, which is kept too")
open(conf["migrated"], "w").write(good_ledger)

print("adopt")
for root in (f"{MUSIC}/FLAC", f"{MUSIC}/MP3", MUSIC, f"{MUSIC}/Sift-bin"):
    r = sift("adopt", root, "x", ok=False)
    check(r.returncode != 0 and "refusing" in r.stdout + r.stderr and os.path.isdir(root), f"adopt refuses {os.path.relpath(root, T)}")

print("health with the library missing")
json.dump({"albums": {f"{MUSIC}/FLAC/Well/Fine": {"sig": [1]}}}, open(S.HEALTH, "w"))
S.CONF["check_mounts"] = True
try:
    S.health(1)
    raised = None
except RuntimeError as e:
    raised = str(e)
S.CONF["check_mounts"] = False
check(raised and "not mounted" in str(raised) and f"{MUSIC}/FLAC/Well/Fine" in load(S.HEALTH)["albums"],
      "an unmounted library drive is refused, and health.json keeps its results")
S.CONF["flac_dest"] = f"{MUSIC}/Empty"
os.makedirs(S.CONF["flac_dest"], exist_ok=True)
try:
    S.health(1)
    raised = None
except RuntimeError as e:
    raised = str(e)
S.CONF["flac_dest"] = conf["flac_dest"]
check(raised and f"{MUSIC}/FLAC/Well/Fine" in load(S.HEALTH)["albums"], "so is a library folder with nothing in it")

print("a rollback that strands a move")
json.dump({"entries": []}, open(f"{STATE}/bin.json", "w"))
tone(f"{DATA}/music-flac/Split/Alb/01.flac", "flac")
tone(f"{MUSIC}/FLAC/Split/Alb/02.flac", "flac")                         # half went back, half didn't
op = {"op": "move", "from": f"{DATA}/music-flac/Split/Alb", "to": f"{MUSIC}/FLAC/Split/Alb"}
real_move = S.move
def stranded(src, dst):
    raise S.Stranded("files on both sides")
S.move, failed = stranded, []
S.undo_ops([op], failed)
S.move = real_move
split = {"id": "20260928-000000-split", "at": S.now(), "decision": "keep_flac", "label": "Split — Alb (rollback incomplete: undo to put it back)",
         "interrupted": True, "ops": failed}
check(failed and failed[0].get("pending") and S.undo_problems(split, [split]) == [],
      "a move the rollback strands is marked pending, so Undo will merge it back")
os.makedirs(f"{DATA}/Sift-bin/{split['id']}", exist_ok=True)
json.dump({"entries": [split]}, open(f"{STATE}/bin.json", "w"))
r = sift("empty-bin")
check(r.returncode == 0 and [e["id"] for e in load(f"{STATE}/bin.json")["entries"]] == [split["id"]]
      and os.path.isdir(f"{DATA}/Sift-bin/{split['id']}"), "Empty bin keeps an entry with a move to finish")
r = sift("undo", split["id"])
check(r.returncode == 0 and sorted(os.listdir(f"{DATA}/music-flac/Split/Alb")) == ["01.flac", "02.flac"]
      and not os.path.exists(f"{MUSIC}/FLAC/Split"), "and Undo puts the album back together")

print("an ID3v1 undo cut off after the tag went back")
tagfile = f"{T}/tagged.flac"
tag = b"TAG" + b"x" * 125
open(tagfile, "wb").write(b"fLaC" + b"\0" * 300 + tag)                  # already appended
idop = {"op": "id3v1", "file": tagfile, "tag": base64.b64encode(tag).decode()}
idn = {"id": "id3", "ops": [idop]}
check(S.undo_problems(idn, [idn]) == [], "is not refused")
S.undo_ops([idop])
check(open(tagfile, "rb").read().count(b"TAG") == 1, "and the tag is not appended twice")

print("a measurement ffmpeg fails")
tone(f"{T}/failing.flac", "flac")
def ffmpeg_dies(cmd, *a, **k):
    if cmd[0] == "ffmpeg" and "-filter_complex" in cmd:
        return subprocess.CompletedProcess(cmd, -9, b"", b"Killed")
    return real_run(cmd, *a, **k)
subprocess.run = ffmpeg_dies
e = S.measure(f"{T}/failing.flac")
subprocess.run = real_run
check("cutoff" not in e and "lufs" not in e, "is not cached, so it is measured again")

print("a journal that won't parse")
os.makedirs(f"{STATE}/pending", exist_ok=True)
open(f"{STATE}/pending/garbled.json", "w").write('{"id": "half')
r = sift("empty-bin", ok=False)
check(r.returncode != 0 and "won't parse" in r.stdout + r.stderr and os.path.isfile(f"{STATE}/pending/garbled.json"),
      "stops the job before Empty bin can delete its files, and is kept")
os.remove(f"{STATE}/pending/garbled.json")

print("downloads")
DL = f"{T}/slskd/downloads"
dconf = {**conf, "downloads_dir": DL, "downloads_skip": ["_keep"], "downloads_in": {"flac": "/data/dl", "mp3": None},
         "bins": {**conf["bins"], f"{T}/slskd": f"{T}/slskd/Sift-bin"}, "plain_bins": [f"{T}/slskd"],
         "transfers_db": f"file:{T}/no-transfers.db?mode=ro", "flac_db": f"file:{T}/no-lidarr.db?mode=ro"}
json.dump(dconf, open(f"{T}/conf.json", "w"))
S.CONF.update(dconf)
S.DOWNLOADS = f"{STATE}/downloads.json"
os.environ["SIFT_NO_REBUILD"] = "1"
for name, files in (("Fresh Album", ["01.flac", "02.flac"]), ("_keep", ["x.flac"]), ("Mixed", ["01.flac", "02.mp3"]),
                    ("Mp3 Only", ["01.mp3"]), ("Unknown", ["01.flac"]), ("Short", ["01.flac"])):
    for f in files:
        tone(f"{DL}/{name}/{f}", "flac" if f.endswith(".flac") else "libmp3lame")
open(f"{DL}/Fresh Album/cover.txt", "w").write("art")            # something Lidarr leaves behind
row = lambda folder, f, n, why=(): {"path": f"/data/dl/{folder}/{f}", "artist": {"id": 5, "artistName": "Art"},
                                   "album": {"id": 50, "title": "Fresh"}, "albumReleaseId": 500, "quality": {"quality": {"id": 6}},
                                   "tracks": [{"id": n, "trackNumber": str(n), "title": f"T{n}"}], "rejections": [{"reason": w} for w in why]}
lidarr_calls = []
def fake_lidarr(inst, path, method="GET", body=None):
    lidarr_calls.append((inst, method, path, body))
    if path.startswith("/manualimport?folder=/data/dl/Fresh"):
        return [row("Fresh Album", "01.flac", 1), row("Fresh Album", "02.flac", 2)]
    if path.startswith("/manualimport?folder=/data/dl/Short"):
        return [row("Short", "01.flac", 1, ["Has missing tracks"])]
    if path.startswith("/manualimport"):
        return [{"path": f"/data/dl/Unknown/01.flac", "tracks": [], "rejections": [{"reason": "Couldn't find similar album"}]}]
    if path.startswith("/album/lookup"):
        return [{"foreignAlbumId": "mb-new", "title": "Found It", "releaseDate": "2020-01-01", "albumType": "Album",
                 "artist": {"artistName": "Someone", "foreignArtistId": "mb-art"}, "releases": []}]
    if path == "/rootfolder":
        return [{"path": "/music", "defaultQualityProfileId": 2, "defaultMetadataProfileId": 1}]
    if path == "/command" and body["name"] == "ManualImport":
        for f in body["files"]:                       # Lidarr moves the files: here they just go
            os.remove(f["path"].replace("/data/dl", DL))
        return {"id": 7}
    if path.startswith("/command/"):
        return {"status": "completed"}
    if path == "/album":
        return {"id": 51}
    if path.startswith("/trackfile?albumId=50"):
        return [{"path": "/music/Art/Fresh/01.flac"}]
    if path == "/album/50":
        return {"foreignAlbumId": "mb-fresh", "images": [{"coverType": "cover", "url": "/MediaCover/Albums/50/cover.jpg"}],
                "releases": [{"foreignReleaseId": "rel-fresh", "monitored": True}]}
    return {}
real_lidarr, S.lidarr = S.lidarr, fake_lidarr
fetched = []
S.fetch_bytes = lambda url, headers=None: fetched.append(url) or (b"\xff\xd8not really a jpeg" if "MediaCover" in url else None)
os.makedirs(f"{DATA}/music-flac/Art/Fresh", exist_ok=True)           # where Lidarr puts the import
items = {i["name"]: i for i in S.scan_downloads()}
check(sorted(items) == ["Fresh Album", "Mixed", "Mp3 Only", "Short", "Unknown"], "every download folder is listed, but not _keep")
fresh = items["Fresh Album"]
check(fresh["allowed"] == ["import", "bin"] and fresh["lidarr"]["artist"] == "Art" and fresh["lidarr"]["unmapped"] == 0
      and fresh["artist"] == "Art" and fresh["title"] == "Fresh", "a folder Lidarr can file offers Import, named as Lidarr would file it")
check(items["Mixed"]["allowed"] == ["bin"] and "both FLAC and MP3" in items["Mixed"]["blocked"], "a folder mixing FLAC and MP3 is refused")
check(items["Mp3 Only"]["allowed"] == ["bin"] and "Lidarr-MP3" in items["Mp3 Only"]["blocked"], "an MP3 folder waits until Lidarr-MP3 can see the downloads folder")
unknown = items["Unknown"]
check(unknown["allowed"] == ["add", "bin"] and "add it first" in unknown["blocked"] and unknown["add"]["title"] == "Found It"
      and unknown["artist"] == "Someone", "an album Lidarr doesn't know offers Add, with what MusicBrainz found")
short = items["Short"]
check(short["allowed"] == ["import_anyway", "bin"] and "missing tracks" in short["blocked"].lower(),
      "Lidarr's advice against a partial album blocks Import, and only Import anyway gets past it")
check(all(k not in json.dumps({k2: v for k2, v in fresh.items() if not k2.startswith("_")}) for k in (DL,)), "the listing carries paths only under _ keys")

S.download(unknown["id"], "add")
post = next(c for c in lidarr_calls if c[1] == "POST" and c[2] == "/album")
check(post[3]["monitored"] is False and post[3]["artist"]["rootFolderPath"] == "/music" and post[3]["artist"]["monitored"] is False
      and post[3]["artist"]["qualityProfileId"] == 2 and post[3]["addOptions"]["searchForNewAlbum"] is False,
      "Add posts the album unmonitored, under the root folder, with nothing set searching")
try:
    S.download(short["id"], "import")
    raised = None
except SystemExit as e:
    raised = str(e)
check(raised and "not available" in raised and os.path.isfile(f"{DL}/Short/01.flac"), "Import is refused where only Import anyway is offered")
bins_before = len(load(f"{STATE}/bin.json")["entries"])
S.download(fresh["id"], "import")
cmd = next(c for c in lidarr_calls if c[1] == "POST" and c[2] == "/command")
check(cmd[3]["importMode"] == "move" and len(cmd[3]["files"]) == 2 and cmd[3]["files"][0]["trackIds"] == [1]
      and cmd[3]["files"][0]["albumId"] == 50 and cmd[3]["files"][1]["path"] == "/data/dl/Fresh Album/02.flac",
      "Import sends one ManualImport for every file, importMode move")
entry = load(f"{STATE}/bin.json")["entries"][-1]
check(len(load(f"{STATE}/bin.json")["entries"]) == bins_before + 1 and entry["decision"] == "import_download"
      and entry["ops"][0] == {"op": "import", "inst": "flac", "album": 50, "files": 2, "folder": "Fresh Album", "command": 7}
      and not os.path.exists(f"{DL}/Fresh Album") and os.path.isfile(f"{T}/slskd/Sift-bin/{entry['id']}/downloads/Fresh Album/cover.txt"),
      "the import is recorded in the bin, and what Lidarr left in the folder goes there too")
check(os.path.isfile(f"{DATA}/music-flac/Art/Fresh/cover.jpg") and entry["ops"][-1]["op"] == "wrote" and entry["ops"][-1]["file"] == f"{DATA}/music-flac/Art/Fresh/cover.jpg"
      and fetched[0].endswith("/MediaCover/Albums/50/cover.jpg") and len(fetched) == 1,
      "a cover from Lidarr's picture of the album lands beside the imported files, and is recorded")
S.fetch_bytes = lambda url, headers=None: fetched.append(url) or None
check(S.fetch_cover("flac", 50) is None and len(fetched) == 1, "a folder that already has a picture is left alone")
os.remove(f"{DATA}/music-flac/Art/Fresh/cover.jpg")
check(S.fetch_cover("flac", 50) is None and fetched[-2:] == ["https://coverartarchive.org/release/rel-fresh/front-500", "https://coverartarchive.org/release-group/mb-fresh/front-500"]
      and not os.path.exists(f"{DATA}/music-flac/Art/Fresh/cover.jpg"), "with no picture in Lidarr, the Cover Art Archive is tried for the release then the release group, and nothing is written when both are empty")
check(S.undo_problems(entry, load(f"{STATE}/bin.json")["entries"]) and "Lidarr imported" in S.undo_problems(entry, load(f"{STATE}/bin.json")["entries"])[0],
      "an import can't be undone from the bin: the album is decided in the queue instead")
check(S.arrival_how(50) == "import" and S.arrival_how(999) == "queue",
      "kept from the queue later, an imported album is listed as imported, one Soularr fetched unasked as from the queue")
check("Fresh Album" not in {i["name"] for i in load(f"{STATE}/downloads.json")["items"]}, "and the listing no longer shows it")
def half_import(inst, path, method="GET", body=None):
    if path == "/command" and body["name"] == "ManualImport":
        os.remove(body["files"][0]["path"].replace("/data/dl", DL))    # one file moved, one stuck
        return {"id": 8}
    return fake_lidarr(inst, path, method, body)
tone(f"{DL}/Fresh Album/01.flac", "flac"), tone(f"{DL}/Fresh Album/02.flac", "flac")
S.scan_downloads()
S.lidarr = half_import
try:
    S.download(S.download_id("Fresh Album"), "import")
    raised = None
except RuntimeError as e:
    raised = str(e)
S.lidarr = fake_lidarr
half = load(f"{STATE}/bin.json")["entries"]
check(raised and "1 of 2 files still in the folder" in raised and "recorded in the bin" in raised
      and len(half) == bins_before + 2 and half[-1]["interrupted"] and "partly imported: 1 of 2" in half[-1]["label"]
      and half[-1]["ops"][0]["left"] == 1 and not os.listdir(f"{STATE}/pending"),
      "an import Lidarr leaves half done is reported and recorded in the bin, with no journal left")
S.download(items["Mixed"]["id"], "bin")
entry = load(f"{STATE}/bin.json")["entries"][-1]
check(entry["decision"] == "bin_download" and not os.path.exists(f"{DL}/Mixed")
      and os.path.isfile(f"{T}/slskd/Sift-bin/{entry['id']}/downloads/Mixed/01.flac"), "Put in the bin puts the folder in the bin")
S.lidarr = real_lidarr
r = sift("undo", entry["id"])
check(r.returncode == 0 and os.path.isfile(f"{DL}/Mixed/01.flac"), "and Undo brings it back")
r = sift("download", "1", "rm", ok=False)
check(r.returncode != 0, "an unknown download action is refused")
tone(f"{DL}/Nobody/01.flac", "flac")
import mutagen.flac
m = mutagen.flac.FLAC(f"{DL}/Nobody/01.flac")
m.update({"albumartist": "Space Afrika", "album": "Quiet: Storm", "date": "2026-01-01"})
m.save()
os.makedirs(f"{MUSIC}/FLAC/space afrika", exist_ok=True)
S.lidarr = lambda inst, path, method="GET", body=None: [] if path.startswith("/album/lookup") else fake_lidarr(inst, path, method, body)
nobody = {i["name"]: i for i in S.scan_downloads()}["Nobody"]
check(nobody["allowed"] == ["keep", "bin"] and nobody["keep"] == "FLAC/space afrika/Quiet_ Storm"
      and "keep it as is" in nobody["blocked"], "a FLAC folder nobody can place offers Keep as is, under the existing artist folder")
check(unknown["keep"] is None, "an album MusicBrainz can add doesn't offer Keep")
S.download(nobody["id"], "keep")
entry = load(f"{STATE}/bin.json")["entries"][-1]
got = load(f"{STATE}/added.json", [])
check([(g["how"], g["_dest"]) for g in got] == [("keep", f"{MUSIC}/FLAC/space afrika/Quiet_ Storm")]
      and {"op": "added", "dest": f"{MUSIC}/FLAC/space afrika/Quiet_ Storm", "id": got[0]["id"]} in entry["ops"],
      "Keep as is puts the album on the Recently added list, and the bin entry can take it off")
check(entry["decision"] == "keep_download" and not os.path.exists(f"{DL}/Nobody")
      and os.path.isfile(f"{MUSIC}/FLAC/space afrika/Quiet_ Storm/01.flac"), "Keep as is moves the folder into the FLAC library")
argv = sys.argv
sys.argv = ["sift.py", "no-such-command"]
try:
    S.main()                                       # as the app's run ends: the arrival is seen
except SystemExit:
    pass
sys.argv = argv
check(S.ARRIVED == [f"{MUSIC}/FLAC/space afrika/Quiet_ Storm"]
      and f"{MUSIC}/FLAC/space afrika/Quiet_ Storm" in [i["_dir"] for i in load(S.ARTWORK, {}).get("items", [])],
      "a kept album with no picture is on Missing artwork as the run ends, not after the next check")
S.ARRIVED.clear()
S.lidarr = real_lidarr
r = sift("undo", entry["id"])
check(r.returncode == 0 and os.path.isfile(f"{DL}/Nobody/01.flac") and not os.path.exists(f"{MUSIC}/FLAC/space afrika/Quiet_ Storm"),
      "and Undo puts it back in the downloads")
check(load(f"{STATE}/added.json") == [], "and takes it off the Recently added list")

# an MP3 folder: Keep as is, or keep it and have Soularr look for a FLAC
os.makedirs(f"{DL}/Mp3Keep", exist_ok=True)
tone(f"{DL}/Mp3Keep/01.mp3", "libmp3lame")
import mutagen.easyid3
try:
    m = mutagen.easyid3.EasyID3(f"{DL}/Mp3Keep/01.mp3")
except mutagen.id3.ID3NoHeaderError:
    m = mutagen.File(f"{DL}/Mp3Keep/01.mp3", easy=True); m.add_tags()
m.update({"albumartist": "Burial", "album": "Untrue", "date": "2007"})
m.save()
mk = {i["name"]: i for i in S.scan_downloads()}["Mp3Keep"]
check("keep" in mk["allowed"] and "keep_find" in mk["allowed"], "an MP3 folder offers Keep and Keep and find a FLAC")
check("keep_find" not in nobody["allowed"], "a FLAC folder doesn't offer to find a FLAC")
S.lidarr = lambda inst, path, method="GET", body=None: [] if path.startswith("/album/lookup") else fake_lidarr(inst, path, method, body)
try:
    S.download(mk["id"], "keep-find"); refused = False
except RuntimeError:
    refused = True
check(refused and os.path.isfile(f"{DL}/Mp3Keep/01.mp3"), "keep and find refuses, moving nothing, when nobody knows the album")
calls = []
def finder(inst, path, method="GET", body=None):
    calls.append((inst, method, path))
    if path.startswith("/album/lookup"):
        return [{"foreignAlbumId": "mb-untrue", "title": "Untrue", "id": 77, "artist": {"artistName": "Burial"}}]
    return fake_lidarr(inst, path, method, body)
S.lidarr = finder
S.download(mk["id"], "keep-find")
entry = load(f"{STATE}/bin.json")["entries"][-1]
check(not os.path.exists(f"{DL}/Mp3Keep") and any(o["op"] == "monitor" and o["album"] == 77 for o in entry["ops"])
      and ("flac", "PUT", "/album/monitor") in calls, "keep and find moves the MP3 and monitors the album in Lidarr-FLAC")
S.lidarr = real_lidarr

import sqlite3
if os.path.exists(f"{T}/transfers.db"):
    os.remove(f"{T}/transfers.db")
tdb = sqlite3.connect(f"{T}/transfers.db")
tdb.execute("create table Transfers (Username, Direction, Filename, State, EndedAt)")
tdb.executemany("insert into Transfers values ('u', 'Download', ?, ?, ?)", [
    ("x\\Part\\01.mp3", 48, "2026-10-05 22:00"), ("x\\Part\\02.mp3", 144, "2026-10-05 21:00"),
    ("x\\Part\\03.mp3", 144, "2026-10-05 21:00"), ("x\\Part\\03.mp3", 48, "2026-10-05 22:00"),
    ("x\\Part\\04.mp3", 272, "2026-10-05 21:00")])
tdb.executemany("insert into Transfers values ('other', 'Download', ?, 144, '2026-10-05 20:00')",
                [("y\\Part\\05.flac",), ("y\\Part\\cover.jpg",)])
tdb.execute("insert into Transfers values ('u', 'Download', 'x\\Part\\06.flac', 144, '2026-10-05 20:00')")
tdb.commit()
S.CONF["transfers_db"] = f"file:{T}/transfers.db?mode=ro"
tone(f"{DL}/Part/01.mp3", "libmp3lame"), tone(f"{DL}/Part/03.mp3", "libmp3lame"), tone(f"{DL}/Part/04.mp3", "libmp3lame"), tone(f"{DL}/Part/06.mp3", "libmp3lame")
mf = mutagen.File(f"{DL}/Part/01.mp3", easy=True)
mf.add_tags() if mf.tags is None else None
mf.update({"albumartist": "Fohn", "album": "Porcelain", "date": "2026"})
mf.save()
part = {i["name"]: i for i in S.scan_downloads()}["Part"]
check(part["failed"] == ["02.mp3"], "a file whose last attempt failed, and isn't in the folder, is listed as never arrived")
check("05.flac" not in part["failed"] and "06.flac" not in part["failed"],
      "an abandoned attempt from a user who sent nothing, or the same track in another format, isn't missing")
check(part["allowed"] == ["keep", "keep_find", "bin"] and part["keep"] == "MP3/Fohn/Porcelain", "an MP3 folder offers Keep as is, into the MP3 library")
S.CONF["transfers_db"] = dconf["transfers_db"]
shutil.rmtree(f"{DL}/Part")

print("artwork")
from PIL import Image
os.makedirs(f"{STATE}/uploads", exist_ok=True)
os.makedirs(S.COVERS, exist_ok=True)
Image.new("RGB", (2000, 2000), "red").save(f"{STATE}/uploads/77-a.png")
Image.new("RGB", (10, 10), "blue").save(f"{T}/old.jpg")
tone(f"{DATA}/music-flac/Pic/Alb/01.flac", "flac"), tone(f"{DATA}/music-flac/Pic/Alb/02.flac", "flac")
shutil.copy(f"{T}/old.jpg", f"{DATA}/music-flac/Pic/Alb/folder.jpg")
old_pic = mutagen.flac.Picture(); old_pic.type, old_pic.mime, old_pic.data = 3, "image/jpeg", open(f"{T}/old.jpg", "rb").read()
f1 = mutagen.flac.FLAC(f"{DATA}/music-flac/Pic/Alb/01.flac"); f1.add_picture(old_pic); f1.save()
os.utime(f"{DATA}/music-flac/Pic/Alb/01.flac", (1_600_000_000, 1_600_000_000))
pic_item = {"id": 77, "artist": "Pic", "title": "Alb", "flac": {"tracks": []}, "_files": {"flac": [f"{DATA}/music-flac/Pic/Alb/01.flac", f"{DATA}/music-flac/Pic/Alb/02.flac"]}}
bins_before = len(load(f"{STATE}/bin.json")["entries"])
S.set_art(pic_item, f"{STATE}/uploads/77-a.png")
pics = [mutagen.flac.FLAC(f"{DATA}/music-flac/Pic/Alb/0{k}.flac").pictures for k in (1, 2)]
entry = load(f"{STATE}/bin.json")["entries"][-1]
check(len(pics[0]) == 1 and len(pics[1]) == 1 and pics[0][0].mime == "image/jpeg" and pics[0][0].width == 1500 and pics[0][0].data == pics[1][0].data,
      "the dropped picture becomes the one embedded picture in every FLAC, as a JPEG no wider than 1500")
check(os.path.getmtime(f"{DATA}/music-flac/Pic/Alb/01.flac") == 1_600_000_000, "the file keeps its timestamp, so the Arriving hold does not start again")
check(os.path.isfile(f"{DATA}/music-flac/Pic/Alb/cover.jpg") and not os.path.exists(f"{DATA}/music-flac/Pic/Alb/folder.jpg")
      and os.path.isfile(f"{DATA}/Sift-bin/{entry['id']}/music-flac/Pic/Alb/folder.jpg"), "cover.jpg is written beside them, and the old cover file goes in the bin")
check(entry["decision"] == "art" and len(entry["ops"][1]["files"][0]["kept"]) == 1 and entry["ops"][1]["files"][1]["kept"] == []
      and not os.path.exists(f"{STATE}/uploads/77-a.png"), "the entry keeps each file's old pictures, and the upload is cleared")
r = sift("undo", entry["id"])
pics = [mutagen.flac.FLAC(f"{DATA}/music-flac/Pic/Alb/0{k}.flac").pictures for k in (1, 2)]
check(r.returncode == 0 and len(pics[0]) == 1 and pics[0][0].data == old_pic.data and pics[1] == []
      and not os.path.exists(f"{DATA}/music-flac/Pic/Alb/cover.jpg") and os.path.isfile(f"{DATA}/music-flac/Pic/Alb/folder.jpg"),
      "Undo puts the old pictures back, takes away the cover.jpg Sift wrote, and returns the old cover file")
tone(f"{DL}/Tape/01.mp3", "libmp3lame")
Image.new("RGB", (300, 300), "green").save(f"{STATE}/uploads/d.jpg")
S.set_art({"id": S.download_id("Tape"), "artist": "", "title": "Tape", "tracks": [], "_dir": f"{DL}/Tape", "_files": [f"{DL}/Tape/01.mp3"]}, f"{STATE}/uploads/d.jpg")
apic = mutagen.id3.ID3(f"{DL}/Tape/01.mp3").getall("APIC")
check(len(apic) == 1 and apic[0].mime == "image/jpeg" and os.path.isfile(f"{DL}/Tape/cover.jpg"), "an MP3 download gets the picture as its APIC frame, and a cover.jpg")
# killed between writing one file and recording the next: Undo still has the first file's pictures
Image.new("RGB", (50, 50), "red").save(f"{STATE}/uploads/77-b.png")
real_embed, written = S.embed_art, []
def embed_then_die(p, *a):
    if written:
        raise KeyboardInterrupt                   # what a kill looks like from inside: nothing caught
    real_embed(p, *a); written.append(p)
S.embed_art = embed_then_die
try:
    S.set_art(pic_item, f"{STATE}/uploads/77-b.png")
except KeyboardInterrupt:
    pass
S.embed_art = real_embed
S.recover()
entry = load(f"{STATE}/bin.json")["entries"][-1]
r = sift("undo", entry["id"])
pics = [mutagen.flac.FLAC(f"{DATA}/music-flac/Pic/Alb/0{k}.flac").pictures for k in (1, 2)]
check(entry["interrupted"] and r.returncode == 0 and len(pics[0]) == 1 and pics[0][0].data == old_pic.data and pics[1] == [],
      "art cut off mid-way is in the bin, and Undo restores the file written before the cut")
r = sift("art", "77", "/etc/hostname", ok=False)
check(r.returncode != 0 and "the app saved" in r.stdout + r.stderr, "a picture from anywhere but the app's uploads folder is refused")

print("missing artwork")
lib = f"{MUSIC}/FLAC"
for d in ("Bare/One (2020)", "Framed/Two", "Inside/Three", "Broken/Four"):
    tone(f"{lib}/{d}/01.flac", "flac"), tone(f"{lib}/{d}/02.flac", "flac")
shutil.copy(f"{T}/old.jpg", f"{lib}/Framed/Two/Folder.JPG")
f2 = mutagen.flac.FLAC(f"{lib}/Inside/Three/02.flac"); f2.add_picture(old_pic); f2.save()
f1 = mutagen.flac.FLAC(f"{lib}/Bare/One (2020)/01.flac")
f1["musicbrainz_albumid"] = "00000000-0000-4000-8000-0000000000aa"; f1["musicbrainz_releasegroupid"] = "00000000-0000-4000-8000-0000000000bb"
f1.save()
os.utime(f"{lib}/Bare/One (2020)/01.flac", (1_600_000_000, 1_600_000_000))
hj = load(S.HEALTH, {})
hj.setdefault("albums", {})[f"{lib}/Broken/Four"] = {"damaged": 1, "sig": [], "tracks": 2}
json.dump(hj, open(S.HEALTH, "w"))
listed = {i["artist"]: i for i in S.scan_artwork()}
bare = listed.get("Bare") or {}
check("Bare" in listed and not {"Framed", "Inside"} & set(listed),
      "an album with no picture anywhere is listed; one with a cover file of any case, or a picture in any file, is not")
check(bare.get("title") == "One" and bare.get("year") == "2020" and bare.get("n") == 2 and bare.get("id") == S.art_id(f"{lib}/Bare/One (2020)")
      and bare.get("release", "").endswith("aa") and bare.get("rg", "").endswith("bb"), "it carries its title without the year, and the MusicBrainz ids from its tags")
check("Broken" not in listed, "an album the health check found damaged is left out: nothing is written into damaged files")
Image.new("RGB", (1200, 1200), "orange").save(f"{STATE}/uploads/m1.png")
r = sift("art", str(bare["id"]), f"{STATE}/uploads/m1.png")
pics = [mutagen.flac.FLAC(f"{lib}/Bare/One (2020)/0{k}.flac").pictures for k in (1, 2)]
listed = {i["artist"] for i in load(S.ARTWORK)["items"]}
entry = load(f"{STATE}/bin.json")["entries"][-1]
check(r.returncode == 0 and len(pics[0]) == 1 and len(pics[1]) == 1 and os.path.isfile(f"{lib}/Bare/One (2020)/cover.jpg")
      and entry["decision"] == "art" and entry["album_id"] == bare["id"] and "Bare" not in listed,
      "art writes the picture into a Missing artwork album as into any album, and it leaves the list")
check(os.path.getmtime(f"{lib}/Bare/One (2020)/01.flac") == 1_600_000_000, "its files keep their timestamps")
r = sift("undo", entry["id"])
check(r.returncode == 0 and not mutagen.flac.FLAC(f"{lib}/Bare/One (2020)/01.flac").pictures
      and "Bare" in {i["artist"] for i in load(S.ARTWORK)["items"]}, "Undo takes it out again, and the album is back in Missing artwork")
Image.new("RGB", (1200, 1200), "teal").save(f"{STATE}/uploads/m2.png")
Image.new("RGB", (1200, 1200), "olive").save(f"{STATE}/uploads/m3.png")
r = sift("art-many", str(bare["id"]), f"{STATE}/uploads/m2.png", "612345678", f"{STATE}/uploads/m3.png")
check(r.returncode == 0 and f"done [{bare['id']}]" in r.stdout and "skipped [612345678]" in r.stdout
      and len(mutagen.flac.FLAC(f"{lib}/Bare/One (2020)/02.flac").pictures) == 1,
      "art-many writes each album it can and names the one it can't")
check(load(f"{STATE}/bin.json")["entries"][-1]["album_id"] == bare["id"], "each album gets its own bin entry")
r = sift("art-many", "612345678", "/etc/hostname", ok=False)
check(r.returncode != 0 and "the app saved" in r.stdout + r.stderr, "and refuses a picture from anywhere but the uploads folder")
r = sift("undo", load(f"{STATE}/bin.json")["entries"][-1]["id"])
for d in ("Bare", "Framed", "Inside", "Broken"):
    shutil.rmtree(f"{lib}/{d}")

print("fuse_hidden, vet and the shared cache")
check(S.fuse_skip(f"{DATA}/music-flac/x") and not S.fuse_skip(f"{DL}/x") and not S.fuse_skip(f"{MUSIC}/FLAC/x"),
      ".fuse_hidden files are skipped on the NTFS drive only")
os.makedirs(f"{DL}/Odd", exist_ok=True)
open(f"{DL}/Odd/.fuse_hidden0001", "w").write("a stranger's file")
check(S.leftovers(f"{DL}/Odd") == [".fuse_hidden0001"], "elsewhere one is an ordinary file, so a move takes it along")
shutil.rmtree(f"{DL}/Odd")
os.makedirs(f"{T}/vet", exist_ok=True)
shutil.copy(f"{M}/fake.flac", f"{T}/vet/01.flac"); shutil.copy(f"{M}/real.flac", f"{T}/vet/02.flac"); shutil.copy(f"{M}/fake.flac", f"{T}/vet/03.flac")
state_before = sorted(os.listdir(STATE))
r = sift("vet", f"{T}/vet")
v = json.loads(r.stdout.strip().splitlines()[-1])
check(v["flac"] == 3 and v["low"] == 2 and v["of"] == 3 and v["suspect"] and v["damaged"] == [] and sorted(os.listdir(STATE)) == state_before,
      "vet judges a folder as the queue does, and changes no state")
cache_file = S.fm.CACHE
S.measure(f"{T}/vet/02.flac")                     # this process holds an entry too
S.fm.save_cache()
disk = load(cache_file)
p0 = f"{T}/vet/02.flac"
disk["files"][p0]["edge"] = 0.99                  # another process measured more since we loaded
json.dump(disk, open(cache_file, "w"))
S.fm.cache()["files"][p0].pop("edge", None)
S.fm.save_cache()
check(load(cache_file)["files"][p0].get("edge") == 0.99, "saving the cache never takes back what another process measured")

print("wanted.json, fetch-cover, names and pictures")
json.dump({"900": "2026-01-01T00:00:00"}, open(S.CONF["wanted"], "w"))
S.lidarr = lambda inst, path, method="GET", body=None: {"monitored": True} if method == "GET" else {}
en = S.Entry("x", {"id": 900, "artist": "A", "title": "T"})
en.monitor("flac", 900, False); en.monitor("flac", 901, False)      # 901 monitored outside Sift
check("900" not in load(S.CONF["wanted"]), "unmonitoring takes it out of wanted.json")
S.undo_ops(en.d["ops"], [])
S.drop_journal(en.d)
check(load(S.CONF["wanted"]) == {"900": "2026-01-01T00:00:00"},
      "Undo puts wanted.json back exactly: the old timestamp, and nothing Sift never asked for")
S.lidarr = fake_lidarr
for n in os.listdir(f"{DATA}/music-flac/Art/Fresh"):
    if n.endswith(".jpg"):
        os.remove(f"{DATA}/music-flac/Art/Fresh/{n}")
S.fetch_bytes = lambda url, headers=None: b"\xff\xd8not really a jpeg"
bins_before = len(load(f"{STATE}/bin.json")["entries"])
out = S.fetch_cover_cli("flac", 50)
entry = load(f"{STATE}/bin.json")["entries"][-1]
check(out and os.path.isfile(out) and len(load(f"{STATE}/bin.json")["entries"]) == bins_before + 1
      and entry["ops"] == [{"op": "wrote", "file": out, "sha": S.file_sha(out)}], "fetch-cover is recorded in the bin")
open(out, "wb").write(b"my own scan")
r = sift("undo", entry["id"])
check(r.returncode == 0 and open(out, "rb").read() == b"my own scan", "Undo leaves a cover.jpg replaced by hand since")
os.remove(out)
check(S.fetch_cover_cli("flac", 50) and len(load(f"{STATE}/bin.json")["entries"]) == bins_before + 1, "and is redone after")
r = sift("undo", load(f"{STATE}/bin.json")["entries"][-1]["id"])
check(r.returncode == 0 and not os.path.exists(out), "while one Sift wrote and nobody touched is removed")
name = S.library_name(T, "A", "x" * 119 + " .tail", None)
check(name == os.path.join(T, "A", "x" * 119), "a long name is cut before it is trimmed, so it never ends in a space or a dot")
Image.new("1", (8000, 6000)).save(f"{T}/huge.png")
try:
    S.art_bytes(f"{T}/huge.png")
    huge = None
except RuntimeError as e:
    huge = str(e)
check(huge and "too many pixels" in huge, "a picture of too many pixels is refused before it is decoded")

print("damaged state, releases by id, accents")
open(S.CONF["wanted"], "w").write('{"1": "x", "2"')
try:
    S.mark_wanted(3, True)
    bad = None
except RuntimeError as e:
    bad = str(e)
check(bad and "won't parse" in bad and open(S.CONF["wanted"]).read() == '{"1": "x", "2"',
      "a wanted.json that won't parse stops the job, and is never written over with one album")
json.dump({}, open(S.CONF["wanted"], "w"))
rel = {"releases": [{"release": "00000000-0000-4000-8000-00000000000a"}, {"release": "00000000-0000-4000-8000-00000000000b"}]}
check(S.pick_release(rel, "refetch", "00000000-0000-4000-8000-00000000000b") == "00000000-0000-4000-8000-00000000000b"
      and S.pick_release(rel, "refetch", 0) == "00000000-0000-4000-8000-00000000000a", "a release is taken by its MBID, or a position from the shell")
try:
    S.pick_release(rel, "refetch", "00000000-0000-4000-8000-00000000000c")
    gone = None
except RuntimeError as e:
    gone = str(e)
check(gone and "no longer offered" in gone, "and one the list no longer has is refused, never swapped for another")
os.makedirs(f"{T}/names/Bj\u00f6rk/Homogenic", exist_ok=True)
nfd = "Bjo\u0308rk"
check(S.library_name(f"{T}/names", nfd, "HOMOGENIC", None) == f"{T}/names/Bj\u00f6rk/Homogenic",
      "filing merges an artist spelled with a combining accent, and an album title differing only in case")
os.makedirs(f"{MUSIC}/MP3/Art/Fresh", exist_ok=True)
out = S.fetch_cover_cli("mp3", 50)
check(out and load(f"{STATE}/bin.json")["entries"][-1]["album_id"] is None, "an MP3 album's fetched cover claims no Lidarr-FLAC album id")
os.remove(out); shutil.rmtree(f"{MUSIC}/MP3/Art/Fresh")
dl = S.fm.load_json(S.DOWNLOADS, {"items": []})
twins = {"items": [{"id": 1, "_dir": T, "name": "a"}, {"id": 1, "_dir": T, "name": "b"}]}
S.fm.save_json(S.DOWNLOADS, twins)
r = sift("download", "1", "bin", ok=False)
check(r.returncode != 0 and "share id" in r.stdout + r.stderr, "two downloads hashed to one id are refused, not guessed between")
S.fm.save_json(S.DOWNLOADS, dl)

# Sleeve's Send to Soulseek: its claimed folders are neither listed nor touched, and
# sleeve-file files one by the shared naming rule, as an undoable bin entry
claims = f"{T}/sleeve-entries.json"
S.SLEEVE_ENTRIES = claims
os.makedirs(f"{DL}/Sleeve Grab", exist_ok=True)
tone(f"{DL}/Sleeve Grab/01.flac", "flac")
json.dump({"entries": [{"kind": "want", "soulseek": {"folder": "Sleeve Grab", "state": "downloading"}}]}, open(claims, "w"))
S.lidarr = lambda inst, path, method="GET", body=None: [] if path.startswith("/album/lookup") else fake_lidarr(inst, path, method, body)
check("Sleeve Grab" not in {i["name"] for i in S.scan_downloads()}, "a folder Sleeve has claimed isn't listed in Downloads")
import io, contextlib
def sleeve_file(*a):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        S.sleeve_file(*a)
    return json.loads(out.getvalue().strip().splitlines()[-1])
check("error" in sleeve_file(f"{DL}/Mp3Keep", "A", "B", "2020") if os.path.isdir(f"{DL}/Mp3Keep") else True,
      "sleeve-file refuses a folder Sleeve hasn't claimed")
r = sleeve_file(f"{DL}/Sleeve Grab", "Space Afrika", "Honest: Labour", "2021-05-01")
artist_dir = next(d for d in os.listdir(f"{MUSIC}/FLAC") if d.casefold() == "space afrika")
check(r.get("dest") == f"{MUSIC}/FLAC/{artist_dir}/Honest_ Labour" and os.path.isfile(r["dest"] + "/01.flac")
      and not os.path.exists(f"{DL}/Sleeve Grab"), "sleeve-file files it Artist/Album, no year, under the existing artist folder, as Keep as is would")
entry = load(f"{STATE}/bin.json")["entries"][-1]
check(entry["decision"] == "sleeve_file", "and records it in the bin")
os.makedirs(f"{DL}/Sleeve Grab", exist_ok=True)
tone(f"{DL}/Sleeve Grab/01.flac", "flac")
check("already there" in sleeve_file(f"{DL}/Sleeve Grab", "Space Afrika", "Honest: Labour", "2021").get("error", ""),
      "an existing destination is refused, never overwritten")
shutil.rmtree(f"{DL}/Sleeve Grab")
S.lidarr = real_lidarr
r = sift("undo", entry["id"])
check(r.returncode == 0 and not os.path.exists(f"{MUSIC}/FLAC/{artist_dir}/Honest_ Labour") and os.path.isfile(f"{DL}/Sleeve Grab/01.flac"), "and Undo takes it out of the library, back to the downloads")
S.SLEEVE_ENTRIES = "/nonexistent/entries.json"

print("taking an album off Soularr's wanted list")
json.dump({"checked": "x", "items": [{"id": 77, "artist": "Far", "title": "Away", "year": "2001", "type": "Album", "cover": False}]},
          open(f"{STATE}/soularr-wanted.json", "w"))
open(API, "w").close()
check(sift("unwant", "78", ok=False).returncode != 0, "unwant refuses an album that isn't on the list")
r = sift("unwant", "77")
calls = [json.loads(l) for l in open(API)]
entry = load(f"{STATE}/bin.json")["entries"][-1]
check(r.returncode == 0 and ["flac", "PUT", "/album/monitor", {"albumIds": [77], "monitored": False}] in calls
      and entry["decision"] == "unwant" and entry["album_id"] == 77
      and load(f"{STATE}/soularr-wanted.json")["items"] == [], "unwant unmonitors it, records it in the bin and drops it from the list")
open(API, "w").close()
r = sift("undo", entry["id"])
calls = [json.loads(l) for l in open(API)]
check(r.returncode == 0 and ["flac", "PUT", "/album/monitor", {"albumIds": [77], "monitored": True}] in calls,
      "and Undo monitors it again")

print("adding an album to Soularr's wanted list")
calls = []
def wanter(inst, path, method="GET", body=None):
    calls.append((inst, method, path, body))
    if path.startswith("/album/lookup?term=lidarr%3Amb-new"):
        return [{"foreignAlbumId": "mb-new", "title": "New One", "artist": {"artistName": "Fresh Face"}}]
    if path.startswith("/album/lookup"):
        return [{"foreignAlbumId": "mb-new", "title": "New One", "releaseDate": "2019-03-01", "albumType": "Album",
                 "secondaryTypes": ["Live"], "disambiguation": "deluxe", "artist": {"artistName": "Fresh Face"}},
                {"foreignAlbumId": "mb-far", "id": 77, "title": "Away", "artist": {"artistName": "Far"}}, {"no": "mbid"}]
    if path == "/album" and method == "POST":
        return {"id": 88, "artistId": 9}
    if path == "/artist/9" and method == "GET":
        return {"id": 9, "artistName": "Fresh Face", "monitored": False}
    if path == "/album/88":
        return {"monitored": False}
    if path.startswith("/wanted/missing"):
        return {"records": [{"id": 77, "title": "Away", "artist": {"artistName": "Far"}}], "totalRecords": 1}
    if path.startswith("/command"):
        return []
    return fake_lidarr(inst, path, method, body)
S.lidarr = wanter
json.dump({"checked": "x", "items": [{"id": 77, "artist": "Far", "title": "Away", "cover": False}]}, open(f"{STATE}/soularr-wanted.json", "w"))
found = S.want_search("fresh face new one")
sid = load(f"{STATE}/want-search.json")["id"]
check([(i["title"], i["more"], i["note"], i["wanted"]) for i in found] == [("New One", "Live", "deluxe", False), ("Away", "", "", True)]
      and found[0]["_mbid"] == "mb-new", "a search lists MusicBrainz's albums, saying which are already wanted, and keeps their ids")
def lookup_fails(inst, path, method="GET", body=None):
    raise urllib.error.HTTPError(path, 503, "Service Unavailable", {}, None)
S.lidarr = lookup_fails
check(S.want_search("daft punk") == [] and load(f"{STATE}/want-search.json")["failed"],
      "a search Lidarr fails on (a 503) is recorded as failed, for the app to say so")
S.lidarr = wanter
found = S.want_search("fresh face new one")
sid = load(f"{STATE}/want-search.json")["id"]
try:
    S.want_add(sid + 1, 0); refused = False
except SystemExit:
    refused = True
check(refused, "an add from a search that has been replaced is refused")
try:
    S.want_add(sid, 1); refused = False
except SystemExit:
    refused = True
check(refused, "an album already on the wanted list is refused")
json.dump({"88": {"mbid": "mb-new", "artist": "Fresh Face", "album": "New One"}}, open(S.CONF["returned"], "w"))
json.dump({"88": {"album_id": 88, "failed_at": "2026-12-01"}, "5": {"album_id": 5}}, open(S.CONF["denylist"], "w"))
calls.clear()
S.want_add(sid, 0)
entry = load(f"{STATE}/bin.json")["entries"][-1]
check(any(c[1] == "POST" and c[2] == "/album" and c[3]["foreignAlbumId"] == "mb-new" for c in calls)
      and ("flac", "PUT", "/artist/9", {"id": 9, "artistName": "Fresh Face", "monitored": True}) in calls
      and ("flac", "PUT", "/album/monitor", {"albumIds": [88], "monitored": True}) in calls,
      "adding a new album puts it in Lidarr-FLAC, monitors its artist (or Lidarr won't list it as missing) and the album")
check(entry["decision"] == "want" and entry["album_id"] == 88 and "88" not in load(S.CONF["returned"])
      and list(load(S.CONF["denylist"])) == ["5"] and "88" in load(S.CONF["wanted"]),
      "it is a bin entry, off the returned ledger and Soularr's failed-import denylist, and on wanted.json")
S.lidarr = real_lidarr
open(API, "w").close()
r = sift("undo", entry["id"])
calls = [json.loads(l) for l in open(API)]
check(r.returncode == 0 and ["flac", "PUT", "/album/monitor", {"albumIds": [88], "monitored": False}] in calls
      and load(S.CONF["returned"])["88"]["mbid"] == "mb-new" and load(S.CONF["denylist"])["88"]["failed_at"] == "2026-12-01"
      and "88" not in load(S.CONF["wanted"]), "and Undo puts monitoring back as it was, and both ledger entries")

print("trying again for an album Soularr skips")
S.lidarr = wanter
json.dump({"77": {"album_id": 77}}, open(S.CONF["denylist"], "w"))
S.scan_wanted()
check(load(f"{STATE}/soularr-wanted.json")["items"][0]["skipped"], "the wanted list marks an album on Soularr's denylist")
check(S.want_search("far away")[1]["wanted"] is False, "and a search offers it again, rather than saying it is already wanted")
try:
    S.want_retry(78); refused = False
except SystemExit:
    refused = True
check(refused, "Try again refuses an album that isn't skipped")
S.want_retry(77)
entry = load(f"{STATE}/bin.json")["entries"][-1]
check(entry["decision"] == "retry" and load(S.CONF["denylist"]) == {} and "77" in load(S.CONF["wanted"]),
      "Try again takes it off the denylist, keeps it monitored and protected from maintenance, as a bin entry")
S.lidarr = real_lidarr
r = sift("undo", entry["id"])
check(r.returncode == 0 and load(S.CONF["denylist"]) == {"77": {"album_id": 77}}, "and Undo puts it back on the denylist")
# want-clear (what want.mjs add runs): off the returned ledger and the denylist, as a bin entry Undo reverses
json.dump({"88": {"mbid": "mb-new", "artist": "Fresh Face", "album": "New One"}}, open(S.CONF["returned"], "w"))
json.dump({"88": {"album_id": 88, "failed_at": "2026-12-01"}, "5": {"album_id": 5}}, open(S.CONF["denylist"], "w"))
S.lidarr = lambda inst, path, method="GET", body=None: ({"title": "New One", "artist": {"artistName": "Fresh Face"}}
    if path == "/album/88" else real_lidarr(inst, path, method, body))
S.want_clear(88)
S.lidarr = fake_lidarr
entry = load(f"{STATE}/bin.json")["entries"][-1]
check(entry["decision"] == "want" and "88" not in load(S.CONF["returned"]) and list(load(S.CONF["denylist"])) == ["5"],
      "want-clear takes the album off the returned ledger and the denylist, as a bin entry")
r = sift("undo", entry["id"])
check(r.returncode == 0 and load(S.CONF["returned"])["88"]["mbid"] == "mb-new" and load(S.CONF["denylist"])["88"]["failed_at"] == "2026-12-01",
      "and Undo puts both back")

shutil.rmtree(T)
print(f"\n{'all passed' if not failures else f'{failures} FAILED'}")
sys.exit(1 if failures else 0)
