#!/usr/bin/env python3
"""Sift's engine: builds the review queue and carries out decisions. See ~/sift/README.md.

    sift.py check                      classify every FLAC album, write queue.json
    sift.py resolve ID DECISION        keep_flac | keep_mp3 | bin_album | refetch | watch_on | watch_off
    sift.py resolve ID refetch N       re-fetch, looking for the album's Nth release in the list
    sift.py undo ENTRY                 reverse a decision that is still in the bin
    sift.py empty-bin [DAYS]           delete everything in the bin, or entries older than DAYS - the only delete
    sift.py resolve-many DECISION IDS  keep_flac | keep_mp3 | refetch for ids 1,2,3, one bin entry each
    sift.py apply-staged SPEC          id:decision[:release],... approved in the app, one bin entry each
    sift.py health MINUTES             check the FLAC library for damaged or converted files, for so long
    sift.py strip-id3 [FOLDER...]      cut ID3v1 tags off the end of intact library FLACs (undo in the bin)
    sift.py adopt PATH LABEL           shell only: put an existing folder in the bin
    sift.py downloads                  list slskd's hand-made downloads, write downloads.json
    sift.py want-search TERMS          look an album up on MusicBrainz via Lidarr-FLAC, write want-search.json
    sift.py want-add SEARCH N          put result N of that search on Soularr's wanted list (Undo unmonitors)
    sift.py want-clear ALBUM_ID        shell only: take a Lidarr-FLAC album off the returned ledger and Soularr's denylist (Undo puts both back)
    sift.py want-retry ID              take a wanted album off Soularr's failed-import denylist (Undo puts it back)
    sift.py unwant ID                  take a Lidarr-FLAC album off Soularr's wanted list (unmonitor; Undo re-monitors)
    sift.py download ID ACTION         import | import-anyway | add | keep | keep-find | bin | release N, for a listed download
    sift.py fetch-cover INST ALBUM     shell only: put a cover.jpg beside an imported album that has none
    sift.py art ID FILE                write a picture the app saved under state/uploads into the album's files
    sift.py art-many ID FILE [ID FILE...]  the same for several Missing artwork albums, one bin entry each
    sift.py artwork                    list the FLAC library's albums with no artwork, write artwork.json

    sift.py pair ID M F                MP3 track M is FLAC track F (indexes into the album)
    sift.py unpair ID M                forget a hand-made pair
    sift.py bin-track ID F             put one FLAC track in the bin
    sift.py reorder ID 2,0,1,...       renumber and rename FLAC tracks into this order
    sift.py one-album ID on|off        the whole FLAC folder is this album
    sift.py block-user ID              add the Soulseek user this album came from to Soularr's ignored_users

The web app only ever runs the first six, with an album id or bin entry id it has checked
against queue.json / bin.json. Every path comes from those files, never from the browser.

Classification is flac_migrate.build_plan(), the same code the migration used, so an album
lands in Ready only after every FLAC file passes `flac -t` and every MP3 track matches a
FLAC track by fingerprint, and most FLAC tracks reach above SUSPECT_HZ (a FLAC that stops
lower is usually a converted MP3, and waits in Suspect FLAC instead).
"""
import base64, collections, math, unicodedata, fcntl, hashlib, hmac, json, os, re, shutil, sqlite3, subprocess, sys, time, \
    urllib.parse, urllib.request, uuid, zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

# flac_migrate sits beside this file; sleeve_state and the data stay in ~/claude-roon
sys.path.insert(1, os.path.expanduser("~/claude-roon"))
import flac_migrate as fm
import added
import sleeve_state
import mutagen, mutagen.flac, mutagen.id3

STATE = os.environ.get("SIFT_STATE", os.path.expanduser("~/.local/state/sift"))
CONF = {
    "flac_src": fm.FLAC_SRC,                       # Soularr's library, on /mnt/roon-data
    "mp3_root": fm.MP3_ROOT,                       # both of these on /mnt/roon-music
    "flac_dest": fm.FLAC_DEST,
    "bins": {"/mnt/roon-music": "/mnt/roon-music/Sift-bin",
             "/mnt/roon-data": "/mnt/roon-data/Sift-bin",
             "/DATA/AppData/slskd": "/DATA/AppData/slskd/Sift-bin"},
    "plain_bins": ["/DATA/AppData/slskd"],        # on the root disk, so no mount to check
    "ntfs_bins": ["/mnt/roon-data"],              # ntfs-3g: deleted-but-open files linger as .fuse_hidden*
    # slskd's downloads folder, and the same folder as each Lidarr container sees it (None
    # when that Lidarr has no mount for it). _keep is Simon's own and is never listed.
    "downloads_dir": "/DATA/AppData/slskd/downloads",
    "downloads_in": {"flac": "/data/slskd_downloads", "mp3": None},
    "downloads_skip": ["_keep"],
    "migrated": fm.MIGRATED,
    "returned": fm.RETURNED,
    "damaged": os.path.join(fm.HERE, "flac-damaged.json"),
    # library albums sent back to Soularr from Library health, with the copies they replaced
    "refetched": os.path.join(STATE, "refetched.json"),
    # Lidarr-FLAC albums Sift has asked to be searched for (refetch, watch, keep-and-find).
    # soularr_maintenance.py reads this and leaves them monitored, as it does Sleeve's sends
    "wanted": os.path.join(STATE, "wanted.json"),
    "quarantine": fm.QUARANTINE,                   # where the migration retired MP3s to
    "flac_api": fm.FLAC_API, "flac_config": "/DATA/AppData/lidarr-flac/config/config.xml",
    "mp3_api": "http://localhost:8686/api/v1", "mp3_config": "/DATA/AppData/lidarr/config/config.xml",
    "flac_db": fm.FLAC_DB, "mp3_db": fm.MP3_DB,
    "transfers_db": "file:/DATA/AppData/slskd/data/transfers.db?mode=ro",
    "soularr_config": "/DATA/AppData/soularr/config.ini",
    # Soularr's failed-import denylist (failed_import_denylist = True): an album downloaded but
    # not imported is listed here by Lidarr-FLAC id and never searched for again
    "denylist": "/DATA/AppData/soularr/failed_imports.json",
    "jot_url": "http://127.0.0.1:8300/api/jot", "jot_auth": os.path.expanduser("~/jot/auth.json"),
}
if os.environ.get("SIFT_CONF"):                    # the test suite's sandbox
    CONF.update(json.load(open(os.environ["SIFT_CONF"])))
if os.environ.get("SIFT_CACHE"):                   # likewise, so tests never touch the real check cache
    fm.CACHE = os.environ["SIFT_CACHE"]

QUEUE = os.path.join(STATE, "queue.json")
BIN = os.path.join(STATE, "bin.json")
# albums Simon added himself, for the Recently added page: see bin/added.py
ADDED = os.path.join(STATE, "added.json")
COVERS = os.path.join(STATE, "covers")
# Simon's own calls on an album: tracks he paired by hand, folders he says are one album
OVERRIDES = os.path.join(STATE, "overrides.json")
LOG = os.path.join(STATE, "sift.log")
# what left bin.json: emptied, undone, or failed partway through a batch
HISTORY = os.path.join(STATE, "history.json")
NOTIFY = os.path.join(STATE, "notify.json")
# the nightly check of the whole FLAC library: results per album folder, and dismissals
HEALTH = os.path.join(STATE, "health.json")
# decisions in progress, one file each, until they reach bin.json
PENDING = os.path.join(STATE, "pending")

QUEUES = {"retire": "ready", "no_mp3": "ready", "unconfirmed": "different",
          "keep_mp3": "lineup", "damaged": "damaged", "manual": "look",
          "collision": "look", "wait": "arriving"}

# A FLAC made from an MP3 has nothing above the MP3's lowpass. Measured on 16 Sep 2026 across
# the queue: CD-rate FLACs reach 21-22 kHz, LAME 320 stops near 20 kHz, 192 kbps near 19 kHz,
# 128 kbps near 16 kHz. Old tape and lo-fi recordings can stop lower too, so it's a flag.
SUSPECT_HZ = 20500
# An encoder's lowpass is a cliff: just below it the spectrum is still near full strength.
# Tape, cassette and filtered lo-fi fade out over kilohertz instead. "edge" is the strength
# 0.1-0.6 kHz below the cutoff over the strength 2-4 kHz below it. Measured on 14 Oct 2026:
# LAME 128/192/320/V0 transcodes 0.19-0.72; ambient and tape albums Simon kept 0.05-0.09.
SHARP_EDGE = 0.15
HEALTH_RULE = [SUSPECT_HZ, SHARP_EDGE]   # a health record made under another rule is checked again
MEASURE_SECONDS = 60       # the spectrum is taken over this much from the middle of a track


def log(msg):
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def now():
    return datetime.now().isoformat(timespec="seconds")


# albums put on Recently added by this run: once it ends, Missing artwork is listed again, so a
# new one with no picture links to Edit artwork straight away rather than after the next check
ARRIVED = []


class Lock:
    """One writer at a time: the scheduled check and the web app share this."""
    def __init__(self, wait=True):
        self.f = open(os.path.join(STATE, "lock"), "w")
        self.wait = wait

    def __enter__(self):
        try:
            fcntl.flock(self.f, fcntl.LOCK_EX | (0 if self.wait else fcntl.LOCK_NB))
        except BlockingIOError:
            raise SystemExit("another Sift job is running")
        try:
            load_record(BIN, None)                # a bin.json that won't parse stops us before anything moves
        except RuntimeError:
            self.__exit__()
            raise
        recover()
        return self

    def __exit__(self, *a):
        fcntl.flock(self.f, fcntl.LOCK_UN)


# ---- Lidarr --------------------------------------------------------------------

def api_key(inst):
    """Read from Lidarr's own config, so no key lives in this repo."""
    with open(CONF[f"{inst}_config"]) as f:
        return re.search(r"<ApiKey>([^<]+)</ApiKey>", f.read()).group(1)


def lidarr(inst, path, method="GET", body=None):
    if os.environ.get("SIFT_FAKE_API"):            # tests: record the call, pretend it worked
        with open(os.environ["SIFT_FAKE_API"], "a") as f:
            f.write(json.dumps([inst, method, path, body]) + "\n")
        if method == "GET" and path.startswith(("/manualimport", "/album/lookup", "/rootfolder", "/command/")):
            # the test writes what Lidarr would say, keyed by the start of the path
            fake = json.load(open(os.environ["SIFT_FAKE_LIDARR"])) if os.environ.get("SIFT_FAKE_LIDARR") else {}
            return next((v for k, v in fake.items() if path.startswith(k)), [] if path.startswith(("/manualimport", "/album/lookup", "/rootfolder")) else {"status": "completed"})
        if method == "GET":
            return {"monitored": True, "anyReleaseOk": True, "releases": [{"foreignReleaseId": "rel-a", "monitored": True},
                                                    {"foreignReleaseId": "rel-b", "monitored": False}]}
        return {"id": 1}
    req = urllib.request.Request(
        CONF[f"{inst}_api"] + path, method=method,
        headers={"X-Api-Key": api_key(inst), "Content-Type": "application/json"},
        data=json.dumps(body).encode() if body is not None else None)
    raw = urllib.request.urlopen(req, timeout=120).read()
    return json.loads(raw) if raw else {}


def rescan(inst):
    """Let Lidarr notice moved files. A whole-library rescan, queued in Lidarr, not awaited."""
    try:
        lidarr(inst, "/command", "POST", {"name": "RescanFolders"})
    except Exception as e:
        log(f"WARNING: {inst} rescan not queued ({e})")


# ---- queue ---------------------------------------------------------------------

COVER_PX = 600


def shrink(path):
    """Covers can be 15 MB scans; the page never shows one wider than a phone."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            if max(im.size) <= COVER_PX and im.format == "JPEG":
                return
            im = im.convert("RGB")
            im.thumbnail((COVER_PX, COVER_PX))
            im.save(path + ".tmp", "JPEG", quality=85)
        os.replace(path + ".tmp", path)
    except Exception:
        pass                                      # an odd picture is served as it is


def cover(item_id, side, folders, files):
    """Save one picture for this side of the album, from a folder image or embedded art."""
    os.makedirs(COVERS, exist_ok=True)
    out = os.path.join(COVERS, f"{item_id}-{side}.jpg")
    if os.path.exists(out):
        return True
    for d in folders:
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        pics = [n for n in names if n.lower().endswith((".jpg", ".jpeg", ".png"))]
        pics.sort(key=lambda n: (not n.lower().startswith(("cover", "folder", "front")), n))
        if pics:
            shutil.copyfile(os.path.join(d, pics[0]), out)
            shrink(out)
            return True
    for p in files[:3]:
        try:
            m = mutagen.File(p)
            data = None
            if getattr(m, "pictures", None):
                data = m.pictures[0].data
            elif m.tags is not None:
                apic = [t for k, t in m.tags.items() if k.startswith("APIC")]
                data = apic[0].data if apic else None
            if data:
                with open(out, "wb") as f:
                    f.write(data)
                shrink(out)
                return True
        except Exception:
            continue
    return False


def covers(item_id, flac_folders, flac_files, mp3_folders, mp3_files):
    """Both sides' pictures, and the album's own picture: the FLAC's, else the MP3's."""
    sides = {"flac": cover(item_id, "flac", flac_folders, flac_files),
             "mp3": bool(mp3_files) and cover(item_id, "mp3", mp3_folders, mp3_files)}
    main = os.path.join(COVERS, f"{item_id}.jpg")
    if not os.path.exists(main):
        for side in ("flac", "mp3"):
            if sides[side]:
                shutil.copyfile(os.path.join(COVERS, f"{item_id}-{side}.jpg"), main)
                break
    return os.path.exists(main), [k for k, v in sides.items() if v]


def measure(path):
    """Where the spectrum stops, and integrated loudness (EBU R128), from one decode.
    Cached with the file's other facts, so it is redone only when the file changes."""
    e = fm.file_entry(path)
    if "cutoff" in e and "lufs" in e and ("edge" in e or not stops_below(e.get("cutoff"))):
        return e
    secs = fm.duration(path) or 0
    start = max(0.0, secs / 2 - MEASURE_SECONDS / 2)
    w, h = 128, 512
    graph = (f"[0:a]asplit=2[l][s];[l]ebur128=framelog=quiet,anullsink;"
             f"[s]atrim=start={start:.1f}:duration={MEASURE_SECONDS},aformat=channel_layouts=mono,"
             f"showspectrumpic=s={w}x{h}:legend=0:saturation=0:win_func=bharris[v]")
    cutoff = lufs = edge = None
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-v", "info", "-i", path,
                            "-filter_complex", graph, "-map", "[v]", "-frames:v", "1",
                            "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                           capture_output=True, timeout=600)
        if r.returncode != 0:
            return e                              # killed or failed: not cached, measured again next time
        err = r.stderr.decode("utf-8", "replace")
        rate = re.search(r"Audio: .*?, (\d+) Hz", err)
        if len(r.stdout) != w * h or not rate:
            return e                              # unreadable output: not cached, measured again next time
        # rows run from the top of the spectrum down; a row counts once its mean
        # brightness is off the floor, which a genuine recording's noise always is
        rows = [sum(r.stdout[y * w:(y + 1) * w]) / w for y in range(h)]
        if max(rows) >= 20:                      # not silence
            top = next(y for y, v in enumerate(rows) if v >= 1)
            per = int(rate.group(1)) / 2 / h          # Hz per row
            cutoff = round((h - top) * per)
            near = rows[top + math.ceil(90 / per):top + math.ceil(600 / per)]
            ref = sorted(rows[top + round(2000 / per):top + round(4000 / per)])
            if near and ref and ref[len(ref) // 2] > 0:
                edge = round(sum(near) / len(near) / ref[len(ref) // 2], 2)
        found = re.findall(r"I:\s+(-?[\d.]+) LUFS", err)
        if found and float(found[-1]) > -70:
            lufs = float(found[-1])
    except (subprocess.TimeoutExpired, OSError):
        return e                                  # not cached: measured again next time
    with fm._cache_lock:
        e["cutoff"], e["lufs"], e["edge"] = cutoff, lufs, edge
    return e


def stops_below(cutoff):
    return bool(cutoff) and cutoff < SUSPECT_HZ


def stops_short(t):
    """A track that stops below SUSPECT_HZ with an encoder's sharp edge. A gentle roll-off
    is the recording; an edge that couldn't be measured counts as sharp."""
    return stops_below(t.get("cutoff")) and (t.get("edge") is None or t["edge"] >= SHARP_EDGE)


def tracks(files, flac=False, checks=True):
    if flac and checks:
        fm.flac_damaged(files)
    if checks:
        with ThreadPoolExecutor(6) as ex:
            list(ex.map(measure, files))
    out = []
    for p in files:
        i = fm.file_info(p)
        t = {"name": os.path.basename(p), "title": i.get("title") or "",
             "secs": round(i["secs"], 1) if i.get("secs") else None, "fmt": i.get("fmt") or "",
             "track": i.get("track"), "disc": i.get("disc")}
        if flac and i.get("damaged"):
            t["damaged"] = True
            t["decoded_s"] = i.get("decoded_s")
            t["bad_at"] = i.get("bad_at") or []
        if checks:
            t["cutoff"], t["lufs"] = i.get("cutoff"), i.get("lufs")
            t["edge"] = i.get("edge")
            t["short"] = stops_short(i)
        out.append(t)
    return out


def suspect(item):
    """Flag an album whose FLAC tracks mostly stop short, as a converted MP3's would."""
    cuts = [t["cutoff"] for t in item["flac"]["tracks"] if t.get("cutoff")]
    low = sorted(t["cutoff"] for t in item["flac"]["tracks"] if stops_short(t))
    item["suspect"] = None
    if cuts and len(low) * 2 > len(cuts):
        mp3 = sorted(t["cutoff"] for t in (item["mp3"] or {}).get("tracks", []) if t.get("cutoff"))
        item["suspect"] = {"low": len(low), "of": len(cuts), "hz": low[len(low) // 2],
                           "mp3_hz": mp3[len(mp3) // 2] if mp3 else None}
        note = (f"Possibly a converted MP3: {len(low)} of {len(cuts)} FLAC tracks stop around "
                f"{low[len(low) // 2] / 1000:.1f} kHz")
        if item["suspect"]["mp3_hz"]:
            note += f" (the MP3 stops around {item['suspect']['mp3_hz'] / 1000:.1f} kHz)"
        item["reasons"].insert(0, note)
        item["_reasons"].insert(0, note)
    return item


# ---- release details -----------------------------------------------------------

TAGS = ["album", "albumartist", "date", "originaldate", "label", "catalognumber", "barcode",
        "media", "releasecountry", "releasestatus", "musicbrainz_albumid",
        "musicbrainz_releasegroupid", "genre"]
_releases = {}


def releases(inst):
    """Every album's release as Lidarr knows it: the release its files were imported as,
    else the one it has selected. One read of the database per build."""
    if inst in _releases:
        return _releases[inst]
    out = {}
    try:
        db = sqlite3.connect(CONF[f"{inst}_db"], uri=True)
        rows = db.execute("""
            select a.Id, a.ForeignAlbumId, a.ReleaseDate, a.AlbumType, r.Id, r.ForeignReleaseId,
                   r.Title, r.Disambiguation, r.ReleaseDate, r.Label, r.Country, r.Media,
                   r.TrackCount, r.Status, r.Monitored,
                   exists(select 1 from Tracks t where t.AlbumReleaseId = r.Id and t.TrackFileId > 0)
            from Albums a join AlbumReleases r on r.AlbumId = a.Id""").fetchall()
    except Exception as e:
        log(f"WARNING: {inst} database not read for release details ({e})")
        rows = []

    def listed(raw, key=None):
        try:
            v = json.loads(raw or "[]")
        except ValueError:
            return ""
        return ", ".join(sorted({str(x.get(key) if key else x) for x in v if (x.get(key) if key else x)}))
    for (aid, rg, first, kind, rid, mbid, title, dis, date, label, country, media,
         count, status, mon, has_files) in rows:
        rank = (has_files, mon)
        if aid in out and out[aid]["_rank"] >= rank:
            continue
        out[aid] = {"_rank": rank, "release": mbid, "release_group": rg,
                    "title": title + (f" ({dis})" if dis else ""), "date": (date or "")[:10],
                    "original": (first or "")[:10], "type": kind, "label": listed(label),
                    "country": listed(country), "format": listed(media, "format"),
                    "tracks": count, "status": status}
    _releases[inst] = out
    return out


def release_options(album_id, inst="flac"):
    """Lidarr-FLAC's releases for an album, for choosing which one Soularr looks for. The
    browser picks by index into this list; the engine finds the release again by MBID."""
    try:
        db = sqlite3.connect(CONF[f"{inst}_db"], uri=True)
        rows = db.execute("""select ForeignReleaseId, Title, Disambiguation, ReleaseDate, Country, Label,
                                    Media, TrackCount, Monitored
                             from AlbumReleases where AlbumId = ? order by ReleaseDate, Id""", (album_id,)).fetchall()
    except Exception:
        return []
    out = []
    for mbid, title, dis, date, country, label, media, count, mon in rows:
        def listed(raw, key=None):
            try:
                v = json.loads(raw or "[]")
            except ValueError:
                return ""
            return ", ".join(sorted({str(x.get(key) if key else x) for x in v if (x.get(key) if key else x)}))
        out.append({"release": mbid, "title": title + (f" ({dis})" if dis else ""), "date": (date or "")[:10],
                    "country": listed(country), "label": listed(label), "format": listed(media, "format"),
                    "tracks": count, "selected": bool(mon)})
    return out


def details(inst, album_id, files):
    d = {k: v for k, v in releases(inst).get(album_id, {}).items() if not k.startswith("_")} \
        if inst and album_id else {}
    tags = {}
    try:
        m = mutagen.File(files[0], easy=True) if files else None
        for k in TAGS:
            if m and m.get(k):
                tags[k] = "; ".join(str(v) for v in m[k])[:200]
    except Exception:
        pass
    d["tags"] = tags
    # rsync -t and Lidarr's import keep mtimes, so the newest file is when the album arrived
    try:
        newest = max(os.path.getmtime(p) for p in files)
        d["imported"] = datetime.fromtimestamp(newest).strftime("%Y-%m-%dT%H:%M:%S")
    except (ValueError, OSError):
        pass
    return d


def binned_copy(path):
    """Where a folder that has left the library is now: still in place, or somewhere in the
    bin, found through the move that took it (or a folder above it) there."""
    if os.path.isdir(path):
        return path
    for e in fm.load_json(BIN, {"entries": []})["entries"]:
        for o in e["ops"]:
            if o["op"] == "move" and (path == o["from"] or path.startswith(o["from"] + "/")):
                there = o["to"] + path[len(o["from"]):]
                if os.path.isdir(there):
                    return there
    return None


def refetch_reference(rec):
    """The copy a refetched album replaced, if it is still in the bin: the MP3 it was first
    retired against, else the library FLAC Library health binned."""
    mp3 = [binned_copy(os.path.join(CONF["quarantine"], os.path.relpath(d, CONF["mp3_root"])))
           or binned_copy(d) for d in rec.get("mp3_dirs", [])]
    if mp3 and all(mp3):
        files = fm.folder_audio(mp3)
        if files:
            return "MP3", files
    old = rec.get("old_flac") and binned_copy(rec["old_flac"])
    files = fm.folder_audio([old]) if old else []
    return ("FLAC", files) if files else (None, [])


def refetched(e):
    """A no-MP3 album that is really a library album refetched from Library health: checked
    against the copy it replaced, so a good one can go through Stage all like any other."""
    rec = fm.load_json(CONF["refetched"], {}).get(str(e["flac_id"]))
    if not rec:
        return None
    day = datetime.fromisoformat(rec["at"]).strftime("%-d %b")
    kind, ref = refetch_reference(rec)
    out = {"on": rec["at"], "against": kind}
    if not ref:
        out["reason"] = (f"Refetched from Library health on {day}; the copy it replaced has left the bin, "
                         "so there is nothing to compare it with; every FLAC file decodes cleanly")
        return out
    odd = [t for t in fm.match_tracks(ref, e["flac_files"]) if not t["same"]]
    what = "the MP3 it first replaced" if kind == "MP3" else "the library copy it replaced"
    if odd:
        out["queue"] = "different"
        out["reason"] = (f"Refetched from Library health on {day}; {len(odd)} of {len(ref)} tracks of {what} "
                         "(still in the bin) have no fingerprint match: " + ", ".join(t["mp3"] for t in odd[:3]))
    else:
        out["queue"] = "ready"
        out["reason"] = (f"Refetched from Library health on {day}; every track matches {what} "
                         "(still in the bin) by fingerprint, and every FLAC file decodes cleanly")
    return out


def item_from_plan(e, hold):
    q = QUEUES[e["status"]]
    reasons = list(e["notes"])
    again = refetched(e) if e["status"] == "no_mp3" and e.get("flac_files") else None
    if again:
        reasons.insert(0, again["reason"])
        if again.get("queue"):
            e = {**e, "status": "refetched"}
            q = again["queue"]
    if e["status"] == "retire":
        reasons.insert(0, "Every track matches, and every FLAC file decodes cleanly")
    elif e["status"] == "no_mp3" and not again:
        reasons.insert(0, "No MP3 of this album to replace; every FLAC file decodes cleanly")
    flac_files, mp3_files = e.get("flac_files", []), e.get("mp3_files", [])
    if hold:
        reasons.append("An earlier damaged copy is also held; any decision puts it in the bin")
    has_mp3 = bool(mp3_files)
    allowed = []
    if q in ("ready", "different", "lineup") and not e.get("mp3_shared") \
            and not e.get("damaged_files") and not os.path.exists(e["dest"]):
        allowed.append("keep_flac")
    if q == "arriving":
        allowed = []
    else:
        if has_mp3:
            allowed.append("keep_mp3")
        elif e["status"] in ("no_mp3", "refetched"):
            # nothing was replaced, so there is no Keep MP3 to throw it out with:
            # Put in the bin is the only way to say this album was never wanted
            allowed.append("bin_album")
        allowed += ["refetch", "watch"]
    main, sides = covers(e["flac_id"], [e["flac_dir"]], flac_files, e.get("mp3_dirs", []), mp3_files)
    item = {
        "id": e["flac_id"], "artist": e["artist"], "title": e["title"], "queue": q,
        "status": e["status"], "reasons": reasons, "allowed": allowed,
        "watch": e.get("monitored", False),
        "refetched": {"on": again["on"], "checked": bool(again.get("queue"))} if again else None,
        "flac": {"tracks": tracks(flac_files, flac=True, checks=q != "arriving"),
                 "seconds": e.get("flac_seconds"), "details": details("flac", e["flac_id"], flac_files)},
        "mp3": {"tracks": tracks(mp3_files, checks=q != "arriving"), "seconds": e.get("mp3_seconds"),
                "details": details("mp3", e.get("mp3_id"), mp3_files)} if has_mp3 else None,
        "pairs": [{k: t[k] for k in ("m", "f", "sim", "same")} for t in e.get("track_checks", [])],
        "foreign": bool(e.get("foreign_ids")),
        "reorder": len({os.path.dirname(p) for p in flac_files}) == 1,
        "_status": e["status"],
        "_reasons": list(reasons),
        "cover": main, "covers": sides,
        "_do": {"flac_dir": e["flac_dir"], "dest": e["dest"], "mp3_dirs": e.get("mp3_dirs", []),
                "mp3_id": e.get("mp3_id"), "mbid": e["mbid"],
                "hold": hold["hold"] if hold else None, "foreign_ids": e.get("foreign_ids", []),
                # a shared MP3 folder blocks Keep FLAC, unless every file in it matches
                # this FLAC: then the folder is this album, whatever the MP3 Lidarr filed
                "shared_ok": q in ("ready", "different", "lineup") and bool(e.get("mp3_shared"))
                             and len(e.get("mp3_dirs", [])) == 1 and not e.get("damaged_files")
                             and not os.path.exists(e["dest"])},
        "_files": {"flac": flac_files, "mp3": mp3_files},
    }
    item["releases"] = release_options(e["flac_id"])
    return item if q == "arriving" else suspect(item)


def item_from_hold(k, h):
    flac_files = fm.folder_audio([h["hold"]])
    mp3_files = fm.folder_audio(h["mp3_dirs"])
    broken = fm.flac_damaged(flac_files)
    pairs = fm.match_tracks(mp3_files, flac_files) if mp3_files and flac_files else []
    main, sides = covers(int(k), [h["hold"]], flac_files, h["mp3_dirs"], mp3_files)
    return suspect({
        "id": int(k), "artist": h["artist"], "title": h["title"], "queue": "damaged",
        "status": "damaged",
        "reasons": [fm.count(len(broken), "FLAC file is damaged", "FLAC files are damaged"),
                    "Held in FLAC-damaged; the MP3 is the copy in Roon"],
        "allowed": (["keep_mp3"] if mp3_files else []) + ["refetch", "watch"],
        "watch": h.get("watch", True),
        "flac": {"tracks": tracks(flac_files, flac=True),
                 "seconds": round(sum(fm.duration(p) or 0 for p in flac_files), 1),
                 "details": details("flac", int(k), flac_files)},
        "mp3": {"tracks": tracks(mp3_files),
                "seconds": round(sum(fm.duration(p) or 0 for p in mp3_files), 1),
                "details": details("mp3", h.get("mp3_id"), mp3_files)}
               if mp3_files else None,
        "pairs": [{k2: t[k2] for k2 in ("m", "f", "sim", "same")} for t in pairs],
        "foreign": False,
        "reorder": len({os.path.dirname(p) for p in flac_files}) == 1,
        "_status": "damaged",
        "_reasons": [fm.count(len(broken), "FLAC file is damaged", "FLAC files are damaged"),
                     "Held in FLAC-damaged; the MP3 is the copy in Roon"],
        "cover": main, "covers": sides,
        "_do": {"flac_dir": None, "dest": None, "mp3_dirs": h["mp3_dirs"],
                "mp3_id": h.get("mp3_id"), "mbid": h["mbid"], "hold": h["hold"], "foreign_ids": []},
        "_files": {"flac": flac_files, "mp3": mp3_files},
    })


LENGTH_SLACK = 5            # seconds two paired tracks may differ before they're called different edits


def diagnose(item):
    """Say in one sentence why an album didn't line up, and which decision fits. Also opens
    Keep FLAC for a shared MP3 folder whose every file matches this FLAC."""
    item["diagnosis"] = None
    if not item.get("mp3") or item["queue"] in ("arriving", "damaged", "look", "ready"):
        return item
    mp3, flac, pairs = item["mp3"]["tracks"], item["flac"]["tracks"], item["pairs"]
    name = lambda t: t.get("title") or t["name"]
    matched = [p for p in pairs if p["same"] and p["f"] is not None]
    unmatched = [mp3[p["m"]] for p in pairs if not p["same"] or p["f"] is None]
    used = {p["f"] for p in matched}
    spare = [t for k, t in enumerate(flac) if k not in used]
    do = item["_do"]
    if do.get("shared_ok"):
        if not unmatched and pairs and "keep_flac" not in item["allowed"]:
            item["allowed"].insert(0, "keep_flac")
        elif unmatched and "keep_flac" in item["allowed"]:
            item["allowed"].remove("keep_flac")
    d = None
    if not unmatched and pairs and do.get("shared_ok"):
        d = {"kind": "shared", "suggest": "keep_flac",
             "text": f"Every file in the MP3 folder matches this FLAC, so it is all this album. "
                     f"Keep FLAC puts the whole MP3 folder in the bin."}
    elif len(flac) < len(mp3) and unmatched:
        names = ", ".join(name(t) for t in unmatched[:3]) + ("…" if len(unmatched) > 3 else "")
        d = {"kind": "missing", "suggest": "refetch",
             "text": f"The FLAC is missing {len(unmatched)} track{'s' * (len(unmatched) != 1)} the MP3 has: {names}."}
    elif not unmatched and pairs:
        off = [(name(mp3[p["m"]]), flac[p["f"]]["secs"] - mp3[p["m"]]["secs"]) for p in matched
               if flac[p["f"]].get("secs") and mp3[p["m"]].get("secs")
               and abs(flac[p["f"]]["secs"] - mp3[p["m"]]["secs"]) > LENGTH_SLACK]
        if off:
            big = max(off, key=lambda o: abs(o[1]))
            d = {"kind": "edits", "suggest": None,
                 "text": f"Every track matches, but "
                         + (f"{big[0]} differs in length" if len(off) == 1 else f"{len(off)} tracks differ in length, most {big[0]}")
                         + f" ({'+' if big[1] > 0 else '−'}{abs(big[1]):.0f} s in the FLAC): probably different edits. Listen before deciding."}
        elif len(flac) > len(mp3):
            d = {"kind": "bonus", "suggest": "keep_flac" if "keep_flac" in item["allowed"] else None,
                 "text": f"Every MP3 track matches; the FLAC has {len(flac) - len(mp3)} more (bonus tracks)."}
    elif unmatched and len(unmatched) * 2 <= len(mp3):
        near = [(name(u), name(t)) for u in unmatched for t in spare
                if u.get("secs") and t.get("secs") and abs(u["secs"] - t["secs"]) <= 3]
        if near:
            d = {"kind": "pair", "suggest": "pair",
                 "text": f"{near[0][0]} has no fingerprint match, but the FLAC's {near[0][1]} is the same length. "
                         f"Listen, then pair them by hand if they're the same."}
        else:
            d = {"kind": "few", "suggest": None,
                 "text": f"{len(unmatched)} of {len(mp3)} MP3 tracks have no match in the FLAC. Listen to "
                         + ", ".join(name(t) for t in unmatched[:2]) + " in both."}
    elif unmatched:
        d = {"kind": "other", "suggest": "refetch",
             "text": f"{len(unmatched)} of {len(mp3)} MP3 tracks don't match: probably a different recording or release."}
    if d and d["suggest"] == "refetch" and item.get("dupe") and not item.get("lidarr_flac"):
        # a duplicate Lidarr-FLAC doesn't have can't be searched for: keeping the MP3 is all it can do
        d["suggest"] = "keep_mp3" if d["kind"] == "missing" else None
    if d and d["suggest"] and d["suggest"] != "pair" and d["suggest"] not in item["allowed"]:
        # a library duplicate can't be re-fetched: when its FLAC is the one missing tracks,
        # the MP3 is the fuller copy
        d["suggest"] = "keep_mp3" if d["kind"] == "missing" and "keep_mp3" in item["allowed"] else None
    item["diagnosis"] = d
    return item


def apply_overrides(item, ov):
    """Lay Simon's hand-made pairs over the automatic ones. The automatic pairs stay in
    _auto so this can be re-run without fingerprinting anything."""
    ov = ov or {}
    item["one_album"] = bool(ov.get("one_album"))
    if "_auto" not in item:
        item["_auto"] = item["pairs"]
    flac_names = [os.path.basename(p) for p in item["_files"]["flac"]]
    mp3_names = [os.path.basename(p) for p in item["_files"]["mp3"]]
    forced = {}
    for p in ov.get("pairs", []):
        if p["mp3"] in mp3_names and p["flac"] in flac_names:
            forced[mp3_names.index(p["mp3"])] = flac_names.index(p["flac"])
    taken = set(forced.values())
    pairs = []
    for a in item["_auto"]:
        if a["m"] in forced:
            pairs.append({"m": a["m"], "f": forced[a["m"]], "sim": None, "same": True, "manual": True})
        elif a["f"] in taken:
            pairs.append({"m": a["m"], "f": None, "sim": None, "same": False})
        else:
            pairs.append(dict(a))
            taken.add(a["f"])
    item["pairs"] = pairs
    item["reasons"] = list(item["_reasons"])
    if forced:
        item["reasons"].append(fm.count(len(forced), "track pair", "track pairs") + " set by hand")
    # hand pairing can confirm an album the fingerprints could not, or unconfirm one
    if item["_status"] in ("retire", "unconfirmed") and pairs:
        all_same = all(p["same"] for p in pairs)
        item["queue"] = "ready" if all_same else "different"
        if all_same and item["_status"] == "unconfirmed":
            item["reasons"][0:0] = ["Every track matches, counting the pairs set by hand"]
    diagnose(item)
    # a probable converted MP3 never waits in Ready, whatever else it passes
    if item.get("suspect") and item["queue"] in ("ready", "different", "lineup"):
        item["queue"] = "suspect"
    return item


# ---- where a FLAC came from ----------------------------------------------------
# slskd records every download with the Soulseek user it came from. Lidarr renames files on
# import, so an album is matched to the remote folder by artist and title instead.

def downloads():
    """Remote album folders downloaded in full or part: (squashed folder name, user, when)."""
    try:
        db = sqlite3.connect(CONF["transfers_db"], uri=True)
        rows = db.execute("""select Username, Filename, max(EndedAt) from Transfers
                             where Direction = 'Download' and State = 48
                             group by Username, rtrim(Filename, replace(Filename, '\\', ''))""").fetchall()
    except Exception:
        return []
    out = []
    for user, name, ended in rows:
        # the album folder and the one above it, which often holds the artist's name
        parts = name.replace("\\", "/").split("/")[:-1]
        out.append((fm.squash(" ".join(parts[-2:])), words(parts[-1] if parts else ""), user, ended or ""))
    return out


def ignored_users():
    try:
        for line in open(CONF["soularr_config"]):
            m = re.match(r"\s*ignored_users\s*=(.*)$", line)
            if m:
                return [u.strip() for u in m.group(1).split(",") if u.strip()]
    except OSError:
        pass
    return []


def words(name):
    """Lower-case words, space-separated and padded, for whole-word matching."""
    return " " + " ".join(re.findall(r"[a-z0-9]+", name.lower())) + " "


def source_match(artist, title, folder, album, title_words):
    """Does a downloaded folder (with the one above it) hold this album? `artist`, `title`
    and `folder` are squashed; `album` and `title_words` are words()."""
    if title not in folder or artist not in folder:
        return False
    if artist == title:
        # self-titled: the name once is any folder with the artist in it, a remix say
        return folder.count(artist) >= 2
    if len(title) <= 4:
        # a short title like "Fy" or "1991" turns up inside other words
        return title_words in album
    return True


def add_sources(items):
    """Name the user each album came from, and how their other albums in the queue fared."""
    dl = downloads()
    blocked = set(ignored_users())
    for i in items:
        i["source"] = None
        if i.get("dupe") or not i.get("flac"):
            continue
        artist, title = fm.squash(i["artist"]), fm.squash(i["title"])
        if not artist or not title:
            continue
        found = sorted((when, user) for folder, album, user, when in dl if source_match(artist, title, folder, album, words(i["title"])))
        if found:
            i["source"] = {"user": found[-1][1]}
    by_user = collections.defaultdict(list)
    for i in items:
        if i.get("source"):
            by_user[i["source"]["user"]].append(i)
    for user, albums in by_user.items():
        bad = sum(1 for i in albums if i["queue"] in ("suspect", "damaged"))
        for i in albums:
            i["source"].update(albums=len(albums), bad=bad, blocked=user in blocked)
    return items


def block_user(item):
    """Add the album's source user to Soularr's ignored_users, recorded for Undo."""
    user = (item.get("source") or {}).get("user")
    if not user or not re.fullmatch(r"[^,\r\n=]{1,60}", user):
        raise RuntimeError("no Soulseek user to block for this album")
    en = Entry("block_user", item)
    en.d["label"] = f"Blocked {user} (from {item['artist']} — {item['title']})"
    en.ignore_user(user)
    save_entry(en.d)
    log(f"blocked Soulseek user {user}")


def set_ignored(change):
    path = CONF["soularr_config"]
    lines = open(path).read().split("\n")
    for n, line in enumerate(lines):
        m = re.match(r"(\s*ignored_users\s*=)(.*)$", line)
        if m:
            users = [u.strip() for u in m.group(2).split(",") if u.strip()]
            lines[n] = m.group(1) + " " + ",".join(change(users))
            break
    else:
        raise RuntimeError("Soularr's config has no ignored_users line")
    tmp = path + ".sift-tmp"
    with open(tmp, "w") as f:
        f.write("\n".join(lines))
        f.flush()
        os.fsync(f.fileno())                      # a power cut must not leave Soularr an empty config
    shutil.copymode(path, tmp)
    os.replace(tmp, path)
    d = os.open(os.path.dirname(path), os.O_RDONLY)
    try:
        os.fsync(d)
    finally:
        os.close(d)


# ---- library duplicates --------------------------------------------------------
# /mnt/roon-music/FLAC predates Lidarr-FLAC and holds some albums the MP3 library also has.
# Neither folder came through Soularr, so they're found by folder name alone.

DUPE_BASE = 900_000_000     # ids above every Lidarr album id, stable for a given FLAC folder


def dupe_id(flac_dir):
    return DUPE_BASE + zlib.crc32(flac_dir.encode()) % 100_000_000


def album_folders(root):
    out = []
    try:
        artists = sorted(os.listdir(root))
    except OSError:
        return out
    for a in artists:
        ad = os.path.join(root, a)
        if not os.path.isdir(ad) or a == "Sift-bin":
            continue
        for d in sorted(os.listdir(ad)):
            if os.path.isdir(os.path.join(ad, d)):
                out.append((a, d, os.path.join(ad, d)))
    return out


def mp3_owners():
    """MP3 file path -> the MP3 Lidarr album that holds it, if the database can be read."""
    try:
        return fm.mp3_albums()[2]
    except Exception:
        return {}


def find_dupes(taken):
    """FLAC library folders whose artist and album names match an MP3 folder: same title,
    and one artist name inside the other, as mp3_folder_named() matches. `taken` holds
    folders the review queue already covers."""
    index = collections.defaultdict(list)
    for a, d, path in album_folders(CONF["mp3_root"]):
        if path not in taken:
            index[fm.squash(d)].append((fm.squash(a), path))
    found = []
    for a, d, path in album_folders(CONF["flac_dest"]):
        want = fm.squash(a)
        mp3 = [p for have, p in index.get(fm.squash(d), [])
               if want and have and (want in have or have in want)]
        if mp3 and path not in taken:
            found.append({"artist": a, "title": d, "flac_dir": path, "mp3_dirs": mp3})
    return found


_mp3_titles = None


def same_album(mp3_id, title):
    """Whether the MP3 Lidarr's album `mp3_id` has this title. Unknown counts as yes, as before."""
    global _mp3_titles
    if _mp3_titles is None:
        try:
            db = sqlite3.connect(CONF["mp3_db"], uri=True)
            _mp3_titles = {aid: fm.squash(t) for aid, t in db.execute("select Id, Title from Albums")}
        except Exception as e:
            log(f"WARNING: MP3 Lidarr albums not read ({e})")
            _mp3_titles = {}
    have = _mp3_titles.get(mp3_id)
    return have is None or have == fm.squash(title)


_flac_titles = None


def lidarr_flac_album(artist, title):
    """The Lidarr-FLAC album a library duplicate is, found by name as find_dupes() matches
    folders: same title, one artist name inside the other. Only a single match counts.
    None when Lidarr-FLAC doesn't have it (often because MusicBrainz doesn't)."""
    global _flac_titles
    if _flac_titles is None:
        _flac_titles = collections.defaultdict(list)
        try:
            db = sqlite3.connect(CONF["flac_db"], uri=True)
            for aid, t, name, mon in db.execute("""select a.Id, a.Title, am.Name, a.Monitored from Albums a
                                                   join ArtistMetadata am on am.Id = a.ArtistMetadataId"""):
                _flac_titles[fm.squash(t)].append((fm.squash(name), aid, bool(mon)))
        except Exception as e:
            log(f"WARNING: Lidarr-FLAC albums not read ({e})")
    want = fm.squash(artist)
    hits = [(aid, mon) for name, aid, mon in _flac_titles.get(fm.squash(title), [])
            if want and name and (want in name or name in want)]
    return {"id": hits[0][0], "monitored": hits[0][1]} if len(hits) == 1 else None


def item_from_dupe(d, owners):
    flac_files = fm.folder_audio([d["flac_dir"]])
    mp3_files = fm.folder_audio(d["mp3_dirs"])
    if not flac_files or not mp3_files:
        return None
    iid = dupe_id(d["flac_dir"])
    broken = fm.flac_damaged(flac_files)
    pairs = fm.match_tracks(mp3_files, flac_files)
    odd = [t for t in pairs if not t["same"]]
    flac_s = round(sum(fm.duration(p) or 0 for p in flac_files), 1)
    mp3_s = round(sum(fm.duration(p) or 0 for p in mp3_files), 1)
    reasons = []
    if broken:
        reasons.append(fm.count(len(broken), "FLAC file is damaged", "FLAC files are damaged"))
    if len(d["mp3_dirs"]) > 1:
        reasons.append(f"{len(d['mp3_dirs'])} MP3 folders have this name")
    if len(flac_files) < len(mp3_files):
        reasons.append("The FLAC has fewer tracks")
    if odd:
        reasons.append(fm.count(len(odd), "MP3 track doesn't", "MP3 tracks don't") + " match by fingerprint")
    if not reasons:
        reasons.append("Every track matches, and every FLAC file decodes cleanly")
    reasons.append("Both copies are in the Roon library already")
    ids = {owners.get(p) for p in mp3_files} - {None}
    mp3_id = next(iter(ids)) if len(ids) == 1 else None
    if mp3_id and not same_album(mp3_id, d["title"]):
        # the MP3 Lidarr files these tracks under an album of another name: unmonitoring that
        # album on Keep FLAC would change the wrong one
        mp3_id = None
    in_flac = lidarr_flac_album(d["artist"], d["title"])
    main, sides = covers(iid, [d["flac_dir"]], flac_files, d["mp3_dirs"], mp3_files)
    item = {
        "id": iid, "artist": d["artist"], "title": d["title"], "queue": "dupes",
        "status": "dupe", "reasons": reasons, "watch": False, "dupe": True,
        "allowed": (["keep_flac"] if not broken and len(d["mp3_dirs"]) == 1 else []) + ["keep_mp3", "refetch"],
        "lidarr_flac": {"monitored": in_flac["monitored"]} if in_flac else None,
        "flac": {"tracks": tracks(flac_files, flac=True), "seconds": flac_s,
                 "details": details(None, None, flac_files)},
        "mp3": {"tracks": tracks(mp3_files), "seconds": mp3_s,
                "details": details("mp3", mp3_id, mp3_files)},
        "pairs": [{k: t[k] for k in ("m", "f", "sim", "same")} for t in pairs],
        "foreign": False, "reorder": False,
        "_status": "dupe", "_reasons": list(reasons),
        "cover": main, "covers": sides,
        "_do": {"kind": "dupe", "flac_dir": d["flac_dir"], "mp3_dirs": d["mp3_dirs"],
                "mp3_id": mp3_id, "flac_album": in_flac and in_flac["id"], "hold": None, "foreign_ids": []},
        "_files": {"flac": flac_files, "mp3": mp3_files},
    }
    return suspect(item)


# ---- health of the FLAC library ---------------------------------------------------
# /mnt/roon-music/FLAC was never checked. A nightly job at low priority runs flac -t and the
# spectrum measurement over it a slice at a time; albums with damaged or suspect files come
# up in Library health. It is ext4, so reading while Roon plays is harmless.

HEALTH_BASE = 800_000_000


def folder_sig(files):
    st = [os.stat(p) for p in files]
    return [len(files), sum(x.st_size for x in st), max((x.st_mtime_ns for x in st), default=0)]


def health(minutes):
    # unmounted, the library is an empty folder, and every album would drop out of health.json
    require_mounted(mount_of(CONF["flac_dest"]))
    guard = open(os.path.join(STATE, "health.lock"), "w")
    try:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("a health check is already running", flush=True)
        return
    try:                                          # arrivals Sift didn't see: bin/added.py catch_up
        with Lock():
            b = load_record(BIN, {"entries": []})
            new = added.catch_up(album_folders(CONF["flac_dest"]), load_record(CONF["migrated"], {}),
                                 b["entries"], path=ADDED)
            if added.link_undo(b["entries"], path=ADDED):     # older Keep as is: Undo takes it off the list too
                save_record(BIN, b)
            gone = added.drop_flacless(path=ADDED)
        if new:
            ARRIVED.append(new)
            log(f"health: {new} albums that came in outside Sift put on Recently added")
        if gone:
            log(f"health: {gone} hand-copied folders with no FLAC taken off Recently added")
    except Exception as e:                        # the health check still runs
        log(f"WARNING: arrivals outside Sift not caught up ({e})")
    stop = time.time() + minutes * 60
    albums = fm.load_json(HEALTH, {}).get("albums", {})
    folders = [path for _, _, path in album_folders(CONF["flac_dest"])]
    if albums and not folders:
        raise RuntimeError(f"refusing: {CONF['flac_dest']} has no albums in it")
    updates = {path: None for path in albums if path not in folders}
    # never-checked folders first, then the longest ago
    current = lambda p: p in albums and albums[p].get("rule") == HEALTH_RULE
    folders.sort(key=lambda p: (current(p), albums.get(p, {}).get("checked", "")))
    done = 0
    for path in folders:
        if time.time() > stop:
            break
        # one album at a time under the shared lock, so a decision never moves files
        # health has open; it waits for this one album at most
        with Lock():
            try:
                if not os.path.isdir(path):
                    continue
                # a folder with no audio (a stray ._.DS_Store) is recorded too, as zero
                # tracks, or it would come first every night as never checked
                files = fm.folder_audio([path])
                sig = folder_sig(files)
                if albums.get(path, {}).get("sig") == sig and current(path):
                    continue
                broken = fm.flac_damaged(files)
                with ThreadPoolExecutor(3) as ex:
                    measured = list(ex.map(measure, [p for p in files if p.lower().endswith(".flac")]))
            except OSError as e:                  # moved or binned while we looked
                log(f"health: skipped {path}: {e}")
                continue
        cuts = [e["cutoff"] for e in measured if e.get("cutoff")]
        low = sorted(e["cutoff"] for e in measured if stops_short(e))
        updates[path] = albums[path] = {"checked": now(), "sig": sig, "tracks": len(files), "damaged": len(broken),
                                        "low": len(low), "of": len(cuts), "hz": low[len(low) // 2] if low else None,
                                        "rule": HEALTH_RULE}
        done += 1
        if done % 10 == 0:
            save_health(updates)
    save_health(updates)
    left = sum(1 for p in folders if not current(p))
    log(f"health: checked {done} album folders, {left} not yet checked under the current rule")


def save_health(updates):
    """Merge this run's results into health.json as it is on disk now, so a "looks fine"
    made while health runs is kept."""
    with Lock():
        h = load_record(HEALTH, {})               # one that won't parse stops here, not wiped
        albums = h.setdefault("albums", {})
        for path, rec in updates.items():
            if rec is None:
                albums.pop(path, None)
            else:
                albums[path] = rec
        save_record(HEALTH, h)
    fm.save_cache()                           # slow, and needs no Lock: it merges by file
    updates.clear()


def health_items(taken):
    h = fm.load_json(HEALTH, {})
    # albums Sift or the migration moved here keep their Lidarr-FLAC id as the ledger key
    moved = {v.get("dest"): k for k, v in fm.load_json(CONF["migrated"], {}).items() if v.get("dest")}
    items = []
    for path, rec in h.get("albums", {}).items():
        bad = rec["damaged"] or (rec["of"] and rec["low"] * 2 > rec["of"])
        if not bad or path in taken or h.get("dismissed", {}).get(path) == rec["sig"] or not os.path.isdir(path):
            continue
        files = fm.folder_audio([path])
        if not files or folder_sig(files) != rec["sig"]:
            continue                          # changed since: the next night looks again
        iid = HEALTH_BASE + zlib.crc32(path.encode()) % 100_000_000
        artist, title = os.path.relpath(path, CONF["flac_dest"]).split(os.sep)
        reasons = ([fm.count(rec["damaged"], "FLAC file is damaged", "FLAC files are damaged")] if rec["damaged"] else []) \
            + ["Already in the Roon FLAC library; no MP3 is involved"]
        main, sides = covers(iid, [path], files, [], [])
        key = moved.get(path)
        if key:
            in_flac = {"id": int(key), "monitored": False}
        else:                                 # "Album (2023)" is filed in Lidarr as "Album"
            in_flac = lidarr_flac_album(artist, re.sub(r"\s*\(\d{4}\)$", "", title))
        item = {"id": iid, "artist": artist, "title": title, "queue": "health", "status": "health",
                "reasons": reasons, "_reasons": list(reasons), "allowed": ["bin_album", "refetch", "dismiss"], "watch": False,
                "lidarr_flac": {"monitored": in_flac["monitored"]} if in_flac else None,
                "flac": {"tracks": tracks(files, flac=True), "seconds": round(sum(fm.duration(p) or 0 for p in files), 1),
                         "details": details(None, None, files)},
                "mp3": None, "pairs": [], "foreign": False, "reorder": False, "health": True,
                "cover": main, "covers": sides, "_status": "health",
                "_do": {"kind": "health", "flac_dir": path, "mp3_dirs": [], "mp3_id": None, "hold": None,
                        "foreign_ids": [], "sig": rec["sig"], "flac_album": in_flac and in_flac["id"],
                        "migrated_key": key},
                "_files": {"flac": files, "mp3": []}}
        if suspect(item)["suspect"] or rec["damaged"]:    # judged afresh, not by the stored count
            items.append(item)
    return items


def dismiss(item):
    """Library health only: this album is fine as it is, until its files change."""
    h = load_record(HEALTH, {})
    h.setdefault("dismissed", {})[item["_do"]["flac_dir"]] = item["_do"]["sig"]
    save_record(HEALTH, h)
    q = fm.load_json(QUEUE, {})
    q["items"] = [i for i in q.get("items", []) if i["id"] != item["id"]]
    fm.save_json(QUEUE, q)
    log(f"looks fine: {item['artist']} — {item['title']}")


def health_bin(item, en):
    en.to_bin(item["_do"]["flac_dir"])


def health_refetch(item, en):
    """Bin a damaged or suspect library album and have Soularr look for a better one: its
    migration record goes, so a new copy comes through the queue again, and it is monitored
    in Lidarr-FLAC. Without a Lidarr-FLAC album this is Put in the bin."""
    do = item["_do"]
    key = do.get("migrated_key")
    rec = fm.load_json(CONF["migrated"], {}).get(key) if key else None
    en.to_bin(do["flac_dir"])
    if key:
        # the new copy arrives with no MP3 behind it: this is what it gets checked against
        en.ledger("refetched", key, {"at": now(), "mp3_dirs": (rec or {}).get("mp3_dirs", []),
                                     "old_flac": en.d["ops"][-1]["to"]})
        en.ledger("migrated", key, None)
    if do.get("flac_album"):
        en.monitor("flac", do["flac_album"], True)


def build_queue():
    ov = load_record(OVERRIDES, {})
    one = {int(k) for k, v in ov.items() if v.get("one_album")}
    plan = fm.build_plan(one_album=one)
    hold = fm.load_json(CONF["damaged"], {})
    seen_ids = {e["flac_id"] for e in plan}
    items = [item_from_plan(e, hold.get(str(e["flac_id"]))) for e in plan]
    items += [item_from_hold(k, h) for k, h in hold.items()
              if int(k) not in seen_ids and os.path.isdir(h["hold"])]
    taken = {d for i in items for d in [i["_do"].get("dest"), *i["_do"].get("mp3_dirs", [])] if d}
    owners = mp3_owners()
    for i in items:
        if i["_do"].get("shared_ok"):
            i["_do"]["mp3_foreign_ids"] = sorted({owners[p] for p in i["_files"]["mp3"] if owners.get(p)}
                                                 - {i["_do"]["mp3_id"], None})
    dupes = [i for i in (item_from_dupe(d, owners) for d in find_dupes(taken)) if i]
    items += dupes
    items += health_items(taken | {i["_do"]["flac_dir"] for i in dupes})
    for i in items:
        apply_overrides(i, ov.get(str(i["id"])))
        i["_do"]["files_sig"] = files_sig(i["_do"])
    add_sources(items)
    fm.save_cache()
    return items


def files_sig(do):
    """What the album's audio files were when checked: which ones, their sizes and times.
    decide() compares it, so nothing acts on files that changed since."""
    dirs = [d for d in (do.get("flac_dir"), do.get("hold"), *do.get("mp3_dirs", [])) if d]
    try:
        facts = [(p, st.st_size, st.st_mtime_ns) for p in fm.folder_audio(dirs) for st in [os.stat(p)]]
    except OSError:
        return None                               # moving under us: the next check sees it settled
    return hashlib.sha1(json.dumps(facts).encode()).hexdigest()


def write_queue(items, checked=False):
    old = fm.load_json(QUEUE, {})
    first = {str(i["id"]): i.get("first_seen") for i in old.get("items", [])}
    for i in items:
        i["first_seen"] = first.get(str(i["id"])) or now()
    items.sort(key=lambda i: (i["artist"].casefold(), i["title"].casefold()))
    meta = {"built": now(),
            "checked": now() if checked else old.get("checked"),
            "previous_check": old.get("checked") if checked else old.get("previous_check"),
            "suspect_hz": SUSPECT_HZ}       # the page draws the line it judges by
    fm.save_json(QUEUE, {**meta, "items": items})


def check():
    t = time.time()
    # one check at a time: a first run can outlast the 2-hour schedule
    guard = open(os.path.join(STATE, "check.lock"), "w")
    try:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("a check is already running", flush=True)
        return
    build_queue()                        # the slow part - fingerprints land in the cache
    with Lock():
        write_queue(build_queue(), checked=True)   # all cached now, so quick
    q = fm.load_json(QUEUE, {})
    counts = {}
    for i in q["items"]:
        counts[i["queue"]] = counts.get(i["queue"], 0) + 1
    log(f"check: {counts} in {time.time() - t:.0f}s")
    try:
        scan_downloads()
    except Exception as e:
        log(f"WARNING: downloads not listed ({e})")
    try:
        with Lock():                     # or a Remove made while Lidarr is read is written over
            scan_wanted()
    except Exception as e:
        log(f"WARNING: Soularr's wanted list not read ({e})")
    try:
        with Lock():
            scan_artwork()
    except Exception as e:
        log(f"WARNING: albums missing artwork not listed ({e})")
    try:
        notify(q["items"])
    except Exception as e:
        log(f"WARNING: jot not sent ({e})")


# ---- telling Simon -------------------------------------------------------------

def jot_cookie():
    """A short JotScribe session, signed the way its server signs one (see its makeSession)."""
    secret = json.load(open(CONF["jot_auth"]))["secret"]
    payload = base64.urlsafe_b64encode(json.dumps(
        {"exp": int((time.time() + 300) * 1000)}).encode()).rstrip(b"=").decode()
    mac = base64.urlsafe_b64encode(hmac.new(secret.encode(), payload.encode(), hashlib.sha256)
                                   .digest()).rstrip(b"=").decode()
    return f"mdedit_sid={payload}.{mac}"


QUEUE_WORDS = {"ready": "ready", "suspect": "suspect", "different": "different", "lineup": "don't line up",
               "damaged": "damaged", "look": "need a look", "dupes": "duplicates", "health": "library health"}
QUEUE_ONE = {"lineup": "doesn't line up", "look": "needs a look", "dupes": "duplicate"}


def refetch_outcomes(items, told):
    """Albums sent back to Soularr that have come back since: better, the same, or worse."""
    h = fm.load_json(HISTORY, {})
    decided = [e for e in fm.load_json(BIN, {"entries": []})["entries"]
               + [x for em in h.get("emptied", []) for x in em["entries"]] if e["decision"] == "refetch"]
    by_id = {i["id"]: i for i in items if i["queue"] != "arriving"}
    out = []
    for e in decided:
        i = by_id.get(e.get("album_id"))
        if not i or e["id"] in told or (i.get("first_seen") or "") <= e["at"]:
            continue
        verdict = {"ready": "better: now Ready", "suspect": "worse: suspect again",
                   "damaged": "worse: damaged again"}.get(i["queue"], f"no better yet ({QUEUE_ONE.get(i['queue']) or QUEUE_WORDS.get(i['queue'], i['queue'])})")
        out.append((e["id"], f"{i['artist']} — {i['title']} came back {verdict}"))
    return out


def notify(items):
    """Jot when albums have arrived that need a decision: counts by queue, how re-fetched
    albums came back, and how much of the bin is past the retention setting. At most once a
    day; albums already told about are remembered, so nothing is announced twice. The first
    run only records what is already waiting."""
    state = fm.load_json(NOTIFY, None)
    waiting = {i["id"]: i for i in items if i["queue"] != "arriving"}
    if state is None:
        fm.save_json(NOTIFY, {"told": sorted(waiting), "sent": None, "refetches": []})
        return
    told = set(state.get("told", []))
    new = [i for k, i in waiting.items() if k not in told]
    last = state.get("sent")
    if not new or (last and datetime.fromisoformat(last) > datetime.now() - timedelta(days=1)):
        return
    counts = collections.Counter(i["queue"] for i in new)
    parts = [f"{n} {n == 1 and QUEUE_ONE.get(q) or QUEUE_WORDS.get(q, q)}" for q, n in sorted(counts.items(), key=lambda x: list(QUEUE_WORDS).index(x[0])
                                                                 if x[0] in QUEUE_WORDS else 99)]
    outcomes = refetch_outcomes(items, set(state.get("refetches", [])))
    lines = [f"{i['artist']} — {i['title']}" + ("" if i["queue"] == "ready" else f" ({QUEUE_ONE.get(i['queue']) or QUEUE_WORDS.get(i['queue'], i['queue'])})")
             for i in sorted(new, key=lambda i: (i["queue"] != "ready", i["artist"].casefold()))]
    body = lines[:40] + ([f"…and {len(lines) - 40} more"] if len(lines) > 40 else [])
    if outcomes:
        body += ["", "Refetched:"] + [t for _, t in outcomes]
    days = fm.load_json(SETTINGS, {}).get("retention_days")
    if days:
        old = older_than(fm.load_json(BIN, {"entries": []})["entries"], days)
        if old:
            body += ["", f"Bin: {sum(e.get('bytes', 0) for e in old) / 1e9:.1f} GB is over {days} days old."]
    body += ["", "http://100.70.110.7:8305"]
    req = urllib.request.Request(
        CONF["jot_url"], method="POST",
        data=json.dumps({"subject": "Sift: " + ", ".join(parts), "body": "\n".join(body)}).encode(),
        headers={"Content-Type": "application/json", "Cookie": jot_cookie()})
    urllib.request.urlopen(req, timeout=30).read()
    # albums decided since drop out, so one that comes back (a re-fetch) is announced again
    fm.save_json(NOTIFY, {"told": sorted(waiting), "sent": now(),
                          "refetches": sorted(set(state.get("refetches", [])) | {k for k, _ in outcomes})})
    log(f"jot sent: {', '.join(parts)}")


# ---- the bin and moves ---------------------------------------------------------

def mount_of(path):
    for m in CONF["bins"]:
        if path == m or path.startswith(m + "/"):
            return m
    raise RuntimeError(f"refusing: {path} is not on a drive with a bin")   # caught by rollback, unlike SystemExit


def require_mounted(m):
    """An unmounted drive leaves its mount point as a plain folder on the root disk:
    moving into it fills root, and the files hide once the drive comes back."""
    if CONF.get("check_mounts", True) and m not in CONF.get("plain_bins", []) and not os.path.ismount(m):
        raise RuntimeError(f"refusing: the {os.path.basename(m)} drive is not mounted")


def bin_dir(entry_id, path):
    m = mount_of(path)
    return os.path.join(CONF["bins"][m], entry_id, os.path.relpath(path, m))


def prune(path, stop):
    """Remove folders a move left empty - never a library root or a bin itself."""
    keep = {CONF["flac_src"], CONF["mp3_root"], CONF["flac_dest"], *CONF["bins"].values()}
    d = os.path.dirname(path)
    while d.startswith(stop + "/") and d not in keep and os.path.isdir(d) and not os.listdir(d):
        os.rmdir(d)
        d = os.path.dirname(d)


class Stranded(RuntimeError):
    """A cross-drive move failed and couldn't be put back whole: files are on both sides."""


def move(src, dst):
    """A rename on the same drive; across drives a checksummed rsync that removes each
    source file only once it has landed."""
    if not os.path.exists(src):
        raise RuntimeError(f"'{os.path.basename(src)}' is missing")
    if os.path.exists(dst):
        raise RuntimeError(f"'{os.path.basename(dst)}' is already there")
    require_mounted(mount_of(src))
    require_mounted(mount_of(dst))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.isfile(src) and mount_of(src) != mount_of(dst):
        raise RuntimeError(f"single files only move within a drive: {src}")
    if mount_of(src) == mount_of(dst):
        os.rename(src, dst)
    else:
        r = subprocess.run(["rsync", "-rt", "--checksum", "--remove-source-files",
                            *fuse_skip(src), src + "/", dst + "/"],
                           capture_output=True, text=True)
        left = leftovers(src)
        if r.returncode or left:
            # put back whatever landed, so the caller's rollback starts from where it began
            back = subprocess.run(["rsync", "-rt", "--checksum", "--remove-source-files",
                                   *fuse_skip(dst), dst + "/", src + "/"], capture_output=True)
            stuck = leftovers(dst)
            if not stuck:
                subprocess.run(["find", dst, "-depth", "-type", "d", "-empty", "-delete"])
                prune(dst, mount_of(dst))
            why = f"rsync {src}: {r.stderr.strip()[:200]} ({len(left)} left: " + ", ".join(left[:3]) + ")"
            if back.returncode or stuck:
                raise Stranded(f"{why}; putting it back failed too, {len(stuck)} files still in {dst}")
            raise RuntimeError(why)
        clear_fuse_hidden(src)
        subprocess.run(["find", src, "-depth", "-type", "d", "-empty", "-delete"])
    prune(src, mount_of(src))


def merge_back(src, dst):
    """Undo a cross-drive move that was cut off: some files landed in `src`, the rest are
    still in `dst`. rsync only removes a source file once it has landed whole."""
    require_mounted(mount_of(src))
    require_mounted(mount_of(dst))
    r = subprocess.run(["rsync", "-rt", "--checksum", "--remove-source-files",
                        *fuse_skip(src), src + "/", dst + "/"], capture_output=True, text=True)
    left = leftovers(src)
    if r.returncode or left:
        raise RuntimeError(f"rsync {src}: {r.stderr.strip()[:200]} ({len(left)} left)")
    clear_fuse_hidden(src)
    subprocess.run(["find", src, "-depth", "-type", "d", "-empty", "-delete"])
    prune(src, mount_of(src))


def on_ntfs(path):
    try:
        return mount_of(path) in CONF.get("ntfs_bins", [])
    except RuntimeError:
        return False


def fuse_skip(src):
    """`.fuse_hidden*` is ntfs-3g's name for a file already deleted while something still
    had it open - gone, just not yet released. Anywhere else it is an ordinary file (a
    Soulseek folder can hold one), and is moved like any other."""
    return ["--exclude", ".fuse_hidden*"] if on_ntfs(src) else []


def leftovers(folder):
    """Files still in a folder after a move, not counting ntfs-3g's lingering ones."""
    ntfs = on_ntfs(folder)
    return [f for _, _, fs in os.walk(folder) for f in fs if not (ntfs and f.startswith(".fuse_hidden"))]


def clear_fuse_hidden(folder, wait=10):
    """Give open handles a moment to close so the emptied folder can be removed."""
    for _ in range(wait):
        if not any(f.startswith(".fuse_hidden") for _, _, fs in os.walk(folder) for f in fs):
            return
        time.sleep(1)


class Entry:
    """Everything one decision did, in order, so undo can walk it backwards."""
    def __init__(self, decision, item):
        self.d = {"id": datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6],
                  "at": now(), "decision": decision, "album_id": item["id"],
                  "label": f"{item['artist']} — {item['title']}", "ops": []}

    def journal(self):
        """Written as each step starts, so a decision killed partway (a service restart,
        a crash) still reaches the bin and can be undone. See recover()."""
        os.makedirs(PENDING, exist_ok=True)
        save_record(os.path.join(PENDING, self.d["id"] + ".json"), self.d)

    def move(self, src, dst):
        op = {"op": "move", "from": src, "to": dst, "pending": True}
        self.d["ops"].append(op)
        self.journal()
        try:
            move(src, dst)
        except Stranded:
            self.journal()                        # still pending: undo_ops merges it back
            raise
        except Exception:
            self.d["ops"].remove(op)              # move() has put everything back itself
            self.journal()
            raise
        del op["pending"]
        self.journal()

    def to_bin(self, src):
        self.move(src, bin_dir(self.d["id"], src))

    def monitor(self, inst, album_id, value):
        # recorded before the change is made, as moves are: a PUT that times out may still
        # have landed, and putting back a value that never changed is harmless
        before = lidarr(inst, f"/album/{album_id}").get("monitored")
        op = {"op": "monitor", "inst": inst, "album": album_id, "before": before}
        if inst == "flac":                    # wanted.json as it was, put back exactly on Undo
            op["wanted_before"] = load_record(CONF["wanted"], {}).get(str(album_id))
        self.d["ops"].append(op)
        self.journal()
        lidarr(inst, "/album/monitor", "PUT", {"albumIds": [album_id], "monitored": value})
        if inst == "flac":
            mark_wanted(album_id, value)

    def release(self, album_id, mbid):
        """Make `mbid` the album's selected release in Lidarr-FLAC, which Soularr searches for."""
        album = lidarr("flac", f"/album/{album_id}")
        rels = album.get("releases", [])
        if not any(r["foreignReleaseId"] == mbid for r in rels):
            raise RuntimeError("Lidarr-FLAC doesn't list that release for this album")
        before = next((r["foreignReleaseId"] for r in rels if r.get("monitored")), None)
        any_ok = album.get("anyReleaseOk", False)
        self.d["ops"].append({"op": "release", "album": album_id, "before": before, "any_ok": any_ok})
        self.journal()
        set_release(album_id, mbid, album)

    def ignore_user(self, user):
        already = user in ignored_users()
        self.d["ops"].append({"op": "ignore_user", "user": user, "added": not already})
        self.journal()
        if not already:
            set_ignored(lambda users: users + [user])

    def arrived(self, artist, title, how, dest, mbid=None):
        """Put an album on the Recently added list (added.json); Undo takes it off. A list
        that won't parse is left alone and logged: the album has already moved."""
        op = {"op": "added", "dest": dest}
        self.d["ops"].append(op)
        self.journal()
        try:
            new = op["id"] = added.add(artist, title, how, dest, mbid=mbid, path=ADDED)
        except Exception as e:
            new = None
            log(f"WARNING: {artist} — {title} not put on the Recently added list ({e})")
        if not new:                               # already listed: Undo must leave it there
            self.d["ops"].remove(op)
        else:
            ARRIVED.append(dest)
        self.journal()                            # with its id, so Undo takes off this arrival only

    def ledger(self, which, key, value):
        """Set (or with value None, delete) one ledger entry, remembering the first
        value it had in this decision."""
        path = CONF[which]
        data = load_record(path, {})
        if not any(o["op"] == "ledger" and o["file"] == which and o["key"] == key
                   for o in self.d["ops"]):
            self.d["ops"].append({"op": "ledger", "file": which, "key": key,
                                  "before": data.get(key)})
            self.journal()
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
        save_record(path, data)


def set_release(album_id, mbid, album=None, any_ok=False, inst="flac"):
    """Select `mbid` (None leaves the releases as they are) and set anyReleaseOk."""
    album = album or lidarr(inst, f"/album/{album_id}")
    if mbid:
        for r in album.get("releases", []):
            r["monitored"] = r["foreignReleaseId"] == mbid
    album["anyReleaseOk"] = any_ok
    lidarr(inst, f"/album/{album_id}", "PUT", album)


def undo_ops(ops, failed=None, progress=None):
    """Reverse `ops`, last first, carrying on past errors. The ops that couldn't be
    reversed are added to `failed` if given. With `progress` (which saves the ops), each op
    is marked `reversed` as it finishes, and a move is marked pending before it starts, so
    an undo that stops partway resumes from where it was: see undo_problems()."""
    errors = []
    for o in reversed(ops):
        if o.get("reversed"):
            continue
        try:
            if o["op"] == "move":
                if not o.get("pending") or not os.path.exists(o["from"]):
                    if not o.get("pending"):
                        # cut off from here, merge_back finishes it. A rollback passes no
                        # progress but saves what fails, so the flag must be set either way
                        o["pending"] = True
                        if progress:
                            progress()
                    move(o["to"], o["from"])
                elif os.path.exists(o["to"]):
                    merge_back(o["to"], o["from"])
                # pending with nothing at "to": the move never started
            elif o["op"] == "monitor":
                if o["before"] is not None:
                    lidarr(o["inst"], "/album/monitor", "PUT",
                           {"albumIds": [o["album"]], "monitored": o["before"]})
                    if o["inst"] == "flac":
                        # entries from before wanted_before was recorded: as monitoring
                        mark_wanted(o["album"], o["wanted_before"] if "wanted_before" in o else o["before"])
            elif o["op"] == "ignore_user":
                if o["added"]:
                    set_ignored(lambda users: [u for u in users if u != o["user"]])
            elif o["op"] == "release":
                set_release(o["album"], o["before"], any_ok=o.get("any_ok", False))
            elif o["op"] == "retag":
                retag(o["dir"], [{"from": c["to"], "to": c["from"], "tag": c["tag_before"]}
                                 for c in o["changes"]])
                rename_in_overrides(o["album"], {c["to"]: c["from"] for c in o["changes"]})
            elif o["op"] == "id3v1":
                if not tag_is_back(o):                # cut off after the append last time
                    with open(o["file"], "ab") as f:
                        f.write(base64.b64decode(o["tag"]))
            elif o["op"] == "embed":
                for f in o["files"]:
                    restore_art(f)
            elif o["op"] == "wrote":
                # a file Sift itself wrote, so removing it is the undo - unless it has been
                # replaced since, by hand: then it is someone's own file, and stays
                if os.path.isfile(o["file"]) and o.get("sha") in (None, file_sha(o["file"])):
                    os.remove(o["file"])
                elif os.path.isfile(o["file"]):
                    log(f"left in place, changed since Sift wrote it: {o['file']}")
            elif o["op"] == "added":
                added.remove(o["dest"], path=ADDED, id=o.get("id"))
            elif o["op"] == "ledger":
                data = load_record(CONF[o["file"]], {})
                if o["before"] is None:
                    data.pop(o["key"], None)
                else:
                    data[o["key"]] = o["before"]
                save_record(CONF[o["file"]], data)
        except Exception as e:
            errors.append(f"{o['op']}: {e}")
            if failed is not None:
                failed.insert(0, o)
            continue
        if progress:
            o["reversed"] = True
            progress()
    return errors


def entry_bytes(entry):
    total = 0
    for o in entry["ops"]:
        if o["op"] == "move" and "/Sift-bin/" in o["to"] and os.path.isdir(o["to"]):
            total += sum(os.path.getsize(os.path.join(dp, f))
                         for dp, _, fs in os.walk(o["to"]) for f in fs)
    return total


def load_record(path, default):
    """bin.json and the ledgers. Only a missing file is empty: one that won't parse stops the
    job, where treating it as empty would overwrite every record with just the next one."""
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except ValueError as e:
        raise RuntimeError(f"refusing: {path} won't parse ({e}); restore it from a backup first")


def save_record(path, data):
    """Written whole and flushed to disk before it replaces the old one."""
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def save_entry(entry):
    b = load_record(BIN, {"entries": []})
    entry["bytes"] = entry_bytes(entry)
    b["entries"].append(entry)
    save_record(BIN, b)
    drop_journal(entry)


def file_sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def drop_journal(entry):
    try:
        os.remove(os.path.join(PENDING, entry["id"] + ".json"))
    except FileNotFoundError:
        pass


def recover():
    """Decisions that were cut off go in the bin as they stand, marked interrupted, so
    Undo can put their files and ledgers back. Runs whenever the lock is taken."""
    try:
        names = [n for n in os.listdir(PENDING) if n.endswith(".json")]
    except FileNotFoundError:
        return
    for name in names:
        # one that won't parse stops the job: skipped, its files would sit in the bin with
        # no entry naming them, and Empty bin deletes those
        entry = load_record(os.path.join(PENDING, name), None)
        if not entry:
            continue
        entry["interrupted"] = True
        entry["label"] += " (interrupted: undo to put it back)"
        save_entry(entry)
        log(f"INTERRUPTED {entry['decision']}: {entry['label']} is in the bin")


def undo_problems(entry, entries):
    """Everything that would stop this undo, found before anything changes."""
    # a block on a Soulseek user changes nothing an album decision touches
    touches = lambda e: any(o["op"] != "ignore_user" for o in e["ops"])
    after = entries[entries.index(entry) + 1:]           # bin.json is in the order decisions were made
    later = [e for e in after if entry.get("album_id") is not None and touches(entry) and touches(e)
             and e.get("album_id") == entry["album_id"]]
    if later:
        return [f"undo the later {decision_name(later[-1]['decision'])} on this album first"]
    problems = []
    for o in entry["ops"]:
        if o.get("reversed"):
            continue                              # put back by an undo that stopped partway
        if o["op"] == "import":
            problems.append("Lidarr imported these files; to take the album back out, decide Keep MP3 "
                            "or Put in the bin on it in the queue")
        elif o["op"] == "move":
            try:
                require_mounted(mount_of(o["from"]))
                require_mounted(mount_of(o["to"]))
            except (RuntimeError, SystemExit) as e:
                problems.append(str(e))
                continue
            if o.get("pending") and os.path.exists(o["from"]):
                continue                          # merged back, or never started
            if not os.path.exists(o["to"]):
                problems.append(f"'{os.path.basename(o['to'])}' is no longer where Sift put it")
            elif os.path.exists(o["from"]):
                problems.append(f"'{os.path.basename(o['from'])}' is already back in its old place")
        elif o["op"] == "retag":
            tos = {c["to"] for c in o["changes"]}
            for c in o["changes"]:
                if not os.path.isfile(os.path.join(o["dir"], c["to"])):
                    problems.append(f"'{c['to']}' is missing")
                elif c["from"] not in tos and os.path.exists(os.path.join(o["dir"], c["from"])):
                    problems.append(f"'{c['from']}' is already there")
        elif o["op"] == "embed":
            for f in o["files"]:
                if not os.path.isfile(f["file"]):
                    problems.append(f"'{os.path.basename(f['file'])}' is missing")
                for k in f["kept"]:
                    kp = k if isinstance(k, str) else k["file"]
                    if not os.path.isfile(kp):
                        problems.append(f"the old picture '{os.path.basename(kp)}' is missing")
        elif o["op"] == "id3v1":
            if not os.path.isfile(o["file"]):
                problems.append(f"'{os.path.basename(o['file'])}' is missing")
            elif has_id3v1(o["file"]) and not tag_is_back(o):
                problems.append(f"already has a tag on the end: {o['file']}")
    return problems


# ---- ID3v1 tags on the end of old rips ---------------------------------------------

def tag_is_back(o):
    """An id3v1 op whose tag is already on the end: an undo that stopped after putting it back."""
    tag = base64.b64decode(o["tag"])
    with open(o["file"], "rb") as f:
        f.seek(0, os.SEEK_END)
        if f.tell() < len(tag):
            return False
        f.seek(-len(tag), os.SEEK_END)
        return f.read() == tag


def has_id3v1(path):
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        if f.tell() < 128:
            return False
        f.seek(-128, os.SEEK_END)
        return f.read(3) == b"TAG"


def strip_id3(folders=None):
    """Cut the ID3v1 tag off the end of every library FLAC that carries one and whose audio
    matches its own header MD5. Roon ignores the tag; the reference decoder trips over it,
    which is how these files were flagged as damaged. One bin entry per album folder holds
    each tag, so undo puts them back byte for byte."""
    lib = os.path.realpath(CONF["flac_dest"]) + "/"
    for f in folders or []:
        if not os.path.realpath(f).startswith(lib):
            raise RuntimeError(f"refusing: {f} is not in the FLAC library")
    folders = folders or [path for _, _, path in album_folders(CONF["flac_dest"])]
    done = 0
    for folder in folders:
        files = [p for p in fm.folder_audio([folder]) if p.lower().endswith(".flac") and has_id3v1(p)]
        if not files:
            continue
        with Lock():
            require_mounted(mount_of(folder))
            artist, title = (os.path.relpath(folder, CONF["flac_dest"]).split(os.sep) + ["", ""])[:2]
            item = {"id": HEALTH_BASE + zlib.crc32(folder.encode()) % 100_000_000, "artist": artist, "title": title}
            en = Entry("strip_id3", item)
            for p in files:
                r = fm.decode_check(p)
                if not r or not r["md5_ok"]:
                    log(f"strip-id3: left alone, audio doesn't match its header: {p}")
                    continue
                with open(p, "rb+") as f:
                    f.seek(-128, os.SEEK_END)
                    tag = f.read(128)
                    if tag[:3] != b"TAG":              # changed since has_id3v1 looked
                        continue
                    en.d["ops"].append({"op": "id3v1", "file": p, "tag": base64.b64encode(tag).decode()})
                    en.journal()
                    f.seek(-128, os.SEEK_END)
                    f.truncate()
                if subprocess.run(["flac", "-t", "-s", p], capture_output=True).returncode != 0:
                    # the tag wasn't what tripped the decoder: put it back as it was
                    with open(p, "ab") as f:
                        f.write(tag)
                    en.d["ops"].pop()
                    en.journal()
                    log(f"strip-id3: put the tag back, the file still fails flac -t without it: {p}")
                    continue
                fm.file_entry(p)                   # the file changed: its cache record starts over
                done += 1
            if not en.d["ops"]:
                drop_journal(en.d)
                continue
            save_entry(en.d)
            h = fm.load_json(HEALTH, {})
            if h.get("albums", {}).pop(folder, None) is not None:
                save_record(HEALTH, h)            # measured again on the next health run
            fm.save_cache()
        log(f"strip-id3: {len(en.d['ops'])} tag(s) cut from {artist} — {title}")
        print(f"{artist} — {title}: {len(en.d['ops'])} tag(s) cut", flush=True)
    print(f"{done} file(s) trimmed", flush=True)
    if done:
        with Lock():                               # a rebuild reads the files a decision moves
            refresh_queue()


# ---- decisions -----------------------------------------------------------------

def arrival_how(album_id):
    """How an album with no MP3 behind it reached the queue, for the Recently added list:
    a Downloads import, wanted by Sift (Add an album, Try again, Watch), or else Soularr.
    shortcut: an import is known only while its bin entry is kept; once the bin is emptied
    it reads as add or queue. Record it at import time if that ever matters."""
    if any(o["op"] == "import" and o.get("inst") == "flac" and o.get("album") == album_id
           for e in load_record(BIN, {"entries": []})["entries"] for o in e["ops"]):
        return "import"
    return "add" if str(album_id) in load_record(CONF["wanted"], {}) else "queue"


def keep_flac(item, en):
    do, k = item["_do"], str(item["id"])
    # an upgrade (an MP3 goes in the bin for it) is not an album Simon added; asked before
    # en.monitor below takes it off wanted.json
    how = None if do["mp3_dirs"] else arrival_how(item["id"])
    if item.get("one_album"):
        # the rest of this folder goes with the album, so the entries Lidarr misfiled
        # those tracks under must not go looking for them
        for other in item["_do"].get("foreign_ids", []):
            en.monitor("flac", other, False)
    if os.path.exists(do["dest"]):
        raise RuntimeError(f"already in the FLAC library: {do['dest']}")
    en.monitor("flac", item["id"], False)
    en.ledger("migrated", k, {
        "mbid": do["mbid"], "artist": item["artist"], "title": item["title"],
        "status": "sift_keep_flac", "dest": do["dest"], "mp3_dirs": do["mp3_dirs"],
        "mp3_id": do["mp3_id"], "started": now()})
    en.ledger("returned", k, None)
    en.ledger("refetched", k, None)
    en.move(do["flac_dir"], do["dest"])
    for d in do["mp3_dirs"]:
        en.to_bin(d)
    if do["mp3_id"]:
        en.monitor("mp3", do["mp3_id"], False)
    if do.get("shared_ok"):
        # the other entries the MP3 Lidarr filed this folder's tracks under
        for other in do.get("mp3_foreign_ids", []):
            en.monitor("mp3", other, False)
    if do["hold"]:
        en.to_bin(do["hold"])
        en.ledger("damaged", k, None)
    rec = fm.load_json(CONF["migrated"], {})[k]
    en.ledger("migrated", k, {**rec, **fm.arrival_stats(do["dest"]), "done": now()})
    if how:
        en.arrived(item["artist"], item["title"], how, do["dest"], do["mbid"])


def keep_mp3(item, en):
    do, k = item["_do"], str(item["id"])
    if item.get("one_album"):
        # the rest of this folder goes with the album, so the entries Lidarr misfiled
        # those tracks under must not go looking for them
        for other in item["_do"].get("foreign_ids", []):
            en.monitor("flac", other, False)
    en.monitor("flac", item["id"], False)
    en.ledger("returned", k, {"mbid": do["mbid"], "artist": item["artist"],
                              "title": item["title"], "status": "keep_mp3",
                              "decision": "sift_keep_mp3", "mp3_id": do["mp3_id"],
                              "mp3_dirs": do["mp3_dirs"], "decided": now()})
    if do["flac_dir"]:
        en.to_bin(do["flac_dir"])
    if do["hold"]:
        en.to_bin(do["hold"])
        en.ledger("damaged", k, None)


def bin_album(item, en):
    """An album with no MP3 behind it that wasn't wanted: the FLAC goes in the bin and
    nothing takes its place. Unmonitored, and recorded in the returned ledger so Soularr
    won't put it back on the wanted list - which Watch undoes, as it does for Keep MP3."""
    do, k = item["_do"], str(item["id"])
    if item.get("one_album"):
        for other in do.get("foreign_ids", []):
            en.monitor("flac", other, False)
    en.monitor("flac", item["id"], False)
    en.ledger("returned", k, {"mbid": do["mbid"], "artist": item["artist"],
                              "title": item["title"], "status": "bin_album",
                              "decision": "sift_bin_album", "mp3_id": None,
                              "mp3_dirs": [], "decided": now()})
    if do["flac_dir"]:
        en.to_bin(do["flac_dir"])
    if do["hold"]:
        en.to_bin(do["hold"])
        en.ledger("damaged", k, None)


def refetch(item, en):
    do, k = item["_do"], str(item["id"])
    if item.get("one_album"):
        # the rest of this folder goes with the album, so the entries Lidarr misfiled
        # those tracks under must not go looking for them
        for other in item["_do"].get("foreign_ids", []):
            en.monitor("flac", other, False)
    if do["flac_dir"]:
        en.to_bin(do["flac_dir"])
    if do["hold"]:
        en.to_bin(do["hold"])
        en.ledger("damaged", k, None)
    en.ledger("returned", k, None)
    if item.get("_release"):
        en.release(item["id"], item["_release"])
    en.monitor("flac", item["id"], True)


def dupe_keep_flac(item, en):
    """The FLAC is already in the library, so only the MP3 moves: into the bin."""
    do = item["_do"]
    if len(do["mp3_dirs"]) != 1:
        raise RuntimeError("several MP3 folders have this name, so Sift can't tell which to move")
    en.to_bin(do["mp3_dirs"][0])
    if do["mp3_id"]:
        en.monitor("mp3", do["mp3_id"], False)


def dupe_keep_mp3(item, en):
    en.to_bin(item["_do"]["flac_dir"])


def dupe_refetch(item, en):
    """Keep the MP3 and bin the FLAC, then have Soularr look for a better one: monitored in
    Lidarr-FLAC when Lidarr-FLAC has the album. When it doesn't, this is Keep MP3."""
    en.to_bin(item["_do"]["flac_dir"])
    if item["_do"].get("flac_album"):
        en.monitor("flac", item["_do"]["flac_album"], True)


DECISIONS = {"keep_flac": keep_flac, "keep_mp3": keep_mp3, "refetch": refetch, "bin_album": bin_album}
STAGEABLE = {"keep_flac", "keep_mp3", "refetch", "bin_album"}
DUPE_DECISIONS = {"keep_flac": dupe_keep_flac, "keep_mp3": dupe_keep_mp3, "refetch": dupe_refetch}


# ---- track tools ---------------------------------------------------------------

def set_override(album_id, change):
    ov = load_record(OVERRIDES, {})
    rec = ov.setdefault(str(album_id), {})
    change(rec)
    if not rec.get("pairs") and not rec.get("one_album"):
        ov.pop(str(album_id), None)
    save_record(OVERRIDES, ov)
    return ov.get(str(album_id))


def rename_in_overrides(album_id, mapping):
    def change(rec):
        for p in rec.get("pairs", []):
            p["flac"] = mapping.get(p["flac"], p["flac"])
    set_override(album_id, change)


def requick(item, ov):
    """Re-apply overrides to one album in queue.json - no fingerprinting, instant."""
    q = fm.load_json(QUEUE, {})
    for n, i in enumerate(q.get("items", [])):
        if i["id"] == item["id"]:
            q["items"][n] = apply_overrides(i, ov)
    fm.save_json(QUEUE, q)


def pair(item, m, f):
    mp3, flac = item["_files"]["mp3"], item["_files"]["flac"]
    if not (0 <= m < len(mp3) and 0 <= f < len(flac)):
        raise RuntimeError("no such track")
    a, b = os.path.basename(mp3[m]), os.path.basename(flac[f])

    def change(rec):
        rec["pairs"] = [p for p in rec.get("pairs", []) if p["mp3"] != a and p["flac"] != b]
        rec["pairs"].append({"mp3": a, "flac": b})
    requick(item, set_override(item["id"], change))
    log(f"paired by hand: {item['artist']} — {item['title']}: {a} = {b}")


def unpair(item, m):
    mp3 = item["_files"]["mp3"]
    if not 0 <= m < len(mp3):
        raise RuntimeError("no such track")
    a = os.path.basename(mp3[m])

    def change(rec):
        rec["pairs"] = [p for p in rec.get("pairs", []) if p["mp3"] != a]
    requick(item, set_override(item["id"], change))


def one_album(item, on):
    def change(rec):
        rec["one_album"] = on
    set_override(item["id"], change)
    log(f"one album {'on' if on else 'off'}: {item['artist']} — {item['title']}")


def bin_track(item, f):
    flac = item["_files"]["flac"]
    if not 0 <= f < len(flac):
        raise RuntimeError("no such track")
    en = Entry("bin_track", item)
    en.d["label"] += f": {os.path.basename(flac[f])}"
    en.to_bin(flac[f])
    save_entry(en.d)
    log(f"track to bin: {en.d['label']}")


TRACKNO = [re.compile(r"^(.* - )(\d{1,3})( - .+)$"), re.compile(r"^(\d{1,3})(\D.*)$")]


def renamed(name, number):
    for rx in TRACKNO:
        m = rx.match(name)
        if m:
            g = m.groups()
            width = len(g[1]) if rx is TRACKNO[0] else len(g[0])
            num = str(number).zfill(width)
            return g[0] + num + g[2] if rx is TRACKNO[0] else num + g[1]
    return name


def retag(folder, changes):
    """Rename and renumber files in one folder. Two passes through temporary names, so
    swapping 04 and 06 never collides. Every name is checked first, and a rename that fails
    puts back the ones before it, so no track is left under a temporary name."""
    froms = {c["from"] for c in changes}
    for c in changes:
        if not os.path.isfile(os.path.join(folder, c["from"])):
            raise RuntimeError(f"'{os.path.basename(c['from'])}' is missing")
        if c["to"] not in froms and os.path.exists(os.path.join(folder, c["to"])):
            raise RuntimeError(f"'{os.path.basename(c['to'])}' is already there")
    renames = [(c["from"], f".sift-tmp-{n}") for n, c in enumerate(changes)] \
        + [(f".sift-tmp-{n}", c["to"]) for n, c in enumerate(changes)]
    done = []
    try:
        for a, b in renames:
            os.rename(os.path.join(folder, a), os.path.join(folder, b))
            done.append((a, b))
    except OSError:
        for a, b in reversed(done):
            os.rename(os.path.join(folder, b), os.path.join(folder, a))
        raise
    for c in changes:
        path = os.path.join(folder, c["to"])
        m = mutagen.File(path, easy=True)
        if c["tag"] is None:
            if "tracknumber" in m:
                del m["tracknumber"]
        else:
            m["tracknumber"] = c["tag"]
        m.save()


def reorder(item, order):
    flac = item["_files"]["flac"]
    if sorted(order) != list(range(len(flac))):
        raise RuntimeError("the new order must list every track once")
    if not item.get("reorder"):
        raise RuntimeError("tracks span several folders")
    folder = os.path.dirname(flac[0])
    changes = []
    for pos, idx in enumerate(order, 1):
        name = os.path.basename(flac[idx])
        m = mutagen.File(flac[idx], easy=True)
        before = m.get("tracknumber")
        changes.append({"from": name, "to": renamed(name, pos), "tag": [str(pos)],
                        "tag_before": before})
    finals = {c["to"] for c in changes}
    if len(finals) != len(changes):
        raise RuntimeError("the new filenames would collide")
    others = set(os.listdir(folder)) - {c["from"] for c in changes}
    if finals & others:
        raise RuntimeError("a new filename is already taken in the folder")
    en = Entry("reorder", item)
    en.d["ops"].append({"op": "retag", "dir": folder, "album": item["id"], "changes": changes})
    en.journal()
    try:
        retag(folder, changes)
    except Exception:
        drop_journal(en.d)
        raise
    rename_in_overrides(item["id"], {c["from"]: c["to"] for c in changes})
    save_entry(en.d)
    log(f"reordered: {item['artist']} — {item['title']}")


def track_tool(album_id, tool, args):
    with Lock():
        item = find_item(album_id)
        if tool == "pair":
            pair(item, int(args[0]), int(args[1]))
            return
        if tool == "unpair":
            unpair(item, int(args[0]))
            return
        if tool == "one-album":
            one_album(item, args[0] == "on")
        elif tool == "bin-track":
            bin_track(item, int(args[0]))
            rescan("flac")
        elif tool == "block-user":
            block_user(item)
        elif tool == "reorder":
            reorder(item, [int(x) for x in args[0].split(",")])
            rescan("flac")
        else:
            raise SystemExit("unknown tool")
        refresh_queue()


def mark_wanted(album_id, on):
    """Keep wanted.json in step with what Sift monitors in Lidarr-FLAC. `on` may be the
    exact value to put back (a timestamp, or None to remove), as Undo does."""
    data = load_record(CONF["wanted"], {})
    if isinstance(on, str):
        data[str(album_id)] = on
    elif on:
        data[str(album_id)] = now()
    else:
        data.pop(str(album_id), None)
    save_record(CONF["wanted"], data)


def find_item(album_id):
    items = fm.load_json(QUEUE, {}).get("items", [])
    if sum(1 for i in items if i["id"] == album_id) > 1:  # two duplicate folders hashed alike
        raise SystemExit(f"Sift can't tell two albums apart, so it won't act on either (id {album_id})")
    for i in items:
        if i["id"] == album_id:
            return i
    raise SystemExit(f"album {album_id} is not in the queue")


def watch(item, on):
    """Monitoring only - no files move, so nothing goes in the bin."""
    lidarr("flac", "/album/monitor", "PUT", {"albumIds": [item["id"]], "monitored": on})
    mark_wanted(item["id"], on)
    k = str(item["id"])
    for which in ("returned", "damaged"):
        data = load_record(CONF[which], {})
        if k in data:
            data[k]["watch"] = on
            save_record(CONF[which], data)
    q = fm.load_json(QUEUE, {})
    for i in q.get("items", []):
        if i["id"] == item["id"]:
            i["watch"] = on
    fm.save_json(QUEUE, q)
    log(f"watch {'on' if on else 'off'}: {item['artist']} — {item['title']}")


DECISION_NAMES = {"keep_flac": "Keep FLAC", "keep_mp3": "Keep MP3", "refetch": "Get a better FLAC",
                  "bin_album": "Put in the bin", "dismiss": "Looks fine",
                  "unwant": "No longer wanted", "want": "Wanted", "retry": "Tried again"}


def decision_name(d):
    return DECISION_NAMES.get(d, d.replace("_", " "))


def decide(item, decision):
    if decision not in item["allowed"]:
        raise RuntimeError(f"{decision_name(decision)} is not available for this album")
    sig = item["_do"].get("files_sig")
    if sig and files_sig(item["_do"]) != sig:
        raise RuntimeError("its files have changed since they were checked: press Check now, then decide again")
    en = Entry(decision, item)
    table = {"dupe": DUPE_DECISIONS, "health": {"bin_album": health_bin, "refetch": health_refetch}}.get(item["_do"].get("kind"), DECISIONS)
    try:
        table[decision](item, en)
    except Exception as e:
        failed = []
        errors = undo_ops(en.d["ops"], failed)
        if failed:
            # something is still out of place, perhaps in the bin: keep what's left to put back
            # as a bin entry, so Undo can finish it and Empty bin never sees nameless files
            en.d["ops"] = failed
            en.d["interrupted"] = True
            en.d["label"] += " (rollback incomplete: undo to put it back)"
            save_entry(en.d)
        else:
            drop_journal(en.d)
        if errors:
            log(f"rollback problems: {errors}")
        why = " ".join(str(e).split()).rstrip(".")      # one line: the app shows it as it is
        log(f"Couldn't {decision_name(decision)} for {item['artist']} — {item['title']}: {why}. "
            + ("Not everything went back; Undo in the bin finishes it." if failed else "Nothing moved."))
        raise
    save_entry(en.d)
    log(f"{decision}: {en.d['label']}")


def refresh_queue(done_ids=()):
    """Drop decided albums at once so the app updates, then rebuild properly."""
    q = fm.load_json(QUEUE, {})
    if done_ids and q:
        q["items"] = [i for i in q["items"] if i["id"] not in done_ids]
        fm.save_json(QUEUE, q)
    if not os.environ.get("SIFT_NO_REBUILD"):
        write_queue(build_queue())


def resolve(album_id, decision, release=None):
    with Lock():
        item = find_item(album_id)
        if release is not None:
            try:
                item["_release"] = pick_release(item, decision, release)
            except RuntimeError as e:
                raise SystemExit(str(e))
        if decision == "dismiss":
            if "dismiss" not in item["allowed"]:
                raise SystemExit("not available for this album")
            dismiss(item)
            return
        if decision in ("watch_on", "watch_off"):
            if "watch" not in item["allowed"]:
                raise SystemExit("watching is not available for this album")
            watch(item, decision == "watch_on")
            return
        decide(item, decision)
        rescan("flac"), rescan("mp3")
        refresh_queue({album_id})


def resolve_many(decision, ids):
    """One decision for several albums, each its own bin entry so each undoes on its own.
    An album that fails is rolled back and skipped; the rest go ahead."""
    with Lock():
        items = [i for i in fm.load_json(QUEUE, {}).get("items", [])
                 if i["id"] in ids]
        done = set()
        for i in items:
            try:
                decide(i, decision)
                done.add(i["id"])
            except Exception as e:
                print(f"skipped {i['artist']} — {i['title']}: {e}", flush=True)
                remember("failed", {"at": now(), "decision": decision, "album_id": i["id"],
                                    "label": f"{i['artist']} — {i['title']}", "error": str(e)[:300]})
        rescan("flac"), rescan("mp3")
        refresh_queue(done)
    return done, items


MBID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"


def pick_release(item, decision, release):
    """The release to look for. The app sends its MBID, found again in the item as it is
    now: a check since the choice may have reordered the list, and a position would then
    name a different release. A bare position is still taken from the shell."""
    options = item.get("releases") or []
    if decision == "refetch" and isinstance(release, str):
        if any(r["release"] == release for r in options):
            return release
        raise RuntimeError("that release is no longer offered for this album; choose again")
    if decision != "refetch" or not 0 <= release < len(options):
        raise RuntimeError("no such release for this album")
    return options[release]["release"]


def apply_staged(spec):
    """Decisions staged in the app and then approved, each (album id, decision, release
    index or None). Each gets its own bin entry, as one at a time would; an album that
    fails is rolled back and skipped, and the rest go ahead."""
    with Lock():
        by_id = {i["id"]: i for i in fm.load_json(QUEUE, {}).get("items", [])}
        done = set()
        for album_id, decision, release in spec:
            i = by_id.get(album_id)
            label = f"{i['artist']} — {i['title']}" if i else f"album {album_id}"
            # one line per album as it starts and ends: the app follows these to take each
            # album off the Staged list as it is done
            print(f"working [{album_id}] {label}", flush=True)
            try:
                if not i:
                    raise RuntimeError("no longer in the queue")
                if release is not None:
                    i["_release"] = pick_release(i, decision, release)
                decide(i, decision)
                done.add(album_id)
                print(f"done [{album_id}] {decision}: {label}", flush=True)
            except Exception as e:
                print(f"skipped [{album_id}] {label}: {e}", flush=True)
                remember("failed", {"at": now(), "decision": decision, "album_id": album_id,
                                    "label": label, "error": str(e)[:300]})
        rescan("flac"), rescan("mp3")
        refresh_queue(done)
    log(f"apply-staged: {len(done)} of {len(spec)} done")
    return done


def remember(kind, record):
    """history.json keeps what leaves bin.json, so the history page and totals outlive it."""
    h = load_record(HISTORY, {})
    h.setdefault(kind, []).append(record)
    fm.save_json(HISTORY, h)


def summary(entry):
    return {k: entry.get(k) for k in ("id", "at", "decision", "album_id", "label", "bytes")}


def undo(entry_id):
    with Lock():
        b = load_record(BIN, {"entries": []})
        entry = next((e for e in b["entries"] if e["id"] == entry_id), None)
        if not entry:
            raise SystemExit("no such bin entry")
        problems = undo_problems(entry, b["entries"])
        if problems:
            raise SystemExit("can't undo, nothing changed: " + "; ".join(problems[:3]))
        for o in entry["ops"]:
            # another entry still blocks this user: leave them blocked, and that entry's
            # undo becomes the one that unblocks
            other = next((x for e in b["entries"] if e is not entry for x in e["ops"]
                          if x["op"] == "ignore_user" and x["user"] == o.get("user")), None)
            if o["op"] == "ignore_user" and o["added"] and other:
                o["added"], other["added"] = False, True
        errors = undo_ops(entry["ops"], progress=lambda: save_record(BIN, b))
        if errors:
            log(f"undo {entry['label']} incomplete: {errors}")
            raise SystemExit("undo incomplete, Undo again to finish once fixed: " + "; ".join(errors))
        b["entries"] = [e for e in b["entries"] if e["id"] != entry_id]
        save_record(BIN, b)
        remember("undone", {**summary(entry), "undone": now()})
        rescan("flac"), rescan("mp3")
        refresh_queue()
        if entry["decision"] in ("unwant", "want", "retry"):
            try:
                scan_wanted()                     # back on the Wanted tab straight away
            except Exception as e:
                log(f"WARNING: Soularr's wanted list not read ({e})")
        if entry["decision"] == "art":
            try:
                scan_artwork()                    # a library album may be missing its artwork again
            except Exception as e:
                log(f"WARNING: albums missing artwork not listed ({e})")
    log(f"undo {entry['decision']}: {entry['label']}")


SETTINGS = os.path.join(STATE, "settings.json")      # written by the web app


def bin_roots():
    roots = []
    for m, root in CONF["bins"].items():
        real = os.path.realpath(root)
        # only ever a folder named Sift-bin directly on one of the two drives,
        # and both are checked before anything is deleted
        if os.path.basename(real) != "Sift-bin" or os.path.dirname(real) != m:
            raise SystemExit(f"refusing to empty unexpected bin path {real}")
        require_mounted(m)
        if os.path.isdir(real):
            roots.append(real)
    return roots


def older_than(entries, days):
    cut = datetime.now() - timedelta(days=days)
    return [e for e in entries if datetime.fromisoformat(e["at"]) < cut]


def unfinished(entry):
    return any(o["op"] == "move" and o.get("pending") and not o.get("reversed") for o in entry.get("ops", []))


def empty_bin(days=None):
    """Delete everything in the bin, or with `days` only the entries older than that. One
    entry at a time, saving bin.json after each, so a delete that fails partway never leaves
    an entry listed whose files are gone."""
    with Lock():
        b = load_record(BIN, {"entries": []})
        gone = b["entries"] if days is None else older_than(b["entries"], days)
        # a move cut off partway may have left an album split between library folders:
        # its entry is the only record of that, so it stays until Undo finishes it
        kept = [e for e in gone if unfinished(e)]
        gone = [e for e in gone if not unfinished(e)]
        roots = bin_roots()
        emptied, error = [], None
        for e in gone:
            try:
                for real in roots:
                    remove_tree(os.path.join(real, e["id"]))
            except OSError as err:
                error = f"{e['label']}: {err}"
                break
            emptied.append(e)
            b["entries"] = [x for x in b["entries"] if x["id"] != e["id"]]
            save_record(BIN, b)
        if days is None and not error:
            # leftovers no entry names, e.g. from before bin.json existed
            keep = {e["id"] for e in kept}
            for real in roots:
                for name in os.listdir(real):
                    if name not in keep:
                        remove_tree(os.path.join(real, name))
        freed = sum(e.get("bytes", 0) for e in emptied)
        if emptied:
            remember("emptied", {"at": now(), "bytes": freed, "entries": [summary(e) for e in emptied]})
    log(f"emptied bin{f' (older than {days} days)' if days else ''}: {len(emptied)} entries, {freed / 1e9:.1f} GB"
        + (f"; kept {len(kept)} with a move to finish: undo them first" if kept else "")
        + (f"; stopped at {error}" if error else ""))
    if error:
        raise RuntimeError(f"emptying stopped at {error}")


def remove_tree(path):
    """A symlink in the bin is only ever unlinked, never followed."""
    if os.path.islink(path):
        os.unlink(path)
    elif os.path.isdir(path):
        shutil.rmtree(path)
    elif os.path.exists(path):
        os.remove(path)


def adopt(path, label):
    path = os.path.realpath(path)
    m = mount_of(path)
    # resolved like path, so a root reached through a symlink still counts
    roots = {os.path.realpath(r) for r in (m, CONF["flac_src"], CONF["mp3_root"], CONF["flac_dest"], *CONF["bins"].values())}
    if path in roots or any(path.startswith(os.path.realpath(b) + "/") for b in CONF["bins"].values()):
        raise RuntimeError(f"refusing: {path} is a library root, a bin, or already in one")
    with Lock():
        item = {"id": None, "artist": label, "title": "(added from the shell)"}
        en = Entry("adopted", item)
        en.d["label"] = label
        en.to_bin(path)
        save_entry(en.d)
    log(f"adopted into bin: {path}")


# ---- manual Soulseek downloads --------------------------------------------------
# Folders downloaded by hand in slskd sit in its downloads folder: Soularr imports only
# what it grabbed itself, and neither Lidarr watches the folder. Sift lists them, asks
# the right Lidarr how it would file each one, and imports the whole folder in one
# ManualImport command. Lidarr does the move and the renaming; the emptied folder goes
# in the bin. The imported album then arrives in the queue like any Soularr download.

DOWNLOADS = os.path.join(STATE, "downloads.json")
DOWNLOAD_BASE = 700_000_000    # ids below the health and duplicate ranges, stable per folder name
# Lidarr's own advice, which the app can override with Import anyway; any other rejection blocks
ADVISORY = ("has missing tracks", "album release not requested")


def download_id(name):
    return DOWNLOAD_BASE + zlib.crc32(name.encode()) % 100_000_000


def transfer_folders():
    """Each download folder's Soulseek user and last finish, which folders still have a
    transfer going, and per folder each file's last attempt (file name: succeeded). slskd
    names the local folder after the remote one's last part. Soularr clears finished and
    failed transfers from slskd's list, but they stay in this database."""
    done, busy, last = {}, set(), {}
    try:
        db = sqlite3.connect(CONF["transfers_db"], uri=True)
        rows = db.execute("select Username, Filename, State, EndedAt from Transfers where Direction = 'Download'").fetchall()
    except Exception:
        return done, busy, {}
    for user, name, state, ended in rows:
        parts = name.replace("\\", "/").split("/")
        folder = parts[-2] if len(parts) > 1 else ""
        if not state & 16:                        # not yet Completed
            busy.add(folder)
            continue
        if state == 48 and (ended or "") >= done.get(folder, ("", ""))[1]:   # Completed | Succeeded
            done[folder] = (user, ended or "")
        files = last.setdefault(folder, {})
        if (ended or "") >= files.get(parts[-1], ("", False, ""))[0]:
            files[parts[-1]] = (ended or "", state == 48, user)
    # a failure counts only from a user who delivered something to the folder: an abandoned
    # attempt from someone else (the FLAC that never started, before the MP3 that did) isn't missing
    givers = {f: {u for _, ok, u in files.values() if ok} for f, files in last.items()}
    failed = {f: sorted(n for n, (_, ok, u) in files.items() if not ok and u in givers[f]) for f, files in last.items()}
    return done, busy, failed


def download_tags(files):
    tags = {}
    try:
        m = mutagen.File(files[0], easy=True)
        for k, keys in (("artist", ("albumartist", "artist")), ("album", ("album",)),
                        ("mbid", ("musicbrainz_albumid",)), ("date", ("date", "originaldate"))):
            for key in keys:
                if m and m.get(key):
                    tags[k] = str(m[key][0])[:200]
                    break
    except Exception:
        pass
    return tags


def lidarr_view(inst, name, folder, files):
    """How this Lidarr would file the folder: GET /manualimport gives, per file, the artist,
    album, release and tracks it matched, and any reason it would rather not."""
    root = CONF["downloads_in"].get(inst)
    inside = root.rstrip("/") + "/" + name
    try:
        rows = lidarr(inst, "/manualimport?folder=" + urllib.parse.quote(inside) + "&filterExistingFiles=false")
    except Exception as e:
        return {"error": f"couldn't ask Lidarr{'-FLAC' if inst == 'flac' else ''} about the folder ({str(e)[:120]})"}
    by_path = {r.get("path"): r for r in rows if isinstance(r, dict)}
    view = {"error": None, "files": [], "unmapped": 0, "rejections": [], "albums": 0,
            "artist": None, "title": None, "album_id": None, "artist_id": None, "release": None, "_rows": []}
    albums, reasons = {}, set()
    for f in files:
        r = by_path.get(inside + "/" + os.path.relpath(f, folder).replace(os.sep, "/"))
        if not r:
            view["files"].append({"mapped": False, "tracks": "", "why": ["Lidarr didn't list this file"]})
            view["unmapped"] += 1
            continue
        alb, art = r.get("album") or {}, r.get("artist") or {}
        tracks = r.get("tracks") or []
        why = [x.get("reason", "") for x in r.get("rejections") or []]
        reasons.update(why)
        ok = bool(alb.get("id") and art.get("id") and tracks)
        if not ok:
            view["unmapped"] += 1
        else:
            albums.setdefault((art["id"], alb["id"]), (art.get("artistName", ""), alb.get("title", ""), r.get("albumReleaseId")))
        view["files"].append({"mapped": ok, "why": why,
                              "tracks": ", ".join(f"{t.get('trackNumber') or ''} {t.get('title') or ''}".strip() for t in tracks)})
        view["_rows"].append(r)
    view["albums"] = len(albums)
    view["rejections"] = sorted(reasons)
    if len(albums) == 1:
        (art_id, alb_id), (artist, title, rel_id) = next(iter(albums.items()))
        view.update(artist=artist, title=title, album_id=alb_id, artist_id=art_id)
        rel = next((o for o in release_options(alb_id, inst) if o["selected"]), None)
        view["release"] = rel and {"title": rel["title"], "tracks": rel["tracks"], "date": rel["date"], "format": rel["format"]}
    return view


def lookup_album(inst, tags, name):
    """What Add to Lidarr would add: the album the files' MusicBrainz id names, else the
    first match for their artist and album (or the folder's name)."""
    mbid = tags.get("mbid", "")
    term = f"lidarr:{mbid}" if re.fullmatch(r"[0-9a-f-]{36}", mbid) else " ".join(x for x in (tags.get("artist"), tags.get("album")) if x) or name
    try:
        hits = lidarr(inst, "/album/lookup?term=" + urllib.parse.quote(term))
    except Exception:
        return None
    hits = [h for h in hits if isinstance(h, dict) and h.get("foreignAlbumId")] if isinstance(hits, list) else []
    if not hits:
        return None
    h = hits[0]
    return {"artist": (h.get("artist") or {}).get("artistName", ""), "title": h.get("title", ""),
            "mbid": h["foreignAlbumId"], "year": (h.get("releaseDate") or "")[:4], "by_id": term.startswith("lidarr:"),
            "type": h.get("albumType", "")}


def import_block(item, force=False):
    """Why Import is refused, or None. `force` waives only Lidarr's advisory rejections and
    a release whose track count differs from the folder's, never a missing track or file."""
    v = item.get("lidarr")
    if item["busy"]:
        return "Still downloading"
    if item["kind"] == "mixed":
        return "The folder holds both FLAC and MP3 files; sort it out by hand first"
    if item["kind"] == "none":
        return "No audio files in the folder"
    if item.get("damaged"):
        return fm.count(item["damaged"], "FLAC file is damaged", "FLAC files are damaged")
    if not v:
        return item.get("blocked") or "Lidarr can't see the folder"
    if v.get("error"):
        return v["error"]
    who = "Lidarr-FLAC" if item["inst"] == "flac" else "Lidarr-MP3"
    if v["albums"] == 0:
        return f"{who} doesn't know this album" + (": add it first" if item.get("add") else ", and MusicBrainz has nothing to add" + (": keep it as is" if keep_dest(item) else ""))
    if v["albums"] > 1:
        return f"{who} files these tracks under {v['albums']} different albums"
    if v["unmapped"]:
        return f"{v['unmapped']} file{'s have' if v['unmapped'] != 1 else ' has'} no track in the release"
    hard = [r for r in v["rejections"] if not r.lower().startswith(ADVISORY)]
    if hard:
        return f"{who} won't import it: {hard[0]}"
    if force:
        return None
    soft = [r for r in v["rejections"]]
    if v["release"] and v["release"]["tracks"] != len(item["tracks"]):
        return f"The release has {v['release']['tracks']} tracks, the folder {len(item['tracks'])}"
    if soft:
        return f"{who} advises against it: {soft[0]}"
    return None


def item_from_download(name, folder, files, busy, source):
    exts = {os.path.splitext(f)[1].lower() for f in files}
    kind = "none" if not files else "flac" if exts == {".flac"} else "mp3" if exts == {".mp3"} else "mixed"
    inst = {"flac": "flac", "mp3": "mp3"}.get(kind)
    tr = tracks(files, flac=kind == "flac", checks=not busy) if files else []
    tags = download_tags(files) if files else {}
    item_id = download_id(name)
    main, _ = covers(item_id, [folder], files, [], []) if files else (False, [])
    item = {
        "id": item_id, "name": name, "kind": kind, "inst": inst, "busy": busy,
        "artist": tags.get("artist") or "", "title": tags.get("album") or name, "date": tags.get("date", "")[:4],
        "tracks": tr, "seconds": round(sum(t["secs"] or 0 for t in tr), 1),
        "bytes": sum(os.path.getsize(f) for f in files), "damaged": sum(1 for t in tr if t.get("damaged")),
        "source": source and {"user": source[0], "when": source[1][:19].replace(" ", "T")},
        "first_seen": datetime.fromtimestamp(os.path.getmtime(folder)).isoformat(timespec="seconds"),
        "cover": main, "lidarr": None, "add": None, "releases": [], "blocked": None, "force_ok": False,
        "_dir": folder, "_files": files,
    }
    if inst and not busy and not item["damaged"]:
        if not CONF["downloads_in"].get(inst):
            item["blocked"] = ("Lidarr-MP3 can't see the downloads folder" if inst == "mp3"
                               else "Lidarr-FLAC can't see the downloads folder")
        else:
            v = lidarr_view(inst, name, folder, files)
            item["lidarr"] = v
            if not v.get("error") and v["albums"] == 0:
                item["add"] = lookup_album(inst, tags, name)
            if v.get("album_id"):
                item["releases"] = release_options(v["album_id"], inst)
                item["artist"], item["title"] = v["artist"] or item["artist"], v["title"] or item["title"]
            elif item["add"] and not item["artist"]:
                item["artist"], item["title"] = item["add"]["artist"], item["add"]["title"]
    item["blocked"] = import_block(item)
    item["force_ok"] = bool(item["blocked"]) and import_block(item, force=True) is None
    item["allowed"] = (["import"] if not item["blocked"] else []) + (["import_anyway"] if item["force_ok"] else []) \
        + (["add"] if item["add"] and item["lidarr"] and item["lidarr"]["albums"] == 0 else []) \
        + (["release"] if len(item["releases"]) > 1 else []) + (["keep"] if keep_dest(item) else []) \
        + (["keep_find"] if keep_dest(item) and item["kind"] == "mp3" else []) \
        + (["bin"] if not busy else [])
    k = keep_dest(item)
    item["keep"] = k and ("MP3/" + os.path.relpath(k, CONF["mp3_root"]) if item["kind"] == "mp3"
                          else "FLAC/" + os.path.relpath(k, CONF["flac_dest"]))
    return item


def keep_dest(item):
    """Where Keep as is files a download, as Artist/Album named from its tags: an MP3
    folder into the MP3 library, a FLAC one nobody can place (Lidarr doesn't know it and
    MusicBrainz has nothing to add) into the Roon FLAC library. None when Keep isn't on offer."""
    v = item.get("lidarr")
    if item["busy"] or item["damaged"] or not item["artist"] or not item["title"]:
        return None
    if item["kind"] == "mp3":
        root = CONF["mp3_root"]                  # the MP3 Lidarr can't see downloads: Keep is the way in
    elif item["kind"] == "flac" and v and not v.get("error") and v["albums"] == 0 and not item.get("add"):
        root = CONF["flac_dest"]
    else:
        return None
    return library_name(root, item["artist"], item["title"], item["date"])


def library_name(root, artist, title, date):
    """Artist/Album under `root`, no year (Simon's choice, 14 Oct 2026): the one naming rule for
    anything filed by tags, by Keep as is here and by Sleeve's Send to Soulseek (sleeve-file).
    `date` is accepted and ignored. None if a name is empty."""
    # the start trimmed before cutting and the end after, so a long name never ends in "." or
    # " " (NTFS won't take it), and any name valid before maps to the same folder as before
    clean = lambda x: re.sub(r'[\x00-\x1f/\\:*?"<>|]', "_", x or "").lstrip(" .")[:120].rstrip(" .")
    artist, title = clean(artist), clean(title)
    if not artist or not title:
        return None
    # merge "XEXA" into an existing "Xexa", as the migration does, and a name spelled with
    # combining accents into the same name spelled with accented letters
    same = lambda a, b: unicodedata.normalize("NFC", a).casefold() == unicodedata.normalize("NFC", b).casefold()
    try:
        artist = next((d for d in os.listdir(root) if same(d, artist)), artist)
    except OSError:
        pass
    try:
        title = next((d for d in os.listdir(os.path.join(root, artist)) if same(d, title)), title)
    except OSError:
        pass
    return os.path.join(root, artist, title)


SLEEVE_ENTRIES = os.environ.get("SIFT_SLEEVE_ENTRIES") or os.path.expanduser("~/.local/state/sleeve/entries.json")


def sleeve_claims():
    """Download folders Sleeve's Send to Soulseek is handling: Sift neither lists nor touches
    them, except to file one when Sleeve asks (sleeve-file). See ~/claude-roon/sleeve_state.py."""
    return sleeve_state.claims(SLEEVE_ENTRIES)


def scan_downloads():
    """List the download folders and write downloads.json. Nothing moves."""
    root = CONF["downloads_dir"]
    items = []
    if os.path.isdir(root):
        done, busy, failed = transfer_folders()
        claimed = sleeve_claims()
        for name in sorted(os.listdir(root)):
            folder = os.path.join(root, name)
            if name in claimed or name in CONF["downloads_skip"] or name.startswith(".") or os.path.islink(folder) or not os.path.isdir(folder):
                continue
            item = item_from_download(name, folder, fm.folder_audio([folder]), name in busy, done.get(name))
            # files whose last attempt failed and that aren't in the folder anyway
            have = {os.path.splitext(n)[0].casefold() for n in os.listdir(folder)}
            item["failed"] = [n for n in failed.get(name, []) if os.path.splitext(n)[0].casefold() not in have][:50]
            items.append(item)
        fm.save_cache()
    old = {str(i["id"]): i.get("first_seen") for i in fm.load_json(DOWNLOADS, {}).get("items", [])}
    for i in items:
        i["first_seen"] = old.get(str(i["id"])) or i["first_seen"]
    fm.save_json(DOWNLOADS, {"checked": now(), "items": items})
    return items


SOULARR_WANTED = os.path.join(STATE, "soularr-wanted.json")


def scan_wanted():
    """What Soularr is still looking for: Lidarr-FLAC's monitored missing albums (its
    search_source). Written as soularr-wanted.json for the Wanted tab, with a small cover
    for each, fetched once: Lidarr's copy of the picture, else the Cover Art Archive's."""
    old = {i.get("id"): i for i in fm.load_json(SOULARR_WANTED, {}).get("items", [])}
    items, page = [], 1
    while True:
        r = lidarr("flac", f"/wanted/missing?page={page}&pageSize=500&monitored=true&includeArtist=true")
        items += [{"id": a["id"], "artist": a["artist"]["artistName"], "title": a["title"],
                   "year": (a.get("releaseDate") or "")[:4], "type": a.get("albumType") or "",
                   "_mbid": a.get("foreignAlbumId"),
                   "_pic": next((im.get("remoteUrl") for im in a.get("images") or [] if im.get("coverType") == "cover"), None)}
                  for a in r["records"]]
        if page * 500 >= r["totalRecords"]:
            break
        page += 1
    os.makedirs(COVERS, exist_ok=True)
    for i in items:
        out = os.path.join(COVERS, f"w{i['id']}.jpg")
        if os.path.exists(out) or i["id"] in old and not old[i["id"]].get("cover"):
            i["cover"] = os.path.exists(out)      # a cover that wasn't found isn't asked for again
            continue
        data = (i["_pic"] and fetch_bytes(i["_pic"])) or (i["_mbid"] and fetch_bytes(
            f"https://coverartarchive.org/release-group/{i['_mbid']}/front-250", {"User-Agent": "sift/1 (roon)"}))
        if data:
            with open(out + ".tmp", "wb") as f:
                f.write(data)
            os.replace(out + ".tmp", out)
            shrink(out)
        i["cover"] = bool(data)
    deny = load_record(CONF["denylist"], {})
    for i in items:
        i["skipped"] = str(i["id"]) in deny
    items.sort(key=lambda i: (i["artist"].casefold(), i["title"].casefold()))
    fm.save_json(SOULARR_WANTED, {"checked": now(), "items": items})
    return items


def unwant(album_id):
    """Take an album off Soularr's wanted list: unmonitored in Lidarr-FLAC, as a bin entry
    whose Undo monitors it again."""
    with Lock():
        item = next((i for i in fm.load_json(SOULARR_WANTED, {}).get("items", []) if i["id"] == album_id), None)
        if not item:
            raise SystemExit("that album isn't on the wanted list; press Check now")
        en = Entry("unwant", item)
        en.monitor("flac", album_id, False)
        save_entry(en.d)
        w = fm.load_json(SOULARR_WANTED, {})
        w["items"] = [i for i in w["items"] if i["id"] != album_id]
        fm.save_json(SOULARR_WANTED, w)
        log(f"no longer wanted: {item['artist']} — {item['title']} (Lidarr-FLAC album {album_id})")


WANT_SEARCH = os.path.join(STATE, "want-search.json")


def want_search(term):
    """Look an album up on MusicBrainz through Lidarr-FLAC (as ~/claude-roon/want.mjs find
    does), kept in want-search.json so the app can pick one by its number in the list."""
    try:
        hits = lidarr("flac", "/album/lookup?term=" + urllib.parse.quote(term))
    except urllib.error.HTTPError as e:
        if e.code < 500:
            raise
        # Lidarr answers 503 when it can't read its metadata server's reply, which happens for
        # some searches and not others ("daft punk" fails, "daft punk homework" doesn't)
        fm.save_json(WANT_SEARCH, {"id": int(time.time() * 1000), "items": [], "failed": True})
        return []
    hits = [h for h in hits if isinstance(h, dict) and h.get("foreignAlbumId")] if isinstance(hits, list) else []
    wanted = {i["id"] for i in fm.load_json(SOULARR_WANTED, {}).get("items", []) if not i.get("skipped")}
    items = [{"artist": (h.get("artist") or {}).get("artistName") or "", "title": h.get("title") or "",
              "year": (h.get("releaseDate") or "")[:4], "type": h.get("albumType") or "",
              "more": ", ".join(t if isinstance(t, str) else t.get("name", "") for t in h.get("secondaryTypes") or []),
              "note": h.get("disambiguation") or "", "wanted": bool(h.get("id")) and h["id"] in wanted,
              "_mbid": h["foreignAlbumId"]} for h in hits[:25]]
    fm.save_json(WANT_SEARCH, {"id": int(time.time() * 1000), "items": items})
    return items


def want_album(decision, item):
    """Monitored in Lidarr-FLAC and taken off both lists that make Soularr pass an album over:
    Sift's returned ledger and Soularr's failed-import denylist. Undo puts all three back.
    shortcut: Soularr may rewrite its denylist from a copy read before this, if one of its
    runs is under way and another import fails; then Try again on the Wanted tab again."""
    en = Entry(decision, item)
    k = str(item["id"])
    en.ledger("returned", k, None)
    if k in load_record(CONF["denylist"], {}):
        en.ledger("denylist", k, None)
    en.monitor("flac", item["id"], True)
    save_entry(en.d)
    log(f"{decision_name(decision).lower()}: {item['artist']} — {item['title']} (Lidarr-FLAC album {item['id']})")


def want_clear(album_id):
    """Take a Lidarr-FLAC album off the two lists that make Soularr pass it over, as Add an
    album does: Sift's returned ledger and Soularr's failed-import denylist. A bin entry, so
    Undo puts both back. Monitoring is left as it is (want.mjs add sets it)."""
    with Lock():
        a = lidarr("flac", f"/album/{album_id}")
        en = Entry("want", {"id": album_id, "artist": a["artist"]["artistName"], "title": a["title"]})
        k = str(album_id)
        en.ledger("returned", k, None)
        if k in load_record(CONF["denylist"], {}):
            en.ledger("denylist", k, None)
        save_entry(en.d)
    log(f"wanted: {a['artist']['artistName']} — {a['title']} (Lidarr-FLAC album {album_id})")


def want_retry(album_id):
    """Try again for a wanted album Soularr skips since its download failed to import."""
    with Lock():
        item = next((i for i in fm.load_json(SOULARR_WANTED, {}).get("items", []) if i["id"] == album_id), None)
        if not item or not item.get("skipped"):
            raise SystemExit("that album isn't one Soularr skips; press Check now")
        want_album("retry", item)
    try:
        scan_wanted()
    except Exception as e:
        log(f"WARNING: Soularr's wanted list not read ({e})")


def want_add(search_id, n):
    """Put result `n` of the last search on Soularr's wanted list: added to Lidarr-FLAC if it
    isn't there, monitored, and cleared from the returned ledger as Keep it and look for a
    FLAC does, so Soularr doesn't pass it over. A bin entry whose Undo unmonitors it again."""
    with Lock():
        s = fm.load_json(WANT_SEARCH, {})
        if s.get("id") != search_id or not 0 <= n < len(s.get("items", [])):
            raise SystemExit("that search has been replaced by another: search again")
        item = s["items"][n]
        album = flac_album(item["_mbid"])
        if any(i["id"] == album and not i.get("skipped") for i in fm.load_json(SOULARR_WANTED, {}).get("items", [])):
            raise SystemExit("that album is already on the wanted list")
        want_album("want", {"id": album, "artist": item["artist"], "title": item["title"]})
    try:
        scan_wanted()                             # on the Wanted tab straight away
    except Exception as e:
        log(f"WARNING: Soularr's wanted list not read ({e})")


def find_download(item_id):
    items = fm.load_json(DOWNLOADS, {}).get("items", [])
    if sum(1 for i in items if i["id"] == item_id) > 1:   # two folder names hashed alike
        raise SystemExit(f"two downloads share id {item_id}; rename one folder, then press Check now")
    for i in items:
        if i["id"] == item_id:
            if not os.path.isdir(i["_dir"]):
                raise SystemExit("that download folder is gone; press Check now")
            if os.path.basename(i["_dir"]) in sleeve_claims():
                raise SystemExit("Sleeve is handling that download (Send to Soulseek); press Check now")
            return i
    raise SystemExit(f"download {item_id} is not listed; press Check now")


def wait_command(inst, cmd_id, minutes=15):
    for _ in range(minutes * 30):
        c = lidarr(inst, f"/command/{cmd_id}")
        if c.get("status") in ("completed", "failed", "aborted", "cancelled"):
            return c
        time.sleep(2)
    return {"status": "timeout"}


def fetch_bytes(url, headers=None):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=60) as r:
            if r.status == 200 and r.headers.get("Content-Type", "").startswith("image/"):
                return r.read()
    except Exception:
        pass
    return None


def fetch_cover(inst, album_id):
    """Put a cover.jpg beside an imported album's files, if it has none: Lidarr's own
    picture of the album, else the Cover Art Archive's for the release or release group.
    Returns the file written, or None (no art anywhere, or the folder already has some)."""
    files = lidarr(inst, f"/trackfile?albumId={album_id}")
    if not isinstance(files, list) or not files:
        return None
    roots = lidarr(inst, "/rootfolder")
    root = (roots[0]["path"] if isinstance(roots, list) and roots else "/music").rstrip("/")
    inside = os.path.dirname(files[0]["path"])
    if not inside.startswith(root + "/"):
        return None
    folder = os.path.join(CONF["flac_src" if inst == "flac" else "mp3_root"], os.path.relpath(inside, root))
    if not os.path.isdir(folder) or any(n.lower().endswith((".jpg", ".jpeg", ".png")) for n in os.listdir(folder)):
        return None
    album = lidarr(inst, f"/album/{album_id}")
    data = None
    for im in album.get("images") or []:
        if im.get("coverType") == "cover" and im.get("url"):
            data = fetch_bytes(CONF[f"{inst}_api"].replace("/api/v1", "") + im["url"], {"X-Api-Key": api_key(inst)})
            break
    rel = next((r["foreignReleaseId"] for r in album.get("releases", []) if r.get("monitored")), None)
    for kind, mbid in (("release", rel), ("release-group", album.get("foreignAlbumId"))):
        if data or not mbid:
            continue
        data = fetch_bytes(f"https://coverartarchive.org/{kind}/{mbid}/front-500", {"User-Agent": "sift/1 (roon)"})
    if not data:
        return None
    out = os.path.join(folder, "cover.jpg")
    with open(out + ".tmp", "wb") as f:
        f.write(data)
    os.replace(out + ".tmp", out)
    shrink(out)
    return out


def fetch_cover_cli(inst, album_id):
    """fetch-cover from the shell: under the lock, and recorded in the bin like any write."""
    with Lock():
        out = fetch_cover(inst, album_id)
        if out:
            # the bin's album ids are Lidarr-FLAC's: an MP3 album's id would block Undo on
            # an unrelated FLAC album that happens to share it
            en = Entry("cover", {"id": album_id if inst == "flac" else None, "artist": f"Lidarr{'-FLAC' if inst == 'flac' else ''} album {album_id}",
                                 "title": "cover.jpg"})
            en.d["ops"].append({"op": "wrote", "file": out, "sha": file_sha(out)})
            save_entry(en.d)
    return out


def download_import(item, force=False):
    """One ManualImport for the whole folder, importMode move, checked again first."""
    inst, name, folder, files = item["inst"], item["name"], item["_dir"], item["_files"]
    if fm.folder_audio([folder]) != files:
        raise RuntimeError("the folder's files have changed since it was listed: press Check now, then try again")
    if force and not item.get("force_ok"):
        raise RuntimeError("Import anyway can't get past what blocks this one")
    fresh = dict(item, lidarr=lidarr_view(inst, name, folder, files))
    fresh["blocked"] = None
    blocked = import_block(fresh, force=force)
    if blocked:
        raise RuntimeError(f"not imported: {blocked}")
    rows = fresh["lidarr"]["_rows"]
    payload = [{"path": r["path"], "artistId": r["artist"]["id"], "albumId": r["album"]["id"],
                "albumReleaseId": r.get("albumReleaseId"), "trackIds": [t["id"] for t in r["tracks"]],
                "quality": r.get("quality"), "indexerFlags": r.get("indexerFlags", 0), "disableReleaseSwitching": True}
               for r in rows]
    label = f"{fresh['lidarr']['artist']} — {fresh['lidarr']['title']}"
    en = Entry("import_download", {"id": item["id"], "artist": fresh["lidarr"]["artist"], "title": fresh["lidarr"]["title"]})
    en.d["ops"].append({"op": "import", "inst": inst, "album": fresh["lidarr"]["album_id"], "files": len(payload), "folder": name})
    en.journal()
    cmd = lidarr(inst, "/command", "POST", {"name": "ManualImport", "files": payload, "importMode": "move", "replaceExistingFiles": False})
    en.d["ops"][0]["command"] = cmd.get("id")
    en.journal()
    done = wait_command(inst, cmd.get("id")) if cmd.get("id") else {"status": "completed"}
    left = fm.folder_audio([folder])
    if done.get("status") != "completed" or left:
        why = (f"Lidarr's import {done.get('status', 'ended')} with {len(left)} of {len(files)} files still in the folder"
               + (f": {done.get('message')}" if done.get("message") else ""))
        if len(left) < len(files) or done.get("status") == "timeout":
            # some files may be in the library already: recorded, so the bin says where they came from
            en.d["ops"][0]["left"] = len(left)
            en.d["interrupted"] = True
            en.d["label"] += (f" (partly imported: {len(files) - len(left)} of {len(files)} files)" if len(left) < len(files)
                              else " (Lidarr was still importing when Sift stopped waiting)")
            save_entry(en.d)
            raise RuntimeError(why + ". It is recorded in the bin; look in Lidarr's Activity, then press Check now")
        drop_journal(en.d)
        raise RuntimeError(why + ". Nothing is recorded; look in Lidarr's Activity, then press Check now")
    # the folder is left holding cover art and the like: into the bin, so nothing is deleted here
    if os.path.isdir(folder):
        en.to_bin(folder)
    try:
        cover_file = fetch_cover(inst, fresh["lidarr"]["album_id"])
        if cover_file:
            en.d["ops"].append({"op": "wrote", "file": cover_file, "sha": file_sha(cover_file)})
    except Exception as e:
        log(f"WARNING: no cover fetched for {label} ({e})")
    save_entry(en.d)
    log(f"imported download {name} into Lidarr{'-FLAC' if inst == 'flac' else ''} as {label} ({len(payload)} files)")


def download_add(item):
    """Add the album Add to Lidarr named, unmonitored, so the folder can be filed under it."""
    inst, add = item["inst"], item.get("add")
    if not add:
        raise RuntimeError("nothing to add: MusicBrainz has no match for this folder")
    hits = lidarr(inst, "/album/lookup?term=" + urllib.parse.quote("lidarr:" + add["mbid"]))
    alb = next((h for h in hits if h.get("foreignAlbumId") == add["mbid"]), None) if isinstance(hits, list) else None
    if not alb:
        raise RuntimeError("Lidarr no longer finds that album on MusicBrainz")
    res = add_album(inst, alb)
    log(f"added to Lidarr{'-FLAC' if inst == 'flac' else ''} for a download: {add['artist']} — {add['title']} (album {res.get('id')})")
    wait_refresh(inst)


def add_album(inst, alb):
    """POST an album from /album/lookup, unmonitored and with no search, under the first root folder."""
    roots = lidarr(inst, "/rootfolder")
    root = roots[0] if isinstance(roots, list) and roots else {"path": "/music"}
    alb["artist"].update({"rootFolderPath": root["path"], "monitored": False,
                          "qualityProfileId": root.get("defaultQualityProfileId") or 1,
                          "metadataProfileId": root.get("defaultMetadataProfileId") or 1,
                          "addOptions": {"monitor": "none", "searchForMissingAlbums": False}})
    alb.update({"monitored": False, "addOptions": {"searchForNewAlbum": False}})
    return lidarr(inst, "/album", "POST", alb)


def flac_wanted(item):
    """The Lidarr-FLAC album a kept MP3 download is, so Soularr can look for it: the one
    Lidarr-FLAC already has by name, else MusicBrainz's match, added to Lidarr-FLAC.
    Returns its id, or raises when neither knows the album."""
    have = lidarr_flac_album(item["artist"], item["title"])
    if have:
        return have["id"]
    tags = download_tags(item["_files"])
    found = lookup_album("flac", {**tags, "artist": item["artist"], "album": item["title"]}, item["name"])
    if not found:
        raise RuntimeError("neither Lidarr-FLAC nor MusicBrainz knows this album, so there is no FLAC to look for: use Keep as is")
    return flac_album(found["mbid"])


def flac_album(mbid):
    """Lidarr-FLAC's album for a MusicBrainz release group, added unmonitored if it hasn't it.
    Its artist is monitored, since Lidarr's missing list (what Soularr reads) leaves out the
    albums of an unmonitored artist; that monitors none of the artist's other albums, and
    stays after Undo, as an added album does."""
    hits = lidarr("flac", "/album/lookup?term=" + urllib.parse.quote("lidarr:" + mbid))
    alb = next((h for h in hits if h.get("foreignAlbumId") == mbid), None) if isinstance(hits, list) else None
    if not alb:
        raise RuntimeError("Lidarr-FLAC no longer finds that album on MusicBrainz")
    if alb.get("id"):                             # already in Lidarr-FLAC, maybe under another name
        album, artist = alb["id"], alb.get("artistId") or (alb.get("artist") or {}).get("id")
    else:
        res = add_album("flac", alb)
        album, artist = res.get("id"), res.get("artistId")
        log(f"added to Lidarr-FLAC: {alb['artist'].get('artistName')} — {alb.get('title')} (album {album})")
        wait_refresh("flac")
    if artist:
        a = lidarr("flac", f"/artist/{artist}")
        if a.get("monitored") is False:
            lidarr("flac", f"/artist/{artist}", "PUT", {**a, "monitored": True})
    return album


def wait_refresh(inst, minutes=3):
    """Adding an artist queues a refresh that fills in its albums and tracks; until it is
    done, the manual-import lookup matches the folder to whatever is there so far."""
    for _ in range(minutes * 30):
        try:
            cmds = lidarr(inst, "/command")
        except Exception:
            return
        if not any(c.get("status") in ("queued", "started") and str(c.get("name", "")).startswith("Refresh")
                   for c in cmds if isinstance(c, dict)):
            return
        time.sleep(2)


def download_release(item, n):
    v = item.get("lidarr") or {}
    options = item.get("releases") or []
    if not v.get("album_id") or not 0 <= n < len(options):
        raise RuntimeError("no such release for this download")
    set_release(v["album_id"], options[n]["release"], inst=item["inst"])
    log(f"download {item['name']}: release now {options[n]['title']} ({options[n]['tracks']} tracks)")


def download_bin(item):
    en = Entry("bin_download", {"id": item["id"], "artist": item["artist"] or item["name"], "title": item["title"]})
    en.d["label"] = f"{item['artist']} — {item['title']}" if item["artist"] else item["name"]
    en.to_bin(item["_dir"])
    save_entry(en.d)
    log(f"download put in the bin: {item['name']}")


def download_keep(item, find=False):
    """Move the folder, as it is, into the library. Undo moves it back. With `find` (an MP3
    folder only), the album is also monitored in Lidarr-FLAC so Soularr looks for a FLAC;
    Undo unmonitors it, though an album added to Lidarr-FLAC for it stays there."""
    if find and item["kind"] != "mp3":
        raise RuntimeError("Keep and find a FLAC is only for an MP3 folder")
    dest = keep_dest(item)
    if not dest:
        raise RuntimeError("Keep as is is only for an MP3 folder, or a FLAC one Lidarr and MusicBrainz can't place")
    if fm.folder_audio([item["_dir"]]) != item["_files"]:
        raise RuntimeError("the folder's files have changed since it was listed: press Check now, then try again")
    if os.path.exists(dest):
        raise RuntimeError(f"already in the library: {item['keep']}")
    album = flac_wanted(item) if find else None   # before anything moves: it can refuse
    en = Entry("keep_download", {"id": item["id"], "artist": item["artist"], "title": item["title"]})
    en.move(item["_dir"], dest)
    en.arrived(item["artist"], item["title"], "keep", dest)   # keep_dest refuses an album with no artist or title
    if album:
        en.ledger("returned", str(album), None)   # or Soularr would pass it over
        if str(album) in load_record(CONF["denylist"], {}):
            en.ledger("denylist", str(album), None)
        en.monitor("flac", album, True)
    save_entry(en.d)
    log(f"download kept as is: {item['name']} -> {dest}" + (f", FLAC wanted (Lidarr-FLAC album {album})" if album else ""))


def download(item_id, action, arg=None):
    with Lock():
        item = find_download(item_id)
        if action == "import" or action == "import-anyway":
            if action.replace("-", "_") not in item["allowed"]:
                raise SystemExit("not available for this download")
            download_import(item, force=action == "import-anyway")
        elif action == "add":
            if "add" not in item["allowed"]:
                raise SystemExit("not available for this download")
            download_add(item)
        elif action == "release":
            download_release(item, int(arg))
        elif action == "bin":
            if "bin" not in item["allowed"]:
                raise SystemExit("not available for this download")
            download_bin(item)
        elif action in ("keep", "keep-find"):
            if action.replace("-", "_") not in item["allowed"]:
                raise SystemExit("not available for this download")
            download_keep(item, find=action == "keep-find")
        else:
            raise SystemExit("unknown download action")
        scan_downloads()
    if action in ("import", "import-anyway") and not os.environ.get("SIFT_NO_REBUILD"):
        check()                                    # so the album shows as Arriving straight away



# ---- artwork Simon supplies ---------------------------------------------------------
# A picture dropped on an album page is written into every one of its files and saved as
# cover.jpg beside them. What was there before (each file's embedded pictures, any cover
# file) goes in the bin with the entry, so Undo puts it back.

UPLOADS = os.path.join(STATE, "uploads")       # the web app saves each dropped picture here
ART_PX = 1500
ART_MAX_PIXELS = 40_000_000   # a 12 MB PNG can hold ~170 million, about 0.5 GB decoded


def art_bytes(path):
    """The picture as JPEG no wider than ART_PX, whatever was dropped. Refuses anything
    Pillow can't read as a JPEG or PNG."""
    from PIL import Image
    import io
    with Image.open(path) as im:
        if im.format not in ("JPEG", "PNG"):
            raise RuntimeError(f"not a JPEG or PNG ({im.format})")
        if im.width * im.height > ART_MAX_PIXELS:       # read from the header, before decoding
            raise RuntimeError(f"too many pixels ({im.width} x {im.height})")
        im = im.convert("RGB")
        im.thumbnail((ART_PX, ART_PX))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=90)
        return out.getvalue(), im.size


def art_files(item):
    """Which files get the picture: a download's, or an album's FLAC side."""
    if item.get("_dir"):
        return item["_files"], [item["_dir"]]
    files = item["_files"]["flac"]
    return files, sorted({os.path.dirname(p) for p in files})


def keep_art(en, path):
    """Copy one file's pictures into the bin, before anything is written, so Undo has them."""
    keep_dir = os.path.join(os.path.dirname(bin_dir(en.d["id"], path)), "art")
    kept = []
    if path.lower().endswith(".flac"):
        pics = [pic.write() for pic in mutagen.flac.FLAC(path).pictures]
    else:
        try:
            frames = mutagen.id3.ID3(path).getall("APIC")
        except mutagen.id3.ID3NoHeaderError:
            frames = []
        pics = [frame.data for frame in frames]
    for k, raw in enumerate(pics):
        kp = os.path.join(keep_dir, f"{os.path.basename(path)}.{k}.pic")
        os.makedirs(keep_dir, exist_ok=True)
        with open(kp, "wb") as out:
            out.write(raw)
        kept.append(kp if path.lower().endswith(".flac") else
                    {"file": kp, "mime": frames[k].mime, "type": int(frames[k].type), "desc": frames[k].desc})
    return kept


def embed_art(path, data, w, h):
    """Replace the pictures in one file. The file keeps its timestamp: that is when it
    arrived, and the Arriving hold counts from it."""
    st = os.stat(path)
    try:
        if path.lower().endswith(".flac"):
            f = mutagen.flac.FLAC(path)
            pic = mutagen.flac.Picture()
            pic.type, pic.mime, pic.width, pic.height, pic.depth, pic.data = 3, "image/jpeg", w, h, 24, data
            f.clear_pictures()
            f.add_picture(pic)
            f.save()
        else:
            try:
                f = mutagen.id3.ID3(path)
            except mutagen.id3.ID3NoHeaderError:
                f = mutagen.id3.ID3()
            f.delall("APIC")
            f.add(mutagen.id3.APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=data))
            f.save(path)
    finally:
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))


def restore_art(o):
    """Undo one file's pictures from what embed_art kept, keeping the timestamp too."""
    path = o["file"]
    st = os.stat(path)
    try:
        restore_art_now(o)
    finally:
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))


def restore_art_now(o):
    path = o["file"]
    if path.lower().endswith(".flac"):
        f = mutagen.flac.FLAC(path)
        f.clear_pictures()
        for kp in o["kept"]:
            pic = mutagen.flac.Picture(open(kp, "rb").read())
            f.add_picture(pic)
        f.save()
    else:
        try:
            f = mutagen.id3.ID3(path)
        except mutagen.id3.ID3NoHeaderError:    # never written, and had no tag to begin with
            if not o["kept"]:
                return
            f = mutagen.id3.ID3()
        f.delall("APIC")
        for k in o["kept"]:
            f.add(mutagen.id3.APIC(encoding=3, mime=k["mime"], type=k["type"], desc=k["desc"], data=open(k["file"], "rb").read()))
        f.save(path)


def set_art(item, upload):
    """Write the dropped picture into the album's files and beside them."""
    real = os.path.realpath(upload)
    if not real.startswith(os.path.realpath(UPLOADS) + "/") or not os.path.isfile(real):
        raise SystemExit("the picture must be one the app saved")
    files, folders = art_files(item)
    if not files:
        raise SystemExit("no files to write the picture into")
    if any(t.get("damaged") for t in (item.get("tracks") or (item.get("flac") or {}).get("tracks") or [])):
        raise SystemExit("Some files are damaged, and nothing is written into damaged files")
    data, (w, h) = art_bytes(real)
    label = f"{item['artist']} — {item['title']}"
    en = Entry("art", {"id": item["id"], "artist": item["artist"], "title": item["title"]})
    try:
        # any cover file already there goes in the bin first, then ours is written
        for d in folders:
            for name in sorted(os.listdir(d)):
                if name.lower().endswith((".jpg", ".jpeg", ".png")):
                    en.to_bin(os.path.join(d, name))
        op = {"op": "embed", "files": [], "pending": True}
        en.d["ops"].append(op)
        en.journal()
        for p in files:
            # recorded before the file is written, so a crash mid-write still leaves Undo
            # the original pictures; restoring an unwritten file changes nothing
            op["files"].append({"file": p, "kept": keep_art(en, p)})
            en.journal()
            embed_art(p, data, w, h)
        del op["pending"]
        for d in folders:
            out = os.path.join(d, "cover.jpg")
            with open(out, "wb") as f:
                f.write(data)
            en.d["ops"].append({"op": "wrote", "file": out, "sha": hashlib.sha256(data).hexdigest()})
            en.journal()
    except Exception as e:
        failed = []
        undo_ops(en.d["ops"], failed)
        if failed:
            en.d["ops"], en.d["interrupted"] = failed, True
            en.d["label"] += " (rollback incomplete: undo to put it back)"
            save_entry(en.d)
        else:
            drop_journal(en.d)
        raise RuntimeError(f"artwork not written: {e}")
    save_entry(en.d)
    for name in os.listdir(COVERS):                # Sift's own thumbnails of it are stale now
        if name.split("-")[0].split(".")[0] == str(item["id"]):
            os.remove(os.path.join(COVERS, name))
    os.remove(real)
    log(f"artwork written into {len(files)} files: {label}")


def art(item_id, upload):
    real = os.path.realpath(upload)
    if not real.startswith(os.path.realpath(UPLOADS) + "/") or not os.path.isfile(real):
        raise SystemExit("the picture must be one the app saved")
    with Lock():
        if ART_BASE <= item_id < DOWNLOAD_BASE:
            set_art(find_art_item(item_id), upload)
            scan_artwork()
        elif item_id >= DOWNLOAD_BASE and item_id < HEALTH_BASE:
            item = find_download(item_id)
            set_art(item, upload)
            scan_downloads()
        else:
            item = find_item(item_id)
            set_art(item, upload)
            refresh_queue()


def art_many(pairs):
    """Pictures for several Missing artwork albums, as one job: each its own bin entry, so each
    undoes on its own. One that fails is skipped and named; the rest go ahead. Lines starting
    "done [id]" and "skipped [id]" let the app follow along, as an approval does."""
    for _, upload in pairs:
        real = os.path.realpath(upload)
        if not real.startswith(os.path.realpath(UPLOADS) + "/") or not os.path.isfile(real):
            raise SystemExit("the picture must be one the app saved")
    done = 0
    with Lock():
        for item_id, upload in pairs:
            print(f"working [{item_id}]", flush=True)
            try:
                set_art(find_art_item(item_id), upload)
                done += 1
                print(f"done [{item_id}]", flush=True)
            except (RuntimeError, SystemExit, OSError) as e:
                print(f"skipped [{item_id}]: {e}", flush=True)
        scan_artwork()
    log(f"artwork written for {done} of {len(pairs)} albums")
    if not done:
        raise SystemExit("nothing was written")


# ---- library albums with no artwork ---------------------------------------------------
# Albums in the FLAC library with no picture at all: no image in their folders and none
# embedded in any file. They are listed in artwork.json for the Missing artwork tab, where a
# picture found online (the web app's lib/artwork.js) or dropped on the page is written in by
# set_art(), recorded in the bin like any artwork. Each album's answer is kept against its
# files' sig, so only albums whose files changed are read again.

ART_BASE = 600_000_000     # below the download, health and duplicate ranges, stable per folder
ARTWORK = os.path.join(STATE, "artwork.json")
PICTURES = (".jpg", ".jpeg", ".png")


def art_id(path):
    return ART_BASE + zlib.crc32(path.encode()) % 100_000_000


def file_facts(files):
    """Whether any file holds a picture, and the MusicBrainz ids and year the first one's tags give."""
    found, facts = False, {}
    for k, p in enumerate(files):
        try:
            m = mutagen.File(p)
        except Exception:
            continue
        if m is None or m.tags is None:
            continue
        if getattr(m, "pictures", None) or any(str(key).startswith("APIC") for key in m.tags.keys()):
            found = True
        if k == 0 and isinstance(m, mutagen.flac.FLAC):
            tag = lambda name: (m.tags.get(name) or [""])[0].strip()
            facts = {"release": tag("musicbrainz_albumid"), "rg": tag("musicbrainz_releasegroupid"),
                     "year": (tag("date") or tag("originaldate"))[:4]}
        if found:
            break
    return found, {k: v for k, v in facts.items() if v}


def lidarr_flac_ids(album_id):
    """The release group and the monitored release of a Lidarr-FLAC album, from its database."""
    try:
        db = sqlite3.connect(CONF["flac_db"], uri=True)
        row = db.execute("""select a.ForeignAlbumId, (select r.ForeignReleaseId from AlbumReleases r
                            where r.AlbumId = a.Id and r.Monitored = 1 limit 1) from Albums a where a.Id = ?""",
                         (album_id,)).fetchone()
    except Exception:
        return {}
    return {k: v for k, v in zip(("rg", "release"), row or ()) if v}


def scan_artwork():
    """List the FLAC library's albums with no picture anywhere, into artwork.json. Nothing changes."""
    require_mounted(mount_of(CONF["flac_dest"]))
    old = fm.load_json(ARTWORK, {})
    known = old.get("albums", {})
    first = {str(i["id"]): i.get("first_seen") for i in old.get("items", [])}
    h = fm.load_json(HEALTH, {}).get("albums", {})
    moved = {v.get("dest"): k for k, v in fm.load_json(CONF["migrated"], {}).items() if v.get("dest")}
    albums, items = {}, []
    for artist, title, path in album_folders(CONF["flac_dest"]):
        try:
            files = [p for p in fm.folder_audio([path]) if p.lower().endswith((".flac", ".mp3"))]
            if not files:
                continue
            dirs = sorted({os.path.dirname(p) for p in files} | {path})
            if any(n.lower().endswith(PICTURES) for d in dirs for n in os.listdir(d)):
                continue
            sig = folder_sig(files)
            rec = known.get(path)
            if not rec or rec.get("sig") != sig:
                art, facts = file_facts(files)
                rec = {"sig": sig, "art": art, **facts}
                if not art and not rec.get("rg") and moved.get(path):
                    rec.update({k: v for k, v in lidarr_flac_ids(int(moved[path])).items() if not rec.get(k)})
        except OSError as e:                      # moved or binned while we looked
            log(f"artwork: skipped {path}: {e}")
            continue
        albums[path] = rec
        if rec["art"] or (h.get(path) or {}).get("damaged"):
            continue                              # damaged files never get a picture written in
        iid = art_id(path)
        items.append({"id": iid, "artist": artist, "title": re.sub(r"\s*\(\d{4}\)$", "", title) or title,
                      "folder": title, "year": rec.get("year") or (re.findall(r"\((\d{4})\)$", title) or [""])[0],
                      "n": len(files), "rg": rec.get("rg"), "release": rec.get("release"),
                      "first_seen": first.get(str(iid)) or now(), "_dir": path})
    if known and not albums and not items:
        raise RuntimeError(f"refusing: {CONF['flac_dest']} has no albums in it")
    fm.save_json(ARTWORK, {"checked": now(), "items": items, "albums": albums})
    return items


def find_art_item(item_id):
    """A Missing artwork album, in the shape set_art() takes: its FLAC side is its files."""
    items = [i for i in fm.load_json(ARTWORK, {}).get("items", []) if i["id"] == item_id]
    if len(items) > 1:                                    # two folders hashed alike
        raise SystemExit(f"Sift can't tell two albums apart, so it won't write to either (id {item_id})")
    if not items:
        raise SystemExit(f"album {item_id} is not in Missing artwork; press Check now")
    i = items[0]
    if not os.path.isdir(i["_dir"]):
        raise SystemExit("that album's folder is gone; press Check now")
    if (fm.load_json(HEALTH, {}).get("albums", {}).get(i["_dir"]) or {}).get("damaged"):
        raise SystemExit("Some files are damaged, and nothing is written into damaged files")
    files = [p for p in fm.folder_audio([i["_dir"]]) if p.lower().endswith((".flac", ".mp3"))]
    return {"id": i["id"], "artist": i["artist"], "title": i["folder"], "_files": {"flac": files}}



def sleeve_file(folder, artist, title, date):
    """File one of Sleeve's Send to Soulseek downloads, which Sleeve has already matched to the
    record and vetted: into the FLAC or MP3 library as Artist/Album (library_name()), as one bin entry, so
    Undo puts the folder back in the downloads. Only a folder Sleeve has claimed, directly in
    the downloads folder, is accepted. Prints {"dest": ...} or {"error": ...}."""
    folder = os.path.realpath(folder)
    name = os.path.basename(folder)
    try:
        if os.path.dirname(folder) != os.path.realpath(CONF["downloads_dir"]) or name not in sleeve_claims():
            raise RuntimeError("not a download Sleeve has claimed")
        files = fm.folder_audio([folder])
        if not files:
            raise RuntimeError("no audio in it")
        flac = all(f.lower().endswith(".flac") for f in files)
        root = CONF["flac_dest"] if flac else CONF["mp3_root"]
        if CONF.get("check_mounts", True) and not os.path.ismount(os.path.dirname(root)):
            raise RuntimeError(f"{os.path.dirname(root)} isn't mounted")
        dest = library_name(root, artist, title, date)
        if not dest:
            raise RuntimeError("no artist or album to name it by")
        with Lock():
            if os.path.exists(dest):
                raise RuntimeError(f"{dest} is already there, so nothing was overwritten")
            en = Entry("sleeve_file", {"id": download_id(name), "artist": artist, "title": title})
            en.move(folder, dest)
            save_entry(en.d)
        log(f"filed for Sleeve: {name} -> {dest}")
        print(json.dumps({"dest": dest}))
    except (RuntimeError, OSError) as e:
        print(json.dumps({"error": str(e)}))


def vet(folder):
    """The quality checks for one folder, read-only, as JSON on stdout: FLAC files that don't
    decode whole, and how many stop short of SUSPECT_HZ, judged as suspect() and health() judge.
    Sleeve runs this on a Send to Soulseek download before filing it, so the two apps share
    one set of rules."""
    files = fm.folder_audio([folder])
    flacs = [p for p in files if p.lower().endswith(".flac")]
    broken = fm.flac_damaged(flacs) if flacs else []
    with ThreadPoolExecutor(3) as ex:
        measured = list(ex.map(measure, flacs))
    fm.save_cache()
    cuts = [e["cutoff"] for e in measured if e.get("cutoff")]
    low = sorted(e["cutoff"] for e in measured if stops_short(e))
    print(json.dumps({"tracks": len(files), "flac": len(flacs),
                      "damaged": [os.path.basename(b if isinstance(b, str) else b[0]) for b in broken],
                      "low": len(low), "of": len(cuts), "hz": low[len(low) // 2] if low else None,
                      "suspect": bool(cuts) and len(low) * 2 > len(cuts)}))


def main():
    os.makedirs(STATE, exist_ok=True)
    a = sys.argv[1:]
    try:
        if a == ["check"]:
            check()
        elif len(a) == 5 and a[0] == "sleeve-file" and os.path.isdir(a[1]):
            sleeve_file(*a[1:])
        elif len(a) == 2 and a[0] == "vet" and os.path.isdir(a[1]):
            vet(a[1])
        elif len(a) == 3 and a[0] == "resolve":
            resolve(int(a[1]), a[2])
        elif len(a) == 4 and a[0] == "resolve" and (a[3].isdigit() or re.fullmatch(MBID, a[3])):
            resolve(int(a[1]), a[2], int(a[3]) if a[3].isdigit() else a[3])
        elif len(a) == 3 and a[0] == "resolve-many" and a[1] in DECISIONS \
                and re.fullmatch(r"\d+(,\d+)*", a[2]):
            done, items = resolve_many(a[1], {int(x) for x in a[2].split(",")})
            log(f"{a[1]} for {len(done)} of {len(items)} albums")
        elif len(a) == 2 and a[0] == "health" and a[1].isdigit():
            health(int(a[1]))
        elif len(a) == 2 and a[0] == "apply-staged" \
                and re.fullmatch(rf"\d+:[a-z0-9_]+(:(\d+|{MBID}))?(,\d+:[a-z0-9_]+(:(\d+|{MBID}))?)*", a[1]):
            spec = []
            for part in a[1].split(","):
                bits = part.split(":")
                if bits[1] not in STAGEABLE:
                    sys.exit(f"{bits[1]} can't be staged")
                spec.append((int(bits[0]), bits[1], None if len(bits) < 3 else int(bits[2]) if bits[2].isdigit() else bits[2]))
            if not apply_staged(spec):
                sys.exit("nothing was done")
        elif len(a) == 2 and a[0] == "undo":
            undo(a[1])
        elif a == ["empty-bin"]:
            empty_bin()
        elif len(a) == 2 and a[0] == "empty-bin" and a[1].isdigit() and int(a[1]) > 0:
            empty_bin(int(a[1]))
        elif len(a) == 2 and a[0] == "block-user":
            track_tool(int(a[1]), "block-user", [])
        elif len(a) >= 3 and a[0] in ("pair", "unpair", "one-album", "bin-track", "reorder", "block-user"):
            track_tool(int(a[1]), a[0], a[2:])
        elif len(a) == 3 and a[0] == "adopt":
            adopt(a[1], a[2])
        elif len(a) == 2 and a[0] == "want-search" and a[1].strip():
            want_search(a[1].strip())
        elif len(a) == 3 and a[0] == "want-add" and a[1].isdigit() and a[2].isdigit():
            want_add(int(a[1]), int(a[2]))
        elif len(a) == 2 and a[0] == "want-clear" and a[1].isdigit():
            want_clear(int(a[1]))
        elif len(a) == 2 and a[0] == "want-retry" and a[1].isdigit():
            want_retry(int(a[1]))
        elif len(a) == 2 and a[0] == "unwant" and a[1].isdigit():
            unwant(int(a[1]))
        elif a == ["downloads"]:
            scan_downloads()
        elif len(a) == 3 and a[0] == "art" and a[1].isdigit():
            art(int(a[1]), a[2])
        elif len(a) >= 3 and len(a) % 2 == 1 and a[0] == "art-many" and all(x.isdigit() for x in a[1::2]):
            art_many([(int(x), f) for x, f in zip(a[1::2], a[2::2])])
        elif a == ["artwork"]:
            print(f"{len(scan_artwork())} albums with no artwork")
        elif len(a) == 3 and a[0] == "fetch-cover" and a[1] in ("flac", "mp3") and a[2].isdigit():
            print(fetch_cover_cli(a[1], int(a[2])) or "no cover found, or the folder already has one")
        elif len(a) in (3, 4) and a[0] == "download" and a[1].isdigit() \
                and a[2] in ("import", "import-anyway", "add", "release", "keep", "keep-find", "bin") \
                and (len(a) == 3) == (a[2] != "release") and (len(a) == 3 or a[3].isdigit()):
            download(int(a[1]), a[2], a[3] if len(a) == 4 else None)
        elif a[:1] == ["strip-id3"]:
            strip_id3(a[1:] or None)
        else:
            sys.exit(__doc__)
    except RuntimeError as e:
        sys.exit(str(e))
    finally:
        if ARRIVED:
            try:
                with Lock():
                    scan_artwork()
            except Exception as e:
                log(f"WARNING: albums missing artwork not listed ({e})")


if __name__ == "__main__":
    main()
