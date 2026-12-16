"""added.json: the permanent list of albums Simon added himself, for the Recently added page.

Kept apart from flac-migrated.json (the migration's ledger, which soularr_dupes reads) and
from bin.json (whose records go when the bin is emptied). Nothing here is pruned except a hand
entry whose folder holds no FLAC (drop_flacless).

Each entry: id (16 hex characters, given once when it arrives and never changed), artist,
title, date (ISO, when it arrived), how (one of HOW), mbid (or None), and _dest, the album's
folder in the library. Keys starting with "_" never leave the server.
An album is listed once: a second add with the same folder or MusicBrainz id is ignored.
"""
import fcntl, hashlib, json, os, re, secrets, subprocess
from contextlib import contextmanager
from datetime import datetime

STATE = os.environ.get("SIFT_STATE", os.path.expanduser("~/.local/state/sift"))
ADDED = os.path.join(STATE, "added.json")
# add: Add an album · import: Downloads → Import · keep: Keep as is · queue: kept from the
# review queue with no MP3 before · hand: copied in outside Sift · ledger: backfilled
HOW = {"add", "import", "keep", "queue", "hand", "ledger"}
# folders made before this are the library from before Sift, not arrivals (Simon, 13 Dec)
SINCE = "2026-09-16"


def load(path=ADDED):
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return []                                   # a bad file raises: never overwrite the list


def newest(path=ADDED):
    return sorted(load(path), key=lambda e: e["date"], reverse=True)


def legacy_id(e):
    """The id an entry from before stored ids had: the server's old hash of the arrival, so links
    already on a page keep working once it is written in. Must match addedId in server.js."""
    key = json.dumps(["added", e["_dest"], e["date"], e["artist"], e["title"]], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha1(key.encode()).hexdigest()[:16]


def _new_id(entries):
    taken = {x["id"] for x in entries}
    while (i := secrets.token_hex(8)) in taken:
        pass
    return i


@contextmanager
def _locked(path):
    with open(path + ".lock", "w") as lk:           # the web app, the nightly scan and backfill may overlap
        fcntl.flock(lk, fcntl.LOCK_EX)
        entries = load(path)
        old = [x for x in entries if "id" not in x]
        for x in old:                               # written in once, at the first change after stored ids came in
            x["id"] = legacy_id(x)
        if old:
            _save(path, entries)
        yield entries


def write_ids(path=ADDED):
    """Write in the ids of entries from before stored ids, once, when the server starts after the
    change is deployed, so they no longer hang on the server's fallback hash. Returns how many."""
    if not os.path.exists(path):
        return 0
    n = sum("id" not in x for x in load(path))
    if n:
        with _locked(path):
            pass
    return n


def _save(path, entries):
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w") as f:
        json.dump(entries, f, indent=1, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _entry(artist, title, how, dest, date=None, mbid=None):
    if how not in HOW:
        raise ValueError(f"unknown way in: {how}")
    if not (artist and title and dest):
        raise ValueError("an added album needs artist, title and folder")
    return {"artist": artist, "title": title, "date": date or datetime.now().isoformat(timespec="seconds"),
            "how": how, "mbid": mbid or None, "_dest": os.path.normpath(dest)}


def _known(entries, e):
    return any(x["_dest"] == e["_dest"] or (e["mbid"] and x["mbid"] == e["mbid"]) for x in entries)


def _add_many(albums, path):
    new = [_entry(**a) for a in albums]             # all checked before anything is written
    with _locked(path) as entries:
        ids = []
        for e in new:
            if not _known(entries, e):
                entries.append({"id": _new_id(entries), **e})
                ids.append(entries[-1]["id"])
        if ids:
            _save(path, entries)
    return ids


def add_many(albums, path=ADDED):
    """albums: dicts of _entry's arguments. Returns how many were new; one write for all."""
    return len(_add_many(albums, path))


def add(artist, title, how, dest, date=None, mbid=None, path=ADDED):
    """Record one arrival. Its new id, or None if it was already listed."""
    ids = _add_many([dict(artist=artist, title=title, how=how, dest=dest, date=date, mbid=mbid)], path)
    return ids[0] if ids else None


def remove(dest, path=ADDED, id=None):
    """Undo of an arrival (Keep as is moved back): the entry with that id, or for an Undo
    recorded before ids were stored, the one in that folder. True if it was listed."""
    dest = os.path.normpath(dest)
    with _locked(path) as entries:
        kept = [x for x in entries if (x["id"] != id if id else x["_dest"] != dest)]
        if len(kept) < len(entries):
            _save(path, kept)
    return len(kept) < len(entries)


def from_ledger(ledger):
    """flac-migrated.json's new albums (no mp3_dirs: not an upgrade), dated when they moved in.
    One with no done date was cut off before it finished, so it isn't an arrival yet."""
    return [dict(artist=r["artist"], title=r["title"], how="ledger", dest=r["dest"], date=r["done"], mbid=r.get("mbid"))
            for r in ledger.values() if not r.get("mp3_dirs") and r.get("done")]


def backfill(ledger_path, path=ADDED, dry=False):
    """Add the ledger's new albums to added.json. Safe to run again: listed albums are skipped.
    Returns (new, total); a dry run writes nothing."""
    with open(ledger_path) as f:
        albums = from_ledger(json.load(f))
    if not dry:
        return add_many(albums, path), len(albums)
    seen = load(path)
    for e in map(lambda a: _entry(**a), albums):
        if not _known(seen, e):
            seen.append(e)
    return len(seen) - len(load(path)), len(albums)


def from_bin(entries):
    """Keep as is decisions still in bin.json, dated when made: those from before Keep as is
    recorded its arrival here. One whose folder has since left the library is skipped."""
    out = []
    for e in entries:
        if e.get("decision") != "keep_download":
            continue
        to = next((o["to"] for o in e.get("ops", []) if o["op"] == "move"), None)
        # an interrupted one's label carries sift.py recover()'s note: not part of the title
        artist, _, title = e.get("label", "").removesuffix(" (interrupted: undo to put it back)").partition(" — ")
        if to and os.path.isdir(to) and title:
            out.append(dict(artist=artist, title=title, how="keep", dest=to, date=e["at"]))
    return out


def link_undo(bin_entries, path=ADDED):
    """Give each Keep as is record with no added step (from before Keep as is listed itself)
    one for its listed folder, so Undo takes it off Recently added too. Changes bin_entries
    in place; returns how many it linked, so the caller knows to save bin.json."""
    ids = {e["_dest"]: e["id"] for e in load(path) if e.get("id")}
    n = 0
    for e in bin_entries:
        ops = e.get("ops", [])
        if e.get("decision") != "keep_download" or any(o["op"] == "added" for o in ops):
            continue
        to = next((o["to"] for o in ops if o["op"] == "move"), None)
        if to and os.path.normpath(to) in ids:
            ops.append({"op": "added", "dest": to, "id": ids[os.path.normpath(to)]})
            n += 1
    return n


def born(paths):
    """path -> when the folder was made (ext4 keeps it; Python 3.12's os.stat can't read it),
    else when it last changed. Not mtime first: Sift's artwork writes bump it."""
    if not paths:
        return {}
    r = subprocess.run(["stat", "--printf", "%W %n\\0", "--", *paths], capture_output=True, text=True)
    out = {}
    for line in filter(None, r.stdout.split("\0")):
        t, _, p = line.partition(" ")
        out[p] = int(t) or os.stat(p).st_mtime     # 0: the filesystem doesn't know
    return out


def has_flac(path):
    """A .flac anywhere under path (disc subfolders too), not counting macOS ._ files."""
    return any(f.lower().endswith(".flac") and not f.startswith("._") for _, _, fs in os.walk(path) for f in fs)


def from_folders(folders, ledger, since=None):
    """Album folders (artist, folder name, path) copied into the library outside Sift: not a
    ledger entry, holding a FLAC and made on or after since. Named by the folders, less a
    trailing (YYYY). Empty or FLAC-less folders stay off until a FLAC arrives in them."""
    moved = {os.path.normpath(r["dest"]) for r in ledger.values() if r.get("dest")}
    rest = [(a, d, os.path.normpath(p)) for a, d, p in folders
            if os.path.normpath(p) not in moved and has_flac(p)]
    when, cut = born([p for *_, p in rest]), datetime.fromisoformat(since or SINCE).timestamp()
    return [dict(artist=a, title=re.sub(r"\s*\(\d{4}\)$", "", d) or d, how="hand", dest=p,
                 date=datetime.fromtimestamp(when[p]).isoformat(timespec="seconds"))
            for a, d, p in rest if when.get(p, 0) >= cut]


def drop_flacless(path=ADDED):
    """Take off hand-copied entries whose folder is there but holds no FLAC: listed before the
    catch-up checked for one (#88), or emptied since. A folder that is gone is left listed, so an
    unmounted library can't empty the list. Returns how many went."""
    with _locked(path) as entries:
        kept = [x for x in entries if not (x["how"] == "hand" and os.path.isdir(x["_dest"]) and not has_flac(x["_dest"]))]
        if len(kept) < len(entries):
            _save(path, kept)
    return len(entries) - len(kept)


def catch_up(folders, ledger, bin_entries, path=ADDED, since=None):
    """The nightly catch-up of arrivals Sift didn't record as they happened: the ledger's new
    albums, Keep as is records in bin.json, then hand-copied folders. Returns how many were new.
    Keep as is goes before the folders, so its own folder is listed as keep, not hand."""
    return add_many([*from_ledger(ledger), *from_bin(bin_entries), *from_folders(folders, ledger, since)], path)


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="backfill: add flac-migrated.json's new albums (not upgrades) to added.json. "
                                "ids: write in the ids of entries from before stored ids (the server runs it at start).")
    p.add_argument("cmd", choices=["backfill", "ids"])
    p.add_argument("--dry-run", action="store_true", help="count what would be added, write nothing")
    p.add_argument("--ledger", help="flac-migrated.json (default: flac_migrate.MIGRATED)")
    p.add_argument("--to", default=ADDED, help="added.json to write")
    a = p.parse_args()
    if a.cmd == "ids":
        n = write_ids(a.to)
        if n:
            print(f"wrote in ids for {n} older entries in {a.to}")
        raise SystemExit
    if not a.ledger:
        import flac_migrate
        a.ledger = flac_migrate.MIGRATED
    new, total = backfill(a.ledger, a.to, a.dry_run)
    print(f"{total} new albums in the ledger, {new} {'would be added' if a.dry_run else 'added'} to {a.to}")
