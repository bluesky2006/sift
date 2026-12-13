"""added.json: the permanent list of albums Simon added himself, for the Recently added page.

Kept apart from flac-migrated.json (the migration's ledger, which soularr_dupes reads) and
from bin.json (whose records go when the bin is emptied). Nothing here is ever pruned.

Each entry: artist, title, date (ISO, when it arrived), how (one of HOW), mbid (or None),
and _dest, the album's folder in the library. Keys starting with "_" never leave the server.
An album is listed once: a second add with the same folder or MusicBrainz id is ignored.
"""
import fcntl, json, os
from contextlib import contextmanager
from datetime import datetime

STATE = os.environ.get("SIFT_STATE", os.path.expanduser("~/.local/state/sift"))
ADDED = os.path.join(STATE, "added.json")
# add: Add an album · import: Downloads → Import · keep: Keep as is · queue: kept from the
# review queue with no MP3 before · hand: copied in outside Sift · ledger: backfilled
HOW = {"add", "import", "keep", "queue", "hand", "ledger"}


def load(path=ADDED):
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return []                                   # a bad file raises: never overwrite the list


def newest(path=ADDED):
    return sorted(load(path), key=lambda e: e["date"], reverse=True)


@contextmanager
def _locked(path):
    with open(path + ".lock", "w") as lk:           # the web app, the nightly scan and backfill may overlap
        fcntl.flock(lk, fcntl.LOCK_EX)
        yield load(path)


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


def add_many(albums, path=ADDED):
    """albums: dicts of _entry's arguments. Returns how many were new; one write for all."""
    new = [_entry(**a) for a in albums]             # all checked before anything is written
    with _locked(path) as entries:
        n = 0
        for e in new:
            if not _known(entries, e):
                entries.append(e)
                n += 1
        if n:
            _save(path, entries)
    return n


def add(artist, title, how, dest, date=None, mbid=None, path=ADDED):
    """Record one arrival. True if it was new."""
    return add_many([dict(artist=artist, title=title, how=how, dest=dest, date=date, mbid=mbid)], path) == 1


def remove(dest, path=ADDED):
    """Undo of an arrival (Keep as is moved back). True if it was listed."""
    dest = os.path.normpath(dest)
    with _locked(path) as entries:
        kept = [x for x in entries if x["_dest"] != dest]
        if len(kept) < len(entries):
            _save(path, kept)
    return len(kept) < len(entries)


def from_ledger(ledger):
    """flac-migrated.json's new albums (no mp3_dirs: not an upgrade), dated when they moved in."""
    return [dict(artist=r["artist"], title=r["title"], how="ledger", dest=r["dest"], date=r["done"], mbid=r.get("mbid"))
            for r in ledger.values() if not r.get("mp3_dirs")]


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


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="Backfill added.json from flac-migrated.json (new albums only, not upgrades).")
    p.add_argument("cmd", choices=["backfill"])
    p.add_argument("--dry-run", action="store_true", help="count what would be added, write nothing")
    p.add_argument("--ledger", help="flac-migrated.json (default: flac_migrate.MIGRATED)")
    p.add_argument("--to", default=ADDED, help="added.json to write")
    a = p.parse_args()
    if not a.ledger:
        import flac_migrate
        a.ledger = flac_migrate.MIGRATED
    new, total = backfill(a.ledger, a.to, a.dry_run)
    print(f"{total} new albums in the ledger, {new} {'would be added' if a.dry_run else 'added'} to {a.to}")
