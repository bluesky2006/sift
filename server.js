'use strict';
// Sift — review queue for Soularr's FLACs. See README.md and ~/notes/sift-review-plan.md.
//
// The browser only ever sends an album id or a bin entry id, plus a decision name from a
// fixed list. Paths come from queue.json and bin.json, which bin/sift.py writes, and every
// file operation is bin/sift.py run with a fixed argv. Nothing here moves or deletes a file.

const http = require('http');
const { spawn, execFile } = require('child_process');
const crypto = require('crypto');
const { pipeline } = require('stream');
const fs = require('fs');
const fsp = require('fs/promises');
const path = require('path');

const auth = require('./lib/auth');
const { Artwork } = require('./lib/artwork');
const { Roon, playAdded, plain } = require('./lib/roon');

const PORT = Number(process.env.PORT || 8305);
// Loopback plus the tailnet address, never 0.0.0.0, same as Switchboard.
const HOSTS = (process.env.HOSTS || '127.0.0.1').split(',').map((h) => h.trim()).filter(Boolean);
if (HOSTS.some((h) => ['', '0.0.0.0', '::'].includes(h.trim()))) throw new Error('refusing to bind every interface; list addresses in HOSTS');
const PUBLIC = path.join(__dirname, 'public');
const STATE = process.env.SIFT_STATE || path.join(process.env.HOME, '.local/state/sift');
const ENGINE = path.join(__dirname, 'bin', 'sift.py');
const PYTHON = process.env.SIFT_PYTHON || '/usr/bin/python3';

// Audio is only ever served from these, whatever queue.json says.
const AUDIO_ROOTS = (process.env.SIFT_AUDIO_ROOTS
  || '/mnt/roon-data/music-flac,/mnt/roon-music/MP3,/mnt/roon-music/FLAC-damaged,/mnt/roon-music/FLAC,/DATA/AppData/slskd/downloads').split(',');
const FFMPEG = process.env.SIFT_FFMPEG || 'ffmpeg';

const DECISIONS = new Set(['keep_flac', 'keep_mp3', 'refetch', 'watch_on', 'watch_off', 'bin_album', 'dismiss']);
// what can be done with a hand-made Soulseek download; the engine checks each against the folder again
const DOWNLOAD_ACTIONS = new Set(['import', 'import_anyway', 'add', 'release', 'keep', 'keep_find', 'bin']);
const MANY = new Set(['keep_flac', 'keep_mp3', 'refetch']);

// ---- helpers ---------------------------------------------------------------

function headers(extra = {}) {
  return {
    'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'no-referrer',
    'Content-Security-Policy':
      "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self'; media-src 'self'; "
      + "connect-src 'self'; manifest-src 'self'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'",
    ...extra,
  };
}

function send(res, status, body, extra = {}) {
  const buf = Buffer.isBuffer(body) ? body : Buffer.from(body);
  res.writeHead(status, headers({ 'Content-Length': buf.length, ...extra }));
  res.end(buf);
}
// Covers, spectrograms and audio sit at addresses that name an album and a track number, and
// what is behind one changes (a re-fetched copy keeps the album's id; reordering or binning a
// track moves the rest up). So the browser keeps them but asks each time, and the answer is a
// "not modified" while the file's inode, size and time are the same.
const REVALIDATE = 'private, no-cache';
const etagOf = (st) => `"${st.ino.toString(36)}-${st.size.toString(36)}-${Math.floor(st.mtimeMs).toString(36)}"`;
function notModified(req, res, etag) {
  if (req.headers['if-none-match'] !== etag) return false;
  res.writeHead(304, headers({ ETag: etag, 'Cache-Control': REVALIDATE }));
  res.end();
  return true;
}
// the engine is told a release by its MBID (from queue.json, never the browser), so a check
// that reorders the list between choosing and running can't make it a different release
const MBID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const releaseArg = (item, idx) => {
  const r = ((item && item.releases) || [])[idx];
  return r && MBID.test(r.release) ? r.release : String(idx);
};
const json = (res, status, obj, extra = {}) =>
  send(res, status, JSON.stringify(obj), { 'Content-Type': 'application/json; charset=utf-8', ...extra });

const cookie = (value) =>
  `${auth.COOKIE}=${encodeURIComponent(value)}; HttpOnly; SameSite=Strict; Path=/; Max-Age=${auth.SESSION_DAYS * 86400}`;

class BadBody extends Error {}
// a dropped picture: raw bytes, only ever from our own page, kept under STATE/uploads
const ART_TYPES = { 'image/jpeg': 'jpg', 'image/png': 'png' };
const ART_LIMIT = 12 * 1024 * 1024;
async function readRaw(req, limit) {
  const chunks = [];
  let size = 0;
  for await (const c of req) {
    size += c.length;
    if (size > limit) throw new BadBody('The picture is too large: 12 MB at most.');
    chunks.push(c);
  }
  return Buffer.concat(chunks);
}
async function readBody(req, limit = 16 * 1024) {
  const chunks = [];
  let size = 0;
  for await (const c of req) {
    size += c.length;
    if (size > limit) throw new BadBody('body too large');
    chunks.push(c);
  }
  if (!size) return {};
  try { return JSON.parse(Buffer.concat(chunks).toString('utf8')); } catch { throw new BadBody('body is not valid JSON'); }
}

function audit(event) {
  const line = JSON.stringify({ at: new Date().toISOString(), ...event }) + '\n';
  fsp.appendFile(path.join(STATE, 'audit.log'), line).catch(() => {});
}

// artwork found online for library albums that have none (lib/artwork.js)
const artwork = new Artwork({ state: STATE, audit });
// Sift's own Roon extension, to play a Recently added album (SIFT_NO_ROON=1: never connects)
const roon = new Roon({ state: STATE, log: audit });
// after each check, albums not yet searched are searched in the background (SIFT_ARTWORK_AUTO=0: never)
async function autoFindArtwork() {
  try {
    const w = await readState('artwork.json', null);
    if (w && await artwork.autoFind(w, await artKeys(w))) audit({ event: 'artwork-find-auto' });
  } catch (e) { audit({ event: 'artwork-find-auto', error: e.message }); }
}
if (process.env.SIFT_ARTWORK_AUTO !== '0') {
  setTimeout(autoFindArtwork, 30e3).unref();
  setInterval(autoFindArtwork, 5 * 60e3).unref();
}
// What can be searched for artwork online, by key: a Missing artwork album by its id, an
// album in the review queue as q<id>, a download as d<id>. The same albums Set artwork takes
const ART_KEY = /^([qd]?)(\d+)$/;
const artKey = (v) => (Number.isInteger(v) ? String(v) : typeof v === 'string' && ART_KEY.test(v) ? v : null);
async function artFor(key) {
  const m = ART_KEY.exec(key || '');
  if (!m) return null;
  const id = Number(m[2]);
  if (!m[1]) {
    const a = (await readState('artwork.json', { items: [] })).items.find((i) => i.id === id);
    return a && { ...a, key, kind: 'artwork' };
  }
  if (m[1] === 'q') {
    const i = (await readState('queue.json', { items: [] })).items.find((x) => x.id === id && x.flac && x.flac.tracks.length);
    if (!i || i.flac.tracks.some((t) => t.damaged)) return null;
    const det = i.flac.details || {};
    return { key, kind: 'album', id, artist: i.artist, title: i.title, n: i.flac.tracks.length, cover: !!i.cover,
      year: (det.original || det.date || '').slice(0, 4), release: det.release, rg: det.release_group || (i._do && i._do.mbid) };
  }
  const i = (await readState('downloads.json', { items: [] })).items.find((x) => x.id === id && !x.busy && !x.damaged && x.tracks.length);
  const rel = i && (i.releases || []).find((r) => r.selected);
  return i && { key, kind: 'download', id, artist: i.artist || i.name, title: i.title, n: i.tracks.length, cover: !!i.cover,
    year: i.date, release: rel && rel.release, rg: i.add && i.add.mbid };
}
// every key that can still be searched, so pruning keeps their searches
async function artKeys(w) {
  const q = await readState('queue.json', { items: [] });
  const d = await readState('downloads.json', { items: [] });
  return new Set([...w.items.map((i) => String(i.id)), ...q.items.map((i) => `q${i.id}`), ...d.items.map((i) => `d${i.id}`)]);
}
// the Missing artwork list, as the engine last wrote it, with what each album's search found
async function artworkList() {
  const w = await readState('artwork.json', { items: [] });
  const f = await artwork.read().catch(() => ({ albums: {} }));
  return { checked: w.checked || null, items: w.items.map((i) => {
    const s = f.albums[i.id] || {};
    return { id: i.id, artist: i.artist, title: i.title, year: i.year, n: i.n, first_seen: i.first_seen,
      found: s.found ? { state: s.state, pick: s.pick, count: (s.cands || []).length, small: s.small || 0 } : null };
  }) };
}

const MIME = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8', '.svg': 'image/svg+xml', '.png': 'image/png',
  '.webmanifest': 'application/manifest+json', '.woff2': 'font/woff2',
};
const STATIC = new Set(['/app.js', '/style.css', '/login.js', '/icon.svg', '/chevron.svg', '/chevron-dark.svg', '/apple-touch-icon.png',
  '/icon-192.png', '/icon-512.png', '/site.webmanifest',
  // self-hosted, so no font host is ever asked (the CSP allows fonts from here only)
  '/fonts/public-sans-latin.woff2', '/fonts/public-sans-latin-ext.woff2', '/fonts/jetbrains-mono-latin.woff2', '/fonts/jetbrains-mono-latin-ext.woff2']);

// a 1x1 transparent GIF for "no cover": the page swaps it for its empty square (a 404 would log an error)
const noCover = (res) => send(res, 200, Buffer.from('R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7', 'base64'),
  { 'Content-Type': 'image/gif', 'Cache-Control': 'private, max-age=86400' });

// A release group's cover from the Cover Art Archive, fetched on first view and kept by MusicBrainz id;
// an empty file remembers there is none. `fallback` answers when there is none to be had.
// shortcut: covers/s-*.jpg are never pruned (~20 KB each); prune if it grows
async function caaCover(res, mbid, fallback = () => noCover(res)) {
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(mbid || '')) return fallback();
  const file = path.join(STATE, 'covers', `s-${mbid}.jpg`);
  let data = await fsp.readFile(file).catch(() => null);
  if (!data) {
    const r = await fetch(`https://coverartarchive.org/release-group/${mbid}/front-250`,
      { headers: { 'User-Agent': 'Sift/1.0 (a personal music library tool on roon)' }, signal: AbortSignal.timeout(15000) }).catch(() => null);
    const ok = r && r.ok && /^image\//.test(r.headers.get('content-type') || '');
    if (!ok && !(r && r.status === 404)) return fallback();      // the archive is down or slow: ask again next time
    data = ok ? Buffer.from(await r.arrayBuffer()) : Buffer.alloc(0);
    await fsp.mkdir(path.dirname(file), { recursive: true });
    await fsp.writeFile(file, data);
  }
  if (!data.length) return fallback();
  return send(res, 200, data, { 'Content-Type': 'image/jpeg', 'Cache-Control': 'private, max-age=86400' });
}

// The picture in an album's folder (cover/folder/front first), only inside the music roots,
// shrunk by ffmpeg to 250 px (the Cover Art Archive's size) and kept in covers/f-*.jpg, named
// after the file, its size and time, so a new picture gets a new one; the original if ffmpeg fails.
// shortcut: covers/f-*.jpg are never pruned (~20 KB each); prune with s-*.jpg if it grows
async function folderCover(req, res, dir) {
  const real = await fsp.realpath(String(dir || '')).catch(() => null);
  const names = real && AUDIO_ROOTS.some((r) => real.startsWith(r + '/')) ? await fsp.readdir(real).catch(() => []) : [];
  const pics = names.filter((n) => /\.(jpe?g|png)$/i.test(n))
    .sort((x, y) => (!/^(cover|folder|front)/i.test(x) - !/^(cover|folder|front)/i.test(y)) || x.localeCompare(y));
  if (!pics.length) return noCover(res);
  const file = await fsp.realpath(path.join(real, pics[0])).catch(() => null);
  if (!file || !file.startsWith(real + '/')) return noCover(res);
  const st = await fsp.stat(file);
  const etag = etagOf(st);
  if (notModified(req, res, etag)) return;
  const small = path.join(STATE, 'covers', `f-${crypto.createHash('sha1').update(`${file}|${st.size}|${st.mtimeMs}`).digest('hex')}.jpg`);
  if (!fs.existsSync(small)) {
    await fsp.mkdir(path.dirname(small), { recursive: true });
    const tmp = `${small}.${process.pid}.${++tmpSeq}.tmp.jpg`;   // its own, so two requests at once can't share one
    if (shrinking >= 2) await new Promise((go) => shrinkWait.push(go));   // a cold page asks for dozens at once
    shrinking++;
    // image2 with no pattern: a %d in the file's name is read as itself, not as a numbered sequence
    const ok = await new Promise((resolve) => execFile(FFMPEG, ['-v', 'error', '-nostdin', '-y', '-f', 'image2', '-pattern_type', 'none', '-i', file,
      '-vf', "scale='min(250,iw)':-2", '-frames:v', '1', '-q:v', '4', tmp], { timeout: 15000 }, (err) => resolve(!err)));
    shrinking--;
    if (shrinkWait.length) shrinkWait.shift()();
    if (!ok || !await fsp.rename(tmp, small).then(() => true, () => false)) {
      await fsp.unlink(tmp).catch(() => {});
      return send(res, 200, await fsp.readFile(file), { 'Content-Type': /\.png$/i.test(file) ? 'image/png' : 'image/jpeg', 'Cache-Control': REVALIDATE, ETag: etag });
    }
  }
  return send(res, 200, await fsp.readFile(small), { 'Content-Type': 'image/jpeg', 'Cache-Control': REVALIDATE, ETag: etag });
}

async function serveStatic(res, name) {
  try {
    const body = await fsp.readFile(path.join(PUBLIC, name));
    return send(res, 200, body, { 'Content-Type': MIME[path.extname(name)] || 'application/octet-stream', 'Cache-Control': 'no-cache' });
  } catch { return send(res, 404, 'not found'); }
}

// queue.json and bin.json, re-read only when they change
const cache = new Map();
async function readState(name, fallback) {
  const file = path.join(STATE, name);
  try {
    const st = await fsp.stat(file);
    const hit = cache.get(file);
    if (hit && hit.mtime === st.mtimeMs) return hit.data;
    const data = JSON.parse(await fsp.readFile(file, 'utf8'));
    cache.set(file, { mtime: st.mtimeMs, data });
    return data;
  } catch (e) {
    // only a missing file is empty: one that won't parse gives an error, where the fallback
    // would show an empty queue and let the next stage write over every staged decision
    if (e.code === 'ENOENT') return fallback;
    throw new Error(`${name} can't be read: ${e.message}`);
  }
}

// Keys starting with _ hold paths; they never leave the server, at any depth.
const BAD = 'Something went wrong in Sift. Reload and try again.';

// a Recently added album's id: stored in added.json when it arrives (bin/added.py), so it never
// changes and no path is in it. Until added.py ids writes it in at server start, an older entry has none and
// gets the hash of its arrival (folder, date, name) that added.py's legacy_id then writes in
const addedId = (e) => e.id || crypto.createHash('sha1').update(JSON.stringify(['added', e._dest, e.date, e.artist, e.title])).digest('hex').slice(0, 16);
const addedById = async (id) => (await readState('added.json', [])).find((e) => addedId(e) === id);
const pub = (v) => Array.isArray(v) ? v.map(pub)
  : v && typeof v === 'object' ? Object.fromEntries(Object.entries(v).filter(([k]) => !k.startsWith('_')).map(([k, x]) => [k, pub(x)]))
  : v;

// Engine output quotes the paths it failed on. Those stay in audit.log; the browser gets
// "…" in their place, quoted or not. Python quotes a path holding an apostrophe in double
// quotes ("…/Guns N' Roses/…"), so each kind of quote is taken on its own, and a single
// quote only closes one before punctuation or a space. An unquoted path may hold brackets
// ("Album (Deluxe)/01.flac"), so it runs on to a ": ", a ";", the engine's "(2 left)", or a
// bracket closing the message; past the end is safer than stopping short.
const scrub = (text) => String(text || '')
  .replace(/"[^"\n]*\/[^"\n]*"/g, '"…"')
  .replace(/'[^'\n]*\/[^\n]*?'(?=[\s:;,)]|$)/gm, "'…'")
  .replace(/(^|[\s(=:])\/[^\n;]*?(?=: |:$|,? \(\d+ left|;|\)(?=[;:,]|$|\s+-\s)|\n|$)/gm, '$1…');
const jobView = (j) => j && { kind: j.kind, label: j.label, done: j.done, ok: j.ok, output: scrub(j.output) };

// ---- staging ---------------------------------------------------------------
// Album decisions are staged, not run: staged.json holds { id, decision, release, mbid, at }
// per album until they are approved. The server is its only writer; approving takes the
// entries out before the engine starts on them.
const STAGEABLE = new Set(['keep_flac', 'keep_mp3', 'refetch', 'bin_album']);
async function readStaged(q) {
  const s = await readState('staged.json', { entries: [] });
  // an album decided elsewhere, gone from the queue or no longer allowing the decision drops out
  return s.entries.map((e) => {
    const item = q.items.find((i) => i.id === e.id);
    if (!item || item.queue === 'arriving' || !item.allowed.includes(e.decision)) return null;
    if (e.release == null) return e;
    const releases = item.releases || [];
    // the release is kept by its MBID: a check since may have reordered the list, and the
    // index is only where it sits now. One no longer listed drops out.
    const at = e.mbid ? releases.findIndex((r) => r.release === e.mbid) : e.release;
    return at >= 0 && at < releases.length ? { ...e, release: at } : null;
  }).filter(Boolean);
}
// written whole and flushed to disk before it replaces the old one, as the engine's records are
let tmpSeq = 0;
let shrinking = 0;
const shrinkWait = [];
async function writeDurable(file, text) {
  const tmp = `${file}.${process.pid}.${++tmpSeq}.tmp`;
  const fh = await fsp.open(tmp, 'w');
  try { await fh.writeFile(text); await fh.sync(); } finally { await fh.close(); }
  await fsp.rename(tmp, file);
}
async function writeStaged(entries) {
  await writeDurable(path.join(STATE, 'staged.json'), JSON.stringify({ entries }));
  cache.delete(path.join(STATE, 'staged.json'));   // two writes in one millisecond share an mtime
}
// read-change-write on staged.json one request at a time
let stagedLock = Promise.resolve();
const withStaged = (fn) => { const run = stagedLock.then(fn); stagedLock = run.catch(() => {}); return run; };
const stage = (q, adds) => withStaged(async () => {
  const ids = new Set(adds.map((e) => e.id));
  const kept = (await readStaged(q)).filter((e) => !ids.has(e.id));
  const at = new Date().toISOString();
  const mbid = (e) => e.release == null ? null
    : ((q.items.find((i) => i.id === e.id) || {}).releases || [])[e.release]?.release ?? null;
  await writeStaged([...kept, ...adds.map((e) => ({ id: e.id, decision: e.decision, release: e.release ?? null, mbid: mbid(e), at }))]);
});

// ---- jobs ------------------------------------------------------------------
// One engine run at a time from the app. The scheduled check takes the engine's own
// lock, so a decision pressed during a check simply waits for it.

let job = null;
function startJob(kind, args, label) {
  if (job && !job.done) return null;
  stopSpectra();
  stopStreams();
  const j = { id: Date.now().toString(36), kind, label, started: Date.now(), output: '', done: false, ok: null };
  const child = spawn(PYTHON, [ENGINE, ...args], { stdio: ['ignore', 'pipe', 'pipe'] });
  const take = (b) => { j.output = (j.output + b.toString()).slice(-8000); };
  child.stdout.on('data', take);
  child.stderr.on('data', take);
  const finish = (ok) => {
    if (j.done) return;
    j.done = true; j.ok = ok; j.finished = Date.now();
    audit({ event: 'job-done', kind, label, ok: j.ok, output: j.ok ? undefined : j.output.slice(-500) });
  };
  child.on('close', (code) => finish(code === 0));
  // python3 that won't start (out of memory, too many files) fails the job, not the server
  child.on('error', (e) => { take(Buffer.from(`the engine could not start: ${e.code || e.message}\n`)); finish(false); });
  job = j;
  return j;
}

// ---- audio -----------------------------------------------------------------
// A job closes every file being played, as it does spectrograms, and refuses new ones until
// it's done: a file held open while a decision moves it fails the move on the NTFS drive.

const streams = new Set();
function stopStreams() { for (const s of streams) s.destroy(); }

async function streamFile(req, res, file) {
  const real = await fsp.realpath(file).catch(() => null);
  if (!real || !AUDIO_ROOTS.some((r) => real.startsWith(r + '/'))) return send(res, 404, 'not found');
  if (job && !job.done) return send(res, 503, 'busy');
  const st = await fsp.stat(real);
  const etag = etagOf(st);
  if (!req.headers.range && notModified(req, res, etag)) return;
  const type = real.toLowerCase().endsWith('.flac') ? 'audio/flac' : 'audio/mpeg';
  const range = /^bytes=(\d*)-(\d*)$/.exec(req.headers.range || '');
  let start = 0, end = st.size - 1, status = 200;
  if (range) {
    if (range[1] === '' && range[2] !== '') { start = Math.max(0, st.size - Number(range[2])); }
    else { start = Number(range[1] || 0); if (range[2] !== '') end = Math.min(end, Number(range[2])); }
    if (start > end || start >= st.size) {
      res.writeHead(416, headers({ 'Content-Range': `bytes */${st.size}` }));
      return res.end();
    }
    status = 206;
  }
  res.writeHead(status, headers({
    'Content-Type': type, 'Accept-Ranges': 'bytes', 'Content-Length': end - start + 1,
    'Cache-Control': REVALIDATE, ETag: etag,
    ...(status === 206 ? { 'Content-Range': `bytes ${start}-${end}/${st.size}` } : {}),
  }));
  if (req.method === 'HEAD') return res.end();
  // pipeline, not pipe: when the browser drops the request (a seek, a skipped track, a
  // preload it no longer wants) the file is closed at once. A file left open here and then
  // moved by a decision lingers on the NTFS drive as .fuse_hidden and fails the move.
  if (job && !job.done) return res.destroy();          // a job started while we looked
  const s = fs.createReadStream(real, { start, end });
  streams.add(s);
  pipeline(s, res, () => streams.delete(s));
}

// ---- spectrograms ----------------------------------------------------------
// Drawn by ffmpeg on request and kept in STATE/spectra, named after the file's path, size
// and time, so a changed file gets a new picture. A job stops any being drawn: they're
// only pictures, and a file held open by one would fail a move on the NTFS drive.

const SPECTRA = path.join(STATE, 'spectra');
const SPECTRUM_TOP = 22050;       // Hz at the top of every picture; app.js draws its marks against the same
const drawing = new Map();        // cache name -> { child, promise }
const waiting = [];               // starts held back so no more than three draw at once
let running = 0;

function stopSpectra() {
  for (const d of drawing.values()) if (d.child) d.child.kill('SIGKILL');
  for (const w of waiting.splice(0)) w();
}

// resolves to the picture's path, 'refused' for a file outside the music folders, or null
// when it can't be drawn right now
async function spectrum(file) {
  const real = await fsp.realpath(file).catch(() => null);
  if (!real || !AUDIO_ROOTS.some((r) => real.startsWith(r + '/'))) return 'refused';
  const st = await fsp.stat(real);
  // v2: no legend, 0-22.05 kHz whatever the sample rate, so the page can mark the cut-off on it
  const name = crypto.createHash('sha1').update(`v2|${real}|${st.size}|${st.mtimeMs}`).digest('hex') + '.png';
  const out = path.join(SPECTRA, name);
  await fsp.mkdir(SPECTRA, { recursive: true });
  if (fs.existsSync(out)) {
    fsp.utimes(out, new Date(), new Date()).catch(() => {});   // looked at, so the prune keeps it
    return out;
  }
  if (drawing.has(name)) return drawing.get(name).promise;
  if (job && !job.done) return null;
  if (waiting.length >= 50) return null;              // someone is scrolling faster than ffmpeg
  const d = { child: null };
  d.promise = (async () => {
    if (running >= 3) await new Promise((go) => waiting.push(go));
    if (job && !job.done) { drawing.delete(name); return null; }
    running++;
    const tmp = `${out}.${process.pid}.tmp.png`;
    const ok = await new Promise((resolve) => {
      d.child = execFile(FFMPEG, ['-v', 'error', '-nostdin', '-y', '-i', real, '-lavfi',
        // shortcut: a file sampled below 44.1 kHz ignores stop and draws to its own top, so the page's
        // marks would sit too low on it; read the rate with ffprobe if such files turn up
        `showspectrumpic=s=1024x384:legend=0:mode=combined:win_func=bharris:stop=${SPECTRUM_TOP}`, '-frames:v', '1', tmp],
      { timeout: 120000 }, (err) => resolve(!err));
    });
    running--;
    if (waiting.length) waiting.shift()();
    drawing.delete(name);
    if (!ok) { await fsp.unlink(tmp).catch(() => {}); return null; }
    return fsp.rename(tmp, out).then(() => out, () => null);
  })();
  drawing.set(name, d);
  return d.promise;
}

// ---- history ---------------------------------------------------------------
// What is in the bin, what left it (history.json, kept by the engine), and jobs that failed
// (audit.log). Totals count decisions still in the bin plus those emptied for good.

const TOTALS = { keep_flac: 'flac', keep_mp3: 'mp3', refetch: 'refetch' };

async function history() {
  const b = await readState('bin.json', { entries: [] });
  const h = await readState('history.json', {});
  const pick = (e) => ({ id: e.id, at: e.at, decision: e.decision, label: e.label, bytes: e.bytes || 0 });
  const events = [
    ...b.entries.map((e) => ({ ...pick(e), outcome: 'bin' })),
    ...(h.undone || []).map((e) => ({ ...pick(e), outcome: 'undone', when: e.undone })),
    ...(h.emptied || []).flatMap((x) => x.entries.map((e) => ({ ...pick(e), outcome: 'emptied', when: x.at }))),
    ...(h.failed || []).map((e) => ({ at: e.at, decision: e.decision, label: e.label, outcome: 'failed', error: e.error })),
  ];
  let log = '';
  try { log = await fsp.readFile(path.join(STATE, 'audit.log'), 'utf8'); } catch { /* none yet */ }
  for (const line of log.split('\n')) {
    let ev;
    try { ev = JSON.parse(line); } catch { continue; }
    if (ev.event !== 'job-done' || ev.ok) continue;
    events.push({ at: ev.at, decision: ev.kind, label: ev.label, outcome: 'failed', error: ev.output || '' });
  }
  // errors quote the paths they failed on; those stay here
  for (const e of events) {
    if (e.error) e.error = scrub(e.error.trim().split('\n').pop()).slice(0, 300);
  }
  events.sort((x, y) => new Date(y.at) - new Date(x.at));
  const totals = { flac: 0, mp3: 0, refetch: 0, freed: 0, emptied: (h.emptied || []).length };
  for (const e of events) {
    if ((e.outcome === 'bin' || e.outcome === 'emptied') && TOTALS[e.decision]) totals[TOTALS[e.decision]]++;
  }
  for (const x of h.emptied || []) totals.freed += x.bytes || 0;
  return { events: events.slice(0, 1000), totals };
}

// ---- routes ----------------------------------------------------------------

// Only our own addresses, so a page on another name that rebinds to us gets nowhere
const HOST_OK = new Set(HOSTS.flatMap((h) => [`${h}:${PORT}`]).concat(`localhost:${PORT}`));

const ownJson = (req) => {
  const type = String(req.headers['content-type'] || '').split(';')[0].trim().toLowerCase();
  const origin = req.headers.origin;
  return type === 'application/json'
    && (origin === undefined || [...HOST_OK].some((h) => origin === `http://${h}`));
};

async function handle(req, res) {
  if (!HOST_OK.has(String(req.headers.host || '').toLowerCase())) return send(res, 421, 'wrong host');
  const url = new URL(req.url, 'http://localhost');
  const p = url.pathname;
  const a = await auth.loadAuth();
  const sid = auth.readCookie(req, auth.COOKIE);
  const authed = auth.validSession(sid, a);

  if (STATIC.has(p)) return serveStatic(res, p.slice(1));
  if (p === '/') return authed ? send(res, 302, '', { Location: '/app' }) : serveStatic(res, 'login.html');
  if (p === '/app') return authed ? serveStatic(res, 'app.html') : send(res, 302, '', { Location: '/' });

  if (p === '/api/auth/status') return json(res, 200, { configured: !!a, authed });
  // Sign-in and setup take JSON from our own pages only. A form or no-cors fetch from another
  // site can't send application/json, so it can't use up the lockout or race setup.
  if ((p === '/api/auth/setup' || p === '/api/auth/login') && req.method === 'POST' && !ownJson(req)) {
    return json(res, 403, { error: 'refused' });
  }
  if (p === '/api/auth/setup' && req.method === 'POST') {
    if (a) return json(res, 409, { error: 'A password is already set. Reload to sign in.' });
    const body = await readBody(req);
    if (typeof body.password !== 'string' || body.password.length < 12) {
      return json(res, 400, { error: 'The password must be at least 12 characters.' });
    }
    const created = await auth.setPassword(body.password);
    if (!created) return json(res, 409, { error: 'A password is already set. Reload to sign in.' });
    audit({ event: 'setup' });
    return json(res, 200, { ok: true }, { 'Set-Cookie': cookie(auth.makeSession(created)) });
  }
  if (p === '/api/auth/login' && req.method === 'POST') {
    if (!auth.startAttempt(req.socket.remoteAddress)) return json(res, 429, { error: 'Too many attempts. Wait 5 minutes.' });
    const body = await readBody(req);
    await new Promise((r) => setTimeout(r, 500));
    if (!a || typeof body.password !== 'string' || !auth.verifyPassword(body.password, a)) {
      audit({ event: 'login-failed', ip: req.socket.remoteAddress });
      return json(res, 401, { error: 'Wrong password.' });
    }
    auth.clearFailures(req.socket.remoteAddress);
    audit({ event: 'login', ip: req.socket.remoteAddress });
    return json(res, 200, { ok: true }, { 'Set-Cookie': cookie(auth.makeSession(a)) });
  }
  if (p === '/api/auth/logout' && req.method === 'POST') {
    // ends every session, this one and any other device's. CSRF too: the browser counts
    // JotScribe and Switchboard, on the same IP, as the same site, so SameSite alone would
    // let a page there sign every device out
    if (authed) {
      if (!auth.validCsrf(req.headers['x-csrf'], sid, a)) return json(res, 403, { error: 'Reload Sift and try again.' });
      await auth.endSessions(a);
      audit({ event: 'logout', ip: req.socket.remoteAddress });
    }
    return json(res, 200, { ok: true }, { 'Set-Cookie': `${auth.COOKIE}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0` });
  }

  // ---- everything below needs a session
  if (!authed) return json(res, 401, { error: 'not signed in' });

  if (p === '/api/csrf') return json(res, 200, { csrf: auth.csrfFor(sid, a) });

  if (p === '/api/auth/password' && req.method === 'POST') {
    // a new password: CSRF, then the current one through the sign-in lockout, so a stolen
    // session can't guess it. Every other device is signed out; this one gets a fresh session.
    if (!auth.validCsrf(req.headers['x-csrf'], sid, a)) return json(res, 403, { error: 'Reload Sift and try again.' });
    const body = await readBody(req);
    if (typeof body.password !== 'string' || body.password.length < 12) {
      return json(res, 400, { error: 'The password must be at least 12 characters.' });
    }
    if (!auth.startAttempt(req.socket.remoteAddress)) return json(res, 429, { error: 'Too many attempts. Wait 5 minutes.' });
    await new Promise((r) => setTimeout(r, 500));
    if (typeof body.current !== 'string' || !auth.verifyPassword(body.current, a)) {
      audit({ event: 'password-change-failed', ip: req.socket.remoteAddress });
      return json(res, 401, { error: 'Wrong current password.' });
    }
    auth.clearFailures(req.socket.remoteAddress);
    const changed = await auth.changePassword(body.password);
    if (!changed) return json(res, 409, { error: 'No password is set. Reload Sift.' });
    audit({ event: 'password-changed', ip: req.socket.remoteAddress });
    return json(res, 200, { ok: true }, { 'Set-Cookie': cookie(auth.makeSession(changed)) });
  }

  if (p === '/api/state' && req.method === 'GET') {
    const q = await readState('queue.json', { items: [] });
    const b = await readState('bin.json', { entries: [] });
    const items = q.items.map((i) => ({
      id: i.id, artist: i.artist, title: i.title, queue: i.queue, reasons: i.reasons,
      cover: i.cover, first_seen: i.first_seen, watch: i.watch, allowed: i.allowed,
      suspect: i.suspect || null, dupe: !!i.dupe, lidarr_flac: !!i.lidarr_flac, diagnosis: i.diagnosis || null,
      no_mp3: i.status === 'no_mp3', refetched: i.refetched || null,
      flac: i.flac ? { n: i.flac.tracks.length, fmt: (i.flac.tracks[0] || {}).fmt || '', imported: (i.flac.details || {}).imported || null,
        damaged: i.flac.tracks.filter((t) => t.damaged).length } : null,
      mp3: i.mp3 ? { n: i.mp3.tracks.length, fmt: (i.mp3.tracks[0] || {}).fmt || '' } : null,
    }));
    const d = await readState('downloads.json', { items: [] });
    const downloads = d.items.map((i) => ({
      id: i.id, name: i.name, artist: i.artist, title: i.title, kind: i.kind, busy: i.busy, cover: i.cover,
      first_seen: i.first_seen, blocked: i.blocked, allowed: i.allowed, damaged: i.damaged, bytes: i.bytes,
      n: i.tracks.length, fmt: (i.tracks[0] || {}).fmt || '', source: i.source ? { user: i.source.user } : null,
      lidarr: i.lidarr && !i.lidarr.error ? { artist: i.lidarr.artist, title: i.lidarr.title } : null,
    }));
    const art = await artworkList();
    const w = await readState('soularr-wanted.json', { items: [] });
    return json(res, 200, {
      wanted: w.items.map((i) => ({ id: i.id, artist: i.artist, title: i.title, year: i.year, type: i.type, cover: !!i.cover, skipped: !!i.skipped })), wanted_checked: w.checked,
      built: q.built, checked: q.checked, previous_check: q.previous_check, suspect_hz: q.suspect_hz, items, downloads, downloads_checked: d.checked,
      artwork: art.items, artwork_checked: art.checked, artwork_job: artwork.jobView(),
      bin: b.entries.map((e) => ({ id: e.id, at: e.at, decision: e.decision, label: e.label, bytes: e.bytes || 0 }))
        .reverse(),
      staged: (await readStaged(q)).map((e) => {
        const r = e.release != null && (q.items.find((i) => i.id === e.id).releases || [])[e.release];
        return { id: e.id, decision: e.decision, at: e.at,
          release: r ? [r.date && r.date.slice(0, 4), r.title, r.format, r.country].filter(Boolean).join(' · ') : null };
      }),
      job: jobView(job),
      settings: await readState('settings.json', {}),
    });
  }

  let m;
  if ((m = /^\/api\/album\/(\d+)$/.exec(p)) && req.method === 'GET') {
    const q = await readState('queue.json', { items: [] });
    const item = q.items.find((i) => i.id === Number(m[1]));
    if (!item) return json(res, 404, { error: 'This album is no longer in the queue.' });
    // Every album says where each file lives, as the path inside its music folder
    // ("FLAC/Artist/Album/01.flac"): never the absolute path, and nothing outside the roots.
    // The page shows them for Library duplicates, and elsewhere only when asked to.
    const inRoot = (f) => {
      const root = AUDIO_ROOTS.find((r) => f.startsWith(r + '/'));
      return root ? path.relative(path.dirname(root), f) : null;
    };
    const paths = item._files
      ? { flac: (item._files.flac || []).map(inRoot), mp3: (item._files.mp3 || []).map(inRoot) } : undefined;
    return json(res, 200, { ...pub(item), no_mp3: item.status === 'no_mp3', ...(paths ? { paths } : {}) });
  }

  // a track's file: an album's by side and index, or a download's ("d" + id, side flac) by index
  const trackFile = async (id, side, idx) => {
    if (id.startsWith('d')) {
      const d = await readState('downloads.json', { items: [] });
      const item = d.items.find((i) => i.id === Number(id.slice(1)));
      return side === 'flac' && item && item._files ? item._files[Number(idx)] : undefined;
    }
    const q = await readState('queue.json', { items: [] });
    const item = q.items.find((i) => i.id === Number(id));
    return item && item._files && (item._files[side] || [])[Number(idx)];
  };
  if ((m = /^\/api\/audio\/(d?\d+)\/(flac|mp3)\/(\d+)$/.exec(p)) && (req.method === 'GET' || req.method === 'HEAD')) {
    const file = await trackFile(m[1], m[2], m[3]);
    return file ? streamFile(req, res, file) : send(res, 404, 'not found');
  }
  if ((m = /^\/api\/download\/(\d+)$/.exec(p)) && req.method === 'GET') {
    const d = await readState('downloads.json', { items: [] });
    const item = d.items.find((i) => i.id === Number(m[1]));
    if (!item) return json(res, 404, { error: 'That is no longer listed.' });
    // the folder's name and each file's name inside it are the only paths shown
    const inside = (f) => (f.startsWith(item._dir + '/') ? path.relative(path.dirname(item._dir), f) : null);
    return json(res, 200, { ...pub(item), paths: (item._files || []).map(inside) });
  }

  // an album's artwork search (Missing artwork, or a queue album or download by key): what it
  // found, as sizes, sources and names, no paths
  if ((m = /^\/api\/artwork\/([qd]?\d+)$/.exec(p)) && req.method === 'GET') {
    const a = await artFor(m[1]);
    if (!a) return json(res, 404, { error: 'That is no longer listed.' });
    const item = a.kind === 'artwork' ? (await artworkList()).items.find((i) => i.id === a.id)
      : { id: a.id, artist: a.artist, title: a.title, year: a.year, n: a.n, cover: a.cover };
    const s = (await artwork.read()).albums[a.key] || {};
    return json(res, 200, { ...item, key: a.key, kind: a.kind, state: s.state || null, pick: s.pick ?? null, small: s.small || 0, searched: s.found || null,
      cands: (s.cands || []).map((c, n) => ({ n, source: c.source, album: c.album, artist: c.artist, w: c.w, h: c.h, sure: c.sure, same: c.same })) });
  }
  // one of its candidate pictures, by index
  if ((m = /^\/api\/artwork\/([qd]?\d+)\/pic\/(\d+)$/.exec(p)) && req.method === 'GET') {
    const s = (await artwork.read()).albums[m[1]] || {};
    const c = (s.cands || [])[Number(m[2])];
    const file = artwork.candFile(c);
    if (!file) return send(res, 404, 'not found');
    try {
      const etag = etagOf(await fsp.stat(file));
      if (notModified(req, res, etag)) return;
      return send(res, 200, await fsp.readFile(file), { 'Content-Type': c.ext === 'png' ? 'image/png' : 'image/jpeg', 'Cache-Control': REVALIDATE, ETag: etag });
    } catch { return send(res, 404, 'not found'); }
  }

  // w<id> is a Wanted album's cover, by its Lidarr-FLAC id
  if ((m = /^\/api\/cover\/(w?\d+)(?:\/(flac|mp3))?$/.exec(p)) && req.method === 'GET') {
    try {
      const file = path.join(STATE, 'covers', `${m[1]}${m[2] ? `-${m[2]}` : ''}.jpg`);
      const etag = etagOf(await fsp.stat(file));
      if (notModified(req, res, etag)) return;
      return send(res, 200, await fsp.readFile(file), { 'Content-Type': 'image/jpeg', 'Cache-Control': REVALIDATE, ETag: etag });
    } catch { return send(res, 404, 'not found'); }
  }

  // a search result's cover: named by the search and its place in it
  if ((m = /^\/api\/want\/cover\/(\d+)\/(\d+)$/.exec(p)) && req.method === 'GET') {
    const s = await readState('want-search.json', { items: [] });
    const item = Number(m[1]) === s.id && s.items[Number(m[2])];
    if (!item) return send(res, 404, 'not found');
    return caaCover(res, item._mbid);
  }

  // Recently added (added.json): albums Simon brought in himself, newest first. id is the
  // arrival's own (addedId), so it stays the album's when an Undo takes another out of the
  // list, and a stale page can never reach a different album, even one in the same folder.
  // art is the album's Missing artwork id when its files hold no picture, for the row's No artwork link
  if (p === '/api/added' && req.method === 'GET') {
    const missing = new Map((await readState('artwork.json', { items: [] })).items.map((i) => [i._dir, i.id]));
    const list = (await readState('added.json', [])).map((e) => {
      const art = missing.get(e._dest);   // both written by Python, normalised
      return { id: addedId(e), ...pub(e), cover: `/api/added/cover/${addedId(e)}`, ...(art ? { art } : {}) };
    });
    return json(res, 200, { items: list.sort((x, y) => String(y.date).localeCompare(String(x.date))) });
  }
  // Roon's zones awake now, for Play's zone picker: id, name and state only. With Roon down or
  // Sift not yet enabled there, an empty list and the reason, as Sleeve's /api/zones does
  if (p === '/api/zones' && req.method === 'GET') {
    try { return json(res, 200, { zones: await roon.zones() }); }
    catch (err) { audit({ event: 'roon-error', error: err.message }); return json(res, 200, { zones: [], error: plain(err) }); }
  }
  // its cover: the Cover Art Archive's by MusicBrainz id, else a picture in the album's folder
  if ((m = /^\/api\/added\/cover\/([0-9a-f]{16})$/.exec(p)) && req.method === 'GET') {
    const e = await addedById(m[1]);
    if (!e) return send(res, 404, 'not found');
    if (e.mbid) return caaCover(res, e.mbid, () => folderCover(req, res, e._dest));
    return folderCover(req, res, e._dest);
  }

  if ((m = /^\/api\/spectrum\/(d?\d+)\/(flac|mp3)\/(\d+)$/.exec(p)) && req.method === 'GET') {
    const file = await trackFile(m[1], m[2], m[3]);
    if (!file) return send(res, 404, 'not found');
    const src = await fsp.stat(file).catch(() => null);
    const etag = src && etagOf(src);
    if (etag && notModified(req, res, etag)) return;
    const out = await spectrum(file);
    if (out === 'refused') return send(res, 404, 'not found');
    if (!out) return send(res, 503, 'not available now', { 'Retry-After': '10' });
    return send(res, 200, await fsp.readFile(out), { 'Content-Type': 'image/png', 'Cache-Control': REVALIDATE, ...(etag ? { ETag: etag } : {}) });
  }

  if (p === '/api/history' && req.method === 'GET') return json(res, 200, await history());

  if (p === '/api/job' && req.method === 'GET') {
    return json(res, 200, { job: jobView(job) });
  }

  // ---- changes: CSRF on every one
  if (req.method === 'POST') {
    if (!auth.validCsrf(req.headers['x-csrf'], sid, a)) {
      audit({ event: 'csrf-rejected', path: p });
      return json(res, 403, { error: 'Reload Sift and try again.' });
    }
    const busy = () => json(res, 409, { error: 'Another job is still running. Try again when it finishes.' });
    // play a Recently added album in Roon: the browser sends its id and a zone id
    if ((m = /^\/api\/added\/play\/([0-9a-f]{16})$/.exec(p))) {
      const body = await readBody(req);
      const e = await addedById(m[1]);
      if (!e) return json(res, 404, { error: 'That album is no longer on Recently added. Reload the page.' });
      try {
        const { _err, ...out } = await playAdded(roon, e, String(body.zone || ''));
        if (_err) audit({ event: 'roon-error', id: m[1], error: _err });
        if (out.result === 'found') audit({ event: 'play', id: m[1], zone: body.zone });
        return json(res, 200, out);
      } catch (err) { audit({ event: 'roon-error', id: m[1], error: err.message }); return json(res, 502, { error: plain(err) }); }
    }
    if ((m = /^\/api\/art\/(\d+)$/.exec(p))) {
      // artwork for an album or a download: the picture's bytes are the one thing the browser
      // sends that isn't an id. Saved under STATE/uploads; the engine reads it from there only.
      const id = Number(m[1]);
      const type = String(req.headers['content-type'] || '').split(';')[0].trim().toLowerCase();
      if (!ART_TYPES[type]) { req.resume(); return json(res, 415, { error: 'Use a JPEG or PNG.' }); }
      const q = await readState('queue.json', { items: [] });
      const d = await readState('downloads.json', { items: [] });
      const w = await readState('artwork.json', { items: [] });
      const item = q.items.find((i) => i.id === id && i.flac && i.flac.tracks.length)
        || d.items.find((i) => i.id === id && !i.busy && i.tracks.length)
        || w.items.find((i) => i.id === id);
      if (!item) { req.resume(); return json(res, 404, { error: 'There are no files to write the picture into.' }); }
      const bytes = await readRaw(req, ART_LIMIT);
      if (!bytes.length) return json(res, 400, { error: 'That picture is empty.' });
      const dir = path.join(STATE, 'uploads');
      await fsp.mkdir(dir, { recursive: true });
      const file = path.join(dir, `${id}-${Date.now().toString(36)}.${ART_TYPES[type]}`);
      await fsp.writeFile(file, bytes);
      const label = item.artist ? `${item.artist} — ${item.title}` : item.name;
      audit({ event: 'art', id, bytes: bytes.length, label });
      const j = startJob('art', ['art', String(id), file], `Writing artwork: ${label}`);
      if (!j) { await fsp.unlink(file).catch(() => {}); return busy(); }
      return json(res, 202, { job: j.id });
    }
    const body = await readBody(req);

    if (p === '/api/decide') {
      const id = Number(body.id);
      if (!Number.isInteger(id) || !DECISIONS.has(body.decision)) return json(res, 400, { error: BAD });
      const q = await readState('queue.json', { items: [] });
      const item = q.items.find((i) => i.id === id);
      if (!item) return json(res, 404, { error: 'This album is no longer in the queue.' });
      const needs = body.decision.startsWith('watch') ? 'watch' : body.decision;
      if (!item.allowed.includes(needs)) return json(res, 400, { error: 'That is no longer available for this album.' });
      const label = `${item.artist} — ${item.title}`;
      const args = ['resolve', String(id), body.decision];
      if (body.release !== undefined) {
        // which release to look for: an index into the list this album offers, nothing else
        const n = (item.releases || []).length;
        if (body.decision !== 'refetch' || !Number.isInteger(body.release) || body.release < 0 || body.release >= n) {
          return json(res, 400, { error: BAD });
        }
        args.push(releaseArg(item, body.release));
      }
      if (STAGEABLE.has(body.decision)) {
        await stage(q, [{ id, decision: body.decision, release: body.release }]);
        audit({ event: 'stage', id, decision: body.decision, release: body.release, label });
        return json(res, 200, { staged: 1 });
      }
      audit({ event: 'decide', id, decision: body.decision, release: body.release, label });
      const j = startJob(body.decision, args, label);
      return j ? json(res, 202, { job: j.id }) : busy();
    }
    if (p === '/api/decide-many') {
      // one decision for several albums: ids are integers, each checked against the queue
      if (!MANY.has(body.decision) || !Array.isArray(body.ids) || !body.ids.length || body.ids.length > 500
        || !body.ids.every(Number.isInteger)) return json(res, 400, { error: BAD });
      const q = await readState('queue.json', { items: [] });
      const ids = [...new Set(body.ids)].filter((id) => {
        const item = q.items.find((i) => i.id === id);
        return item && item.allowed.includes(body.decision);
      });
      if (!ids.length) return json(res, 400, { error: 'That is not available for any of these albums.' });
      await stage(q, ids.map((id) => ({ id, decision: body.decision })));
      audit({ event: 'stage-many', ids, decision: body.decision });
      return json(res, 200, { staged: ids.length });
    }
    if (p === '/api/track') {
      // track tools: every argument is an integer index, checked against the album
      const id = Number(body.id);
      const q = await readState('queue.json', { items: [] });
      const item = Number.isInteger(id) && q.items.find((i) => i.id === id);
      if (!item) return json(res, 404, { error: 'This album is no longer in the queue.' });
      if (item.queue === 'arriving') return json(res, 400, { error: 'This album is still arriving. Try again later.' });
      const nFlac = item.flac ? item.flac.tracks.length : 0;
      const nMp3 = item.mp3 ? item.mp3.tracks.length : 0;
      const idx = (v, n) => Number.isInteger(v) && v >= 0 && v < n;
      let args;
      if (body.tool === 'pair' && idx(body.m, nMp3) && idx(body.f, nFlac)) args = ['pair', String(id), String(body.m), String(body.f)];
      else if (body.tool === 'unpair' && idx(body.m, nMp3)) args = ['unpair', String(id), String(body.m)];
      else if (body.tool === 'bin_track' && idx(body.f, nFlac)) args = ['bin-track', String(id), String(body.f)];
      else if (body.tool === 'reorder' && item.reorder && Array.isArray(body.order) && body.order.length === nFlac
        && body.order.every((v) => idx(v, nFlac)) && new Set(body.order).size === nFlac) {
        args = ['reorder', String(id), body.order.join(',')];
      } else if (body.tool === 'one_album' && (item.foreign || item.one_album) && typeof body.on === 'boolean') {
        args = ['one-album', String(id), body.on ? 'on' : 'off'];
      }
      if (!args) return json(res, 400, { error: BAD });
      const label = `${item.artist} — ${item.title}`;
      audit({ event: 'track', id, tool: body.tool, label });
      const j = startJob(body.tool, args, label);
      return j ? json(res, 202, { job: j.id }) : busy();
    }
    if (p === '/api/want/search') {
      // the one free text the engine is given: a search term, as a single argument, never a command
      const term = typeof body.term === 'string' ? body.term.replace(/[\x00-\x1f\x7f]/g, ' ').trim().replace(/^-+/, '') : '';
      if (!term || term.length > 200) return json(res, 400, { error: 'Type an artist and an album to search for.' });
      const err = await new Promise((resolve) => execFile(PYTHON, [ENGINE, 'want-search', term], { timeout: 90000 }, resolve));
      if (err) return json(res, 502, { error: "Lidarr-FLAC didn't answer the search. Try again in a minute." });
      const s = await readState('want-search.json', { items: [] });
      if (s.failed) return json(res, 502, { error: "Lidarr couldn't do that search. Add the album's title, or change a word, and search again." });
      return json(res, 200, { id: s.id, items: s.items.map(({ artist, title, year, type, more, note, wanted }) => ({ artist, title, year, type, more, note, wanted })) });
    }
    if (p === '/api/want/add') {
      // an index into the search the server holds: the MusicBrainz id never comes from the browser
      const s = await readState('want-search.json', { items: [] });
      const n = Number(body.n);
      const item = body.search === s.id && Number.isInteger(n) && s.items[n];
      if (!item) return json(res, 400, { error: 'That search has been replaced by another. Search again.' });
      audit({ event: 'want', search: s.id, n, label: `${item.artist} — ${item.title}` });
      const j = startJob('want_add', ['want-add', String(s.id), String(n)], `Wanted: ${item.artist} — ${item.title}`);
      return j ? json(res, 202, { job: j.id }) : busy();
    }
    if (p === '/api/want/retry') {
      // a wanted album Soularr skips since its download failed to import: the id must be one the engine listed so
      const id = Number(body.id);
      const w = await readState('soularr-wanted.json', { items: [] });
      const item = Number.isInteger(id) && w.items.find((i) => i.id === id && i.skipped);
      if (!item) return json(res, 400, { error: "Soularr isn't skipping that album any more." });
      audit({ event: 'want-retry', id, label: `${item.artist} — ${item.title}` });
      const j = startJob('want_retry', ['want-retry', String(id)], `Try again: ${item.artist} — ${item.title}`);
      return j ? json(res, 202, { job: j.id }) : busy();
    }
    if (p === '/api/unwant') {
      // take an album off Soularr's wanted list: the id must be one the engine listed
      const id = Number(body.id);
      const w = await readState('soularr-wanted.json', { items: [] });
      const item = Number.isInteger(id) && w.items.find((i) => i.id === id);
      if (!item) return json(res, 400, { error: "That album isn't on the wanted list any more." });
      audit({ event: 'unwant', id, label: `${item.artist} — ${item.title}` });
      const j = startJob('unwant', ['unwant', String(id)], `No longer wanted: ${item.artist} — ${item.title}`);
      return j ? json(res, 202, { job: j.id }) : busy();
    }
    if (p === '/api/block') {
      // block the Soulseek user an album came from: the name comes from queue.json, never the browser
      const id = Number(body.id);
      const q = await readState('queue.json', { items: [] });
      const item = Number.isInteger(id) && q.items.find((i) => i.id === id);
      if (!item || !item.source || item.source.blocked) return json(res, 400, { error: 'There is no user to block for this album.' });
      audit({ event: 'block-user', id, user: item.source.user });
      const j = startJob('block_user', ['block-user', String(id)], `Block ${item.source.user}`);
      return j ? json(res, 202, { job: j.id }) : busy();
    }
    if (p === '/api/approve-ready') {
      // stages Keep FLAC for every ready album; nothing moves until the staged list is approved.
      // Albums with no MP3 to replace are left out: nothing confirms them, so they are decided one by one.
      const q = await readState('queue.json', { items: [] });
      const ids = q.items.filter((i) => i.queue === 'ready' && i.status !== 'no_mp3'
        && i.allowed.includes('keep_flac')).map((i) => i.id);
      if (!ids.length) return json(res, 400, { error: 'Nothing is ready to stage.' });
      await stage(q, ids.map((id) => ({ id, decision: 'keep_flac' })));
      audit({ event: 'stage-ready', ids });
      return json(res, 200, { staged: ids.length });
    }
    if (p === '/api/unstage') {
      if (!Array.isArray(body.ids) || !body.ids.length || body.ids.length > 1000 || !body.ids.every(Number.isInteger)) {
        return json(res, 400, { error: BAD });
      }
      const q = await readState('queue.json', { items: [] });
      const drop = new Set(body.ids);
      await withStaged(async () => writeStaged((await readStaged(q)).filter((e) => !drop.has(e.id))));
      audit({ event: 'unstage', ids: body.ids });
      return json(res, 200, { ok: true });
    }
    if (p === '/api/apply-staged') {
      // the ids to approve; what each one does comes from staged.json, never the request
      if (!Array.isArray(body.ids) || !body.ids.length || body.ids.length > 1000 || !body.ids.every(Number.isInteger)) {
        return json(res, 400, { error: BAD });
      }
      const q = await readState('queue.json', { items: [] });
      const want = new Set(body.ids);
      const r = await withStaged(async () => {
        if (job && !job.done) return 'busy';
        const staged = await readStaged(q);
        const go = staged.filter((e) => want.has(e.id));
        if (!go.length) return 'none';
        const byId = new Map(q.items.map((i) => [i.id, i]));
        const spec = go.map((e) => [e.id, e.decision, ...(e.release != null ? [releaseArg(byId.get(e.id), e.release)] : [])].join(':')).join(',');
        audit({ event: 'apply-staged', entries: go });
        // taken out before the job starts, so a failed write can't leave them to approve twice
        await writeStaged(staged.filter((e) => !want.has(e.id)));
        const j = startJob('apply-staged', ['apply-staged', spec], `Approving ${go.length} decision${go.length === 1 ? '' : 's'}`);
        if (!j) { await writeStaged(staged); return 'busy'; }
        return { j, go };
      });
      if (r === 'busy') return busy();
      if (r === 'none') return json(res, 400, { error: 'None of those are staged any more.' });
      const { j, go } = r;
      return json(res, 202, { job: j.id, n: go.length });
    }
    if (p === '/api/download') {
      // a hand-made Soulseek download: an id from downloads.json and an action from the fixed
      // list; a release is an index into the list that download offers
      const id = Number(body.id);
      if (!Number.isInteger(id) || !DOWNLOAD_ACTIONS.has(body.action)) return json(res, 400, { error: BAD });
      const d = await readState('downloads.json', { items: [] });
      const item = d.items.find((i) => i.id === id);
      if (!item) return json(res, 404, { error: 'That is no longer listed.' });
      if (!item.allowed.includes(body.action)) return json(res, 400, { error: 'That is no longer available for this download.' });
      const label = item.artist ? `${item.artist} — ${item.title}` : item.name;
      const args = ['download', String(id), body.action.replace('_', '-')];
      if (body.action === 'release') {
        const n = (item.releases || []).length;
        if (!Number.isInteger(body.release) || body.release < 0 || body.release >= n) return json(res, 400, { error: BAD });
        args.push(String(body.release));
      }
      if (body.action === 'import_anyway') {
        // overriding Lidarr's advice is the danger tier: the password again, sharing the sign-in lockout
        if (!auth.startAttempt(req.socket.remoteAddress)) return json(res, 429, { error: 'Too many attempts. Wait 5 minutes.' });
        await new Promise((r) => setTimeout(r, 500));
        if (typeof body.password !== 'string' || !auth.verifyPassword(body.password, a)) {
          audit({ event: 'import-anyway-denied', ip: req.socket.remoteAddress });
          return json(res, 401, { error: 'Wrong password.' });
        }
        auth.clearFailures(req.socket.remoteAddress);
      }
      audit({ event: 'download', id, action: body.action, release: body.release, label });
      const kinds = { import: 'Importing', import_anyway: 'Importing anyway', add: 'Adding to Lidarr', release: 'Changing the release of', keep: 'Keeping', keep_find: 'Keeping, and looking for a FLAC of', bin: 'Putting in the bin' };
      const j = startJob(`download_${body.action}`, args, `${kinds[body.action]}: ${label}`);
      return j ? json(res, 202, { job: j.id }) : busy();
    }
    if (p === '/api/downloads') {
      const j = startJob('downloads', ['downloads'], 'Listing downloads');
      return j ? json(res, 202, { job: j.id }) : busy();
    }
    if (p === '/api/artwork/find') {
      // one album's search, now: the services are asked only if it hasn't been searched, or again is set
      const a = await artFor(artKey(body.id));
      if (!a) return json(res, 404, { error: 'That is no longer listed.' });
      await artwork.findAndKeep({ id: a.key, artist: a.artist, title: a.title, release: a.release, rg: a.rg }, { again: body.again === true });
      return json(res, 200, { ok: true });
    }
    // ids given: those albums, searched again, next in a search already running
    const artIds = (v) => Array.isArray(v) && v.length && v.length <= 1000 && v.every(Number.isInteger);
    if (p === '/api/artwork/find-all' && body.ids !== undefined) {
      if (!artIds(body.ids)) return json(res, 400, { error: 'Something went wrong in Sift. Reload and try again.' });
      const w = await readState('artwork.json', { items: [] });
      const want = new Set(body.ids);
      const list = w.items.filter((i) => want.has(i.id));
      if (!list.length) return json(res, 404, { error: 'None of those are listed any more.' });
      if (!artwork.findSome(list)) return json(res, 409, { error: 'The search is stopping. Try again in a moment.' });
      audit({ event: 'artwork-find-some', albums: list.length });
      return json(res, 202, { ok: true, albums: list.length });
    }
    if (p === '/api/artwork/find-all') {
      const w = await readState('artwork.json', { items: [] });
      const f = await artwork.read();
      await artwork.prune(await artKeys(w));
      if (!w.items.some((i) => !(f.albums[i.id] && f.albums[i.id].found))) return json(res, 400, { error: 'Every album has been searched already.' });
      if (!artwork.startFind(w.items)) return json(res, 409, { error: 'A search is already running.' });
      audit({ event: 'artwork-find-all', albums: w.items.length });
      return json(res, 202, { ok: true });
    }
    if (p === '/api/artwork/stop') { artwork.stop(); return json(res, 200, { ok: true }); }
    if (p === '/api/artwork/skip') {
      // one album (id) or several (ids)
      if (body.ids !== undefined && !artIds(body.ids)) return json(res, 400, { error: 'Something went wrong in Sift. Reload and try again.' });
      const w = await readState('artwork.json', { items: [] });
      const ids = (body.ids || [body.id]).filter((id) => w.items.some((i) => i.id === id));
      if (!ids.length) return json(res, 404, { error: 'That is no longer listed.' });
      for (const id of new Set(ids)) await artwork.setSkipped(id, body.on !== false);
      return json(res, 200, { ok: true });
    }
    if (p === '/api/artwork/use') {
      // the browser names an album and the index of one of its candidates; the picture is
      // copied into uploads and written by the engine like a dropped one
      const a = await artFor(artKey(body.id));
      if (!a || !Number.isInteger(body.n)) return json(res, 404, { error: 'That is no longer listed.' });
      if (job && !job.done) return busy();
      const file = await artwork.stage(a.key, body.n, path.join(STATE, 'uploads'));
      if (!file) return json(res, 404, { error: 'That picture has gone. Search again.' });
      const label = `${a.artist} — ${a.title}`;
      audit({ event: 'art', id: a.id, from: 'online', label });
      const j = startJob('art', ['art', String(a.id), file], `Writing artwork: ${label}`);
      if (!j) { await fsp.unlink(file).catch(() => {}); return busy(); }
      return json(res, 202, { job: j.id });
    }
    if (p === '/api/artwork/use-suggested') {
      // the suggestion of each album named, those that have one, as one job
      if (!Array.isArray(body.ids) || !body.ids.length || body.ids.length > 1000 || !body.ids.every(Number.isInteger)) {
        return json(res, 400, { error: 'Something went wrong in Sift. Reload and try again.' });
      }
      if (job && !job.done) return busy();
      const w = await readState('artwork.json', { items: [] });
      const f = await artwork.read();
      const args = [];
      for (const id of new Set(body.ids)) {
        const s = f.albums[id];
        if (!w.items.some((i) => i.id === id) || !s || s.state !== 'suggested' || s.pick == null) continue;
        const file = await artwork.stage(id, s.pick, path.join(STATE, 'uploads'));
        if (file) args.push(String(id), file);
      }
      if (!args.length) return json(res, 400, { error: 'None of those have a suggestion.' });
      audit({ event: 'art-many', albums: args.length / 2 });
      const j = startJob('art-many', ['art-many', ...args], `Writing artwork into ${args.length / 2} album${args.length === 2 ? '' : 's'}`);
      if (!j) { for (let k = 1; k < args.length; k += 2) await fsp.unlink(args[k]).catch(() => {}); return busy(); }
      return json(res, 202, { job: j.id });
    }
    if (p === '/api/check') {
      const j = startJob('check', ['check'], 'Checking for new arrivals');
      return j ? json(res, 202, { job: j.id }) : busy();
    }
    if (p === '/api/undo') {
      const b = await readState('bin.json', { entries: [] });
      const entry = b.entries.find((e) => e.id === body.entry);
      if (!entry) return json(res, 404, { error: 'That entry has gone from the bin.' });
      audit({ event: 'undo', entry: entry.id, label: entry.label });
      const j = startJob('undo', ['undo', entry.id], `Undo: ${entry.label}`);
      return j ? json(res, 202, { job: j.id }) : busy();
    }
    if (p === '/api/settings') {
      const days = body.retention_days;
      if (!Number.isInteger(days) || days < 0 || days > 3650) return json(res, 400, { error: BAD });
      const next = { ...(await readState('settings.json', {})), retention_days: days || null };
      await writeDurable(path.join(STATE, 'settings.json'), JSON.stringify(next));
      audit({ event: 'settings', retention_days: days });
      return json(res, 200, { ok: true });
    }
    if (p === '/api/bin/empty') {
      // the one delete in the app: CSRF plus the password again at press time, which
      // shares the sign-in lockout so a stolen session can't guess the password
      if (!auth.startAttempt(req.socket.remoteAddress)) return json(res, 429, { error: 'Too many attempts. Wait 5 minutes.' });
      await new Promise((r) => setTimeout(r, 500));
      if (typeof body.password !== 'string' || !auth.verifyPassword(body.password, a)) {
        audit({ event: 'empty-denied', ip: req.socket.remoteAddress });
        return json(res, 401, { error: 'Wrong password.' });
      }
      auth.clearFailures(req.socket.remoteAddress);
      // only what the page showed when it asked: anything binned since (a job, the shell,
      // another tab) would otherwise go too, uncounted in the size the question gave
      const shown = body.shown;
      if (!Array.isArray(shown) || shown.length > 10000 || !shown.every((x) => typeof x === 'string' && /^[\w-]{1,40}$/.test(x))) {
        return json(res, 400, { error: BAD });
      }
      const now = (await readState('bin.json', { entries: [] })).entries.map((e) => e.id);
      if (now.length !== shown.length || !now.every((x) => shown.includes(x))) {
        return json(res, 409, { error: 'The bin has changed since this page was drawn. Look again, then empty it.' });
      }
      const days = (await readState('settings.json', {})).retention_days;
      if (body.older && !days) return json(res, 400, { error: 'Choose how long to keep bin entries first.' });
      audit({ event: 'empty-bin', older: body.older ? days : undefined });
      const j = body.older
        ? startJob('empty-bin', ['empty-bin', String(days)], `Emptying bin entries older than ${days} days`)
        : startJob('empty-bin', ['empty-bin'], 'Emptying the bin');
      return j ? json(res, 202, { job: j.id }) : busy();
    }
  }

  return json(res, 404, { error: 'not found' });
}

// ---- start -----------------------------------------------------------------

fs.mkdirSync(STATE, { recursive: true });

// spectrograms are only a cache: drop any not looked at in 30 days, at start and daily
async function pruneSpectra() {
  const cut = Date.now() - 30 * 86400000;
  for (const name of await fsp.readdir(SPECTRA).catch(() => [])) {
    const p = path.join(SPECTRA, name);
    const st = await fsp.stat(p).catch(() => null);
    if (st && st.isFile() && st.mtimeMs < cut) await fsp.unlink(p).catch(() => {});
  }
}
pruneSpectra();
// added.json entries from before stored ids get theirs written in once, here, not at the next change
readState('added.json', []).then((list) => list.some((e) => !e.id) &&
  execFile(PYTHON, [path.join(__dirname, 'bin', 'added.py'), 'ids'], { timeout: 30000 }, (err, out, errOut) => {
    if (out) console.log(`[sift] ${out.trim()}`);
    if (err) console.error('[sift] added.py ids failed:', (errOut || err.message).trim());
  }), () => {});
if (process.env.SIFT_NO_ROON !== '1') roon.start();
setInterval(pruneSpectra, 86400000).unref();
for (const host of HOSTS) {
  const server = http.createServer((req, res) => {
    handle(req, res).catch((e) => {
      if (e instanceof BadBody) return json(res, 400, { error: e.message });
      console.error('[sift]', e);
      if (!res.headersSent) json(res, 500, { error: 'Something went wrong in Sift. Try again.' });
      else res.end();
    });
  });
  // at boot the tailnet address turns up a few seconds after we start: wait for it here,
  // since a user unit can't order itself after tailscaled
  let told = false;
  server.on('error', (e) => {
    if (e.code !== 'EADDRNOTAVAIL') throw e;
    if (!told) { console.log(`[sift] ${host} not up yet, waiting for it`); told = true; }
    setTimeout(() => server.listen(PORT, host), 2000);
  });
  server.listen(PORT, host, () => console.log(`[sift] listening on ${host}:${PORT}`));
}
