// Server tests: auth, CSRF, what reaches the browser, audio confinement, and that the
// engine is only ever run with an id and a known decision. The engine is a stub here.
import http from 'node:http';
import { spawn, execFileSync } from 'node:child_process';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const T = fs.mkdtempSync(path.join(os.tmpdir(), 'sift-srv-'));
const STATE = path.join(T, 'state');
const MUSIC = path.join(T, 'music');
// a free port, so two runs at once don't collide
const X = '00000000-0000-4000-8000-00000000000a', Y = '00000000-0000-4000-8000-00000000000b', Z = '00000000-0000-4000-8000-00000000000c';
const PORT = await new Promise((ok) => { const s = net.createServer().listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => ok(p)); }); });
fs.mkdirSync(STATE, { recursive: true });
fs.mkdirSync(path.join(MUSIC, 'Art/Alb'), { recursive: true });
fs.writeFileSync(path.join(MUSIC, 'Art/Alb/01.flac'), Buffer.alloc(10000, 7));
fs.writeFileSync(path.join(T, 'secret.flac'), 'secret');
fs.symlinkSync(path.join(T, 'secret.flac'), path.join(MUSIC, 'Art/Alb/link.flac'));
execFileSync('ffmpeg', ['-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=2', path.join(MUSIC, 'Art/Alb/tone.flac')]);

// the engine stub records its argv, and runs for a moment so a second job can collide
const stub = path.join(T, 'engine.sh');
fs.writeFileSync(stub, `#!/bin/sh\necho "$@" >> ${T}/calls\necho "can't: '/secret/job/a b.flac' missing: /secret/job/x" >&2\nsleep 1\n`, { mode: 0o755 });

fs.writeFileSync(path.join(STATE, 'queue.json'), JSON.stringify({
  checked: new Date().toISOString(),
  items: [{
    id: 1, artist: 'Art', title: 'Alb', queue: 'ready', reasons: ['r'], allowed: ['keep_flac', 'refetch', 'watch'], reorder: true,
    flac: { tracks: [{ name: '01.flac', secs: 3, fmt: '16-bit / 44.1 kHz', _path: '/secret/nested' }, { name: 'x' }, { name: 'link' }] },
    mp3: null, pairs: [], cover: false,
    _do: { flac_dir: '/secret/dir' },
    _files: { flac: [path.join(MUSIC, 'Art/Alb/01.flac'), '/etc/passwd', path.join(MUSIC, 'Art/Alb/link.flac')], mp3: [] },
  }, {
    id: 2, artist: 'Two', title: 'Tone', queue: 'suspect', releases: [{ release: X }, { release: Y }], source: { user: 'baduser', albums: 1, bad: 1, blocked: false }, reasons: ['r'], allowed: ['keep_mp3', 'refetch', 'watch'],
    suspect: { low: 1, of: 1, hz: 16000, mp3_hz: null },
    flac: { tracks: [{ name: 'tone.flac', cutoff: 16000, lufs: -20 }] }, mp3: null, pairs: [], cover: false,
    _do: { flac_dir: '/secret/two' }, _files: { flac: [path.join(MUSIC, 'Art/Alb/tone.flac')], mp3: [] },
  }, {
    id: 8, artist: 'Lone', title: 'Single', queue: 'ready', status: 'no_mp3', reasons: ['No MP3 of this album to replace'],
    allowed: ['keep_flac', 'refetch', 'watch'],
    flac: { tracks: [{ name: '01.flac' }] }, mp3: null, pairs: [], cover: false,
    _do: { flac_dir: '/secret/lone' }, _files: { flac: [path.join(MUSIC, 'Art/Alb/01.flac')], mp3: [] },
  }, {
    id: 6, artist: 'Dup', title: 'Both', queue: 'dupes', dupe: true, reasons: ['r'], allowed: ['keep_flac', 'keep_mp3'],
    flac: { tracks: [{ name: 'a.flac' }, { name: 'b.flac' }] }, mp3: { tracks: [{ name: 'a.mp3' }] }, pairs: [], cover: false,
    _do: { kind: 'dupe' }, _files: { flac: [path.join(MUSIC, 'Art/Alb/01.flac'), '/secret/elsewhere/b.flac'], mp3: [path.join(MUSIC, 'Art/Alb/a.mp3')] },
  }],
}));
fs.writeFileSync(path.join(STATE, 'soularr-wanted.json'), JSON.stringify({ checked: new Date().toISOString(),
  items: [{ id: 4242, artist: 'Wanted One', title: 'Still Out There', year: '1999', type: 'EP', cover: true, _pic: '/secret' }] }));
fs.writeFileSync(path.join(STATE, 'downloads.json'), JSON.stringify({ checked: new Date().toISOString(), items: [{
  id: 700000001, name: 'Fresh', artist: 'Someone', title: 'Found It', kind: 'flac', inst: 'flac', busy: false, cover: false,
  blocked: 'Lidarr-FLAC advises against it: Has missing tracks', allowed: ['import_anyway', 'release', 'bin', 'keep', 'keep_find'], force_ok: true, damaged: 0,
  tracks: [{ name: '01.flac', secs: 3, fmt: '16-bit / 44.1 kHz' }, { name: 'x' }], seconds: 3, bytes: 10000, first_seen: '2026-09-29T14:00:00',
  source: { user: 'seeder', when: '2026-09-29T13:00:00' }, add: null, releases: [{ release: 'r-a', title: 'A', tracks: 1, selected: true }, { release: 'r-b', title: 'B', tracks: 2, selected: false }],
  lidarr: { error: null, artist: 'Someone', title: 'Found It', album_id: 9, artist_id: 3, albums: 1, unmapped: 0, rejections: ['Has missing tracks'],
    release: { title: 'A', tracks: 1 }, files: [{ mapped: true, tracks: '1 T', why: ['Has missing tracks'] }, { mapped: true, tracks: '2 T', why: [] }],
    _rows: [{ path: '/secret/container/01.flac' }] },
  _dir: path.join(MUSIC, 'Art/Alb'), _files: [path.join(MUSIC, 'Art/Alb/01.flac'), '/etc/passwd'],
}] }));
// one library album with no artwork, searched, with two pictures found
const ART = 612345678, KEYA = 'a'.repeat(40), KEYB = 'b'.repeat(40);
fs.writeFileSync(path.join(STATE, 'artwork.json'), JSON.stringify({ checked: new Date().toISOString(), items: [
  { id: ART, artist: 'Bare', title: 'One', folder: 'One (2020)', year: '2020', n: 2, rg: null, release: null, first_seen: '2026-10-16T10:00:00', _dir: '/secret/FLAC/Bare/One (2020)' },
  { id: ART + 1, artist: 'Plain', title: 'Two', folder: 'Two', year: '', n: 1, first_seen: '2026-10-16T10:00:00', _dir: '/secret/FLAC/Plain/Two' }],
  albums: { '/secret/FLAC/Bare/One (2020)': { sig: [2, 1, 1], art: false } } }));
fs.mkdirSync(path.join(STATE, 'artwork/cand'), { recursive: true });
fs.writeFileSync(path.join(STATE, 'artwork/cand', `${KEYA}.jpg`), Buffer.from([0xff, 0xd8, 0xff, 0xd9]));
fs.writeFileSync(path.join(STATE, 'artwork/cand', `${KEYB}.png`), Buffer.from([0x89, 0x50]));
fs.writeFileSync(path.join(STATE, 'artwork/found.json'), JSON.stringify({ albums: { [ART]: {
  found: '2026-10-16T10:00:00Z', state: 'suggested', pick: 0, small: 1,
  cands: [{ key: KEYA, ext: 'jpg', w: 1200, h: 1200, source: 'Cover Art Archive', album: 'One', artist: 'Bare', sure: true, same: true },
    { key: KEYB, ext: 'png', w: 3000, h: 3000, source: 'Apple', album: 'One', artist: 'Bare', sure: false, same: true }] } } }));
fs.writeFileSync(path.join(STATE, 'bin.json'), JSON.stringify({ entries: [
  { id: 'b1', at: '2026-09-10T10:00:00', decision: 'keep_flac', album_id: 5, label: 'In — Bin', bytes: 100, ops: [{ op: 'move', from: '/secret/from', to: '/secret/to' }] }] }));
fs.writeFileSync(path.join(STATE, 'history.json'), JSON.stringify({
  emptied: [{ at: '2026-09-12T10:00:00', bytes: 5e9, entries: [{ id: 'e1', at: '2026-09-09T10:00:00', decision: 'keep_mp3', label: 'Gone — Album', bytes: 5e9 }] }],
  undone: [{ id: 'u1', at: '2026-09-08T10:00:00', decision: 'keep_flac', label: 'Undone — Album', undone: '2026-09-08T11:00:00' }],
}));
fs.writeFileSync(path.join(STATE, 'audit.log'), [
  { label: 'Broke — Album', output: "rsync '/secret/music/Broke/Album': (2 left)\n" },
  { label: 'Guns — Appetite', output: "File exists: \"/secret/Guns N' Roses/Appetite\"\n" },
  { label: 'Dst — Path', output: 'rsync dst:/secret/dst/x failed\n' },
  { label: 'Deluxe — Album', output: '/secret/Art/Album (Deluxe)/01.flac: bad\n' },
  { label: 'Its — Album', output: "open '/secret/a/It's/b.flac': denied\n" },
].map((e) => JSON.stringify({ at: '2026-09-11T10:00:00Z', event: 'job-done', kind: 'keep_flac', ok: false, ...e }) + '\n').join(''));

// a server already on the port (another run) would answer in our place, and every check
// would be made against it
const taken = await new Promise((ok) => {
  const sock = net.connect(PORT, '127.0.0.1', () => { sock.destroy(); ok(true); });
  sock.on('error', () => ok(false));
});
if (taken) {
  console.error(`port ${PORT} is already in use, perhaps by another test run`);
  fs.rmSync(T, { recursive: true, force: true });
  process.exit(1);
}
const server = spawn(process.execPath, [path.join(ROOT, 'server.js')], {
  env: { ...process.env, PORT: String(PORT), HOSTS: '127.0.0.1', SIFT_STATE: STATE,
    SIFT_AUTH_FILE: path.join(T, 'auth.json'), SIFT_PYTHON: stub, SIFT_ARTWORK_AUTO: '0', SIFT_AUDIO_ROOTS: MUSIC, SIFT_NO_ROON: '1' },
  stdio: 'ignore',
});

let failures = 0;
const check = (cond, what) => { console.log(`${cond ? '  ok  ' : '  FAIL'} ${what}`); if (!cond) failures++; };
const base = `http://127.0.0.1:${PORT}`;
let jar = '';
async function req(p, { method = 'GET', body, csrf, headers = {} } = {}) {
  const r = await fetch(base + p, {
    method, redirect: 'manual',
    headers: { ...(jar ? { Cookie: jar } : {}), ...(body ? { 'Content-Type': 'application/json' } : {}),
      ...(csrf ? { 'X-CSRF': csrf } : {}), ...headers },
    body: body ? JSON.stringify(body) : undefined,
  });
  const set = r.headers.get('set-cookie');
  if (set) jar = set.split(';')[0];
  return r;
}

for (let i = 0; i < 50; i++) {
  try { await fetch(base + '/api/auth/status'); break; } catch { await new Promise((r) => setTimeout(r, 100)); }
}

try {
  console.log('signed out');
  check((await req('/api/state')).status === 401, 'state needs a session');
  check((await req('/api/added')).status === 401 && (await req('/api/added/cover/0')).status === 401, 'Recently added needs a session');
  check((await req('/api/audio/1/flac/0')).status === 401, 'audio needs a session');
  check((await req('/app')).status === 302, 'app redirects to sign-in');
  check((await req('/api/state', { headers: { Cookie: 'sift_sid=%' } })).status === 401, 'a malformed cookie is no session, not a server error');

  console.log('password');
  check((await req('/api/auth/setup', { method: 'POST', body: { password: 'a-long-evil-password' }, headers: { 'Content-Type': 'text/plain' } })).status === 403,
    'setup refuses a body that is not JSON, as a form on another site would send');
  check((await req('/api/auth/setup', { method: 'POST', body: { password: 'a-long-evil-password' }, headers: { Origin: 'http://evil.example' } })).status === 403,
    'and one from another origin');
  check((await req('/api/auth/setup', { method: 'POST', body: { password: 'short' } })).status === 400, 'short password refused');
  check((await req('/api/auth/setup', { method: 'POST', body: { password: 'a-long-test-password' } })).status === 200, 'first setup works');
  jar = '';
  check((await req('/api/auth/setup', { method: 'POST', body: { password: 'another-long-password' } })).status === 409, 'setup cannot run twice');
  check((await req('/api/auth/login', { method: 'POST', body: { password: 'wrong-password-here' } })).status === 401, 'wrong password refused');
  check((await req('/api/auth/login', { method: 'POST', body: { password: 'a-long-test-password' } })).status === 200, 'right password signs in');
  let { csrf } = await (await req('/api/csrf')).json();

  console.log('nothing private reaches the browser');
  const st = await (await req('/api/state')).text();
  const al = await (await req('/api/album/1')).text();
  check(!st.includes('_do') && !st.includes('_files') && !st.includes(MUSIC), 'state carries no paths');
  check(!al.includes('_do') && !al.includes('_files') && !al.includes('/secret/dir'), 'album carries no paths');
  check(!al.includes('_path') && !al.includes('/secret/nested'), 'nor any nested _ key');
  const dup = await (await req('/api/album/6')).json();
  const base = path.basename(MUSIC);
  check(dup.paths && dup.paths.flac[0] === `${base}/Art/Alb/01.flac` && dup.paths.mp3[0] === `${base}/Art/Alb/a.mp3`,
    'a library duplicate shows each file inside its music folder');
  check(dup.paths.flac[1] === null && !JSON.stringify(dup).includes(MUSIC) && !JSON.stringify(dup).includes('/secret'),
    'never an absolute path, nor a file outside the music folders');
  const alj = JSON.parse(al);
  check(alj.paths && alj.paths.flac.every((f) => f === null || !f.startsWith('/')), 'other albums carry the same relative paths, never absolute');
  const wrongHost = await new Promise((ok) => http.get({ host: '127.0.0.1', port: PORT, path: '/api/auth/status', headers: { Host: 'evil.example' } },
    (r) => { r.resume(); ok(r.statusCode); }));
  check(wrongHost === 421, 'a request for another host name is refused');
  const stj = JSON.parse(st);
  check(stj.items[1].suspect.hz === 16000 && stj.items[1].allowed.includes('keep_mp3'), 'state carries the suspect flag and allowed decisions');

  console.log('history');
  const hist = await (await req('/api/history')).json();
  const outcomes = hist.events.map((e) => `${e.label}:${e.outcome}`);
  check(['In — Bin:bin', 'Gone — Album:emptied', 'Undone — Album:undone', 'Broke — Album:failed'].every((x) => outcomes.includes(x)),
    `history joins the bin, what left it and failed jobs (${outcomes.join(', ')})`);
  check(hist.totals.flac === 1 && hist.totals.mp3 === 1 && hist.totals.freed === 5e9, 'totals count the bin and emptied, not undone');
  check(!JSON.stringify(hist).includes('/secret'), 'history carries no paths');
  const why = (label) => hist.events.find((e) => e.label === label).error;
  check(why('Broke — Album') === "rsync '…': (2 left)", 'a failed job says why, without the path');
  check(why('Guns — Appetite') === 'File exists: "…"' && why('Dst — Path') === 'rsync dst:…',
    `with a double-quoted path holding an apostrophe, or one straight after a colon (${why('Guns — Appetite')} | ${why('Dst — Path')})`);
  check(why('Deluxe — Album') === '…: bad' && why('Its — Album') === "open '…': denied",
    `with brackets in the path, or an apostrophe in a single-quoted one (${why('Deluxe — Album')} | ${why('Its — Album')})`);

  console.log('spectrograms');
  let sp = await req('/api/spectrum/2/flac/0');
  check(sp.status === 200 && sp.headers.get('content-type') === 'image/png' && (await sp.arrayBuffer()).byteLength > 1000, 'a spectrogram is drawn');
  check(fs.readdirSync(path.join(STATE, 'spectra')).filter((f) => f.endsWith('.png') && !f.includes('tmp')).length === 1, 'and kept');
  check((await req('/api/spectrum/1/flac/1')).status === 404, 'not for a path outside the music folders');
  check((await req('/api/spectrum/1/flac/2')).status === 404, 'nor through a symlink');
  check((await req('/api/spectrum/2/mp3/0')).status === 404, 'nor for a track that is not there');
  check((await req('/api/cover/1/flac')).status === 404 && (await req('/api/cover/1/wav')).status === 404, 'side covers only by side name');
  // what sits behind an album's track number can change (a re-fetched copy keeps the id), so
  // the browser asks each time and is told "not modified" only while the file is the same
  const tag = (await req('/api/spectrum/2/flac/0')).headers;
  check(tag.get('cache-control') === 'private, no-cache' && tag.get('etag'), 'a spectrogram is kept by the browser, but checked each time');
  check((await req('/api/spectrum/2/flac/0', { headers: { 'If-None-Match': tag.get('etag') } })).status === 304, 'and is not sent again while its file is the same');
  const tone = path.join(MUSIC, 'Art/Alb/tone.flac');
  fs.utimesSync(tone, new Date(), new Date(Date.now() - 86400000));
  sp = await req('/api/spectrum/2/flac/0', { headers: { 'If-None-Match': tag.get('etag') } });
  check(sp.status === 200 && sp.headers.get('etag') !== tag.get('etag'), 'but is, once a different file sits at that number');
  fs.mkdirSync(path.join(STATE, 'covers'), { recursive: true });
  fs.writeFileSync(path.join(STATE, 'covers', '1.jpg'), 'one');
  const ctag = (await req('/api/cover/1')).headers.get('etag');
  check((await req('/api/cover/1', { headers: { 'If-None-Match': ctag } })).status === 304, 'a cover too');
  fs.writeFileSync(path.join(STATE, 'covers', '1.jpg'), 'new artwork');
  check((await req('/api/cover/1', { headers: { 'If-None-Match': ctag } })).status === 200, 'until new artwork is written');
  const atag = (await req('/api/audio/2/flac/0')).headers;
  check(atag.get('cache-control') === 'private, no-cache' && (await req('/api/audio/2/flac/0', { headers: { 'If-None-Match': atag.get('etag') } })).status === 304,
    'and audio');

  console.log('audio');
  let r = await req('/api/audio/1/flac/0', { headers: { Range: 'bytes=100-199' } });
  check(r.status === 206 && r.headers.get('content-range') === 'bytes 100-199/10000'
    && (await r.arrayBuffer()).byteLength === 100, 'range request served');
  check((await req('/api/audio/1/flac/1')).status === 404, 'a queued path outside the music folders is refused');
  check((await req('/api/audio/1/flac/2')).status === 404, 'a symlink out of the music folders is refused');
  check((await req('/api/audio/1/flac/9')).status === 404, 'an index past the end is refused');
  check((await req('/api/audio/3/flac/0')).status === 404, 'an album not in the queue is refused');

  console.log('decisions are staged');
  const stagedNow = async () => (await (await req('/api/state')).json()).staged;
  const lastCall = () => { try { return fs.readFileSync(path.join(T, 'calls'), 'utf8').trim().split('\n').pop(); } catch { return ''; } };
  check((await req('/api/decide', { method: 'POST', body: { id: 1, decision: 'keep_flac' } })).status === 403, 'no CSRF token, refused');
  check((await req('/api/decide', { method: 'POST', body: { id: 1, decision: 'rm -rf' }, csrf })).status === 400, 'unknown decision refused');
  check((await req('/api/decide', { method: 'POST', body: { id: 1, decision: 'keep_mp3' }, csrf })).status === 400, 'decision the album does not allow refused');
  check((await req('/api/decide', { method: 'POST', body: { id: 1, decision: 'bin_album' }, csrf })).status === 400, 'Put in the bin only for Library health');
  check((await req('/api/decide', { method: 'POST', body: { id: '1; ls', decision: 'keep_flac' }, csrf })).status === 400, 'non-numeric id refused');
  check((await req('/api/decide', { method: 'POST', body: { id: 7, decision: 'keep_flac' }, csrf })).status === 404, 'album not in queue refused');
  r = await req('/api/decide', { method: 'POST', body: { id: 1, decision: 'keep_flac' }, csrf });
  check(r.status === 200 && (await r.json()).staged === 1, 'an allowed decision is staged');
  await new Promise((res) => setTimeout(res, 300));
  check(!fs.existsSync(path.join(T, 'calls')), 'and the engine is not run');
  let sg = await stagedNow();
  check(sg.length === 1 && sg[0].id === 1 && sg[0].decision === 'keep_flac', 'state lists the staged decision');

  console.log('releases');
  check((await req('/api/decide', { method: 'POST', body: { id: 2, decision: 'refetch', release: 2 }, csrf })).status === 400, 'a release past the list refused');
  check((await req('/api/decide', { method: 'POST', body: { id: 2, decision: 'refetch', release: 'rel-a' }, csrf })).status === 400, 'a release given by name refused');
  check((await req('/api/decide', { method: 'POST', body: { id: 2, decision: 'keep_mp3', release: 1 }, csrf })).status === 400, 'a release only goes with a re-fetch');
  check((await req('/api/decide', { method: 'POST', body: { id: 2, decision: 'refetch', release: 1 }, csrf })).status === 200, 'a release by index is staged');
  sg = await stagedNow();
  check(sg.length === 2 && sg.find((e) => e.id === 2).decision === 'refetch', 'beside the first');

  console.log('watching runs at once');
  check((await req('/api/decide', { method: 'POST', body: { id: 1, decision: 'watch_on' }, csrf })).status === 202, 'watch starts a job');
  await new Promise((res) => setTimeout(res, 1500));
  check(lastCall().endsWith('resolve 1 watch_on'), 'engine ran with id and decision only');

  console.log('block a user');
  check((await req('/api/block', { method: 'POST', body: { id: 1 }, csrf })).status === 400, 'no user to block, refused');
  check((await req('/api/block', { method: 'POST', body: { id: 2, user: 'x' } })).status === 403, 'needs CSRF');
  check((await req('/api/block', { method: 'POST', body: { id: 2, user: 'someone-else' }, csrf })).status === 202, 'blocks by album id');
  await new Promise((res) => setTimeout(res, 1500));
  check(lastCall().endsWith('block-user 2'), 'the name never reaches the engine from the browser');

  console.log('several albums');
  check((await req('/api/decide-many', { method: 'POST', body: { decision: 'keep_flac', ids: [1] } })).status === 403, 'no CSRF token, refused');
  check((await req('/api/decide-many', { method: 'POST', body: { decision: 'watch_on', ids: [1] }, csrf })).status === 400, 'only the three decisions');
  check((await req('/api/decide-many', { method: 'POST', body: { decision: 'keep_mp3', ids: ['1; ls'] }, csrf })).status === 400, 'ids must be integers');
  check((await req('/api/decide-many', { method: 'POST', body: { decision: 'keep_mp3', ids: [1, 99] }, csrf })).status === 400, 'refused when no album allows it');
  r = await req('/api/decide-many', { method: 'POST', body: { decision: 'refetch', ids: [2, 1, 99, 2] }, csrf });
  check(r.status === 200 && (await r.json()).staged === 2, 'albums that allow it are staged');
  sg = await stagedNow();
  check(sg.length === 2 && sg.every((e) => e.decision === 'refetch' && e.release === null), 'replacing what each had staged, release and all');
  r = await req('/api/approve-ready', { method: 'POST', body: {}, csrf });
  check(r.status === 200 && (await stagedNow()).find((e) => e.id === 1).decision === 'keep_flac', 'Approve all ready stages Keep FLAC');
  check((await r.json()).staged === 1 && !(await stagedNow()).some((e) => e.id === 8),
    'and leaves out the ready album with no MP3 to replace');
  check((await req('/api/decide', { method: 'POST', body: { id: 8, decision: 'keep_flac' }, csrf })).status === 200
    && (await stagedNow()).some((e) => e.id === 8), 'which can still be staged on its own');
  await req('/api/unstage', { method: 'POST', body: { ids: [8] }, csrf });

  console.log('unstaging and approving');
  check((await req('/api/unstage', { method: 'POST', body: { ids: ['2'] }, csrf })).status === 400, 'unstage takes integer ids');
  check((await req('/api/unstage', { method: 'POST', body: { ids: [2] }, csrf })).status === 200
    && (await stagedNow()).map((e) => e.id).join() === '1', 'unstaging drops just that album');
  await req('/api/decide', { method: 'POST', body: { id: 2, decision: 'refetch', release: 1 }, csrf });   // release 'y'
  // a check rebuilds the queue and Lidarr lists the releases in another order: 'y' is first now
  const queueFile = path.join(STATE, 'queue.json');
  const queueBefore = fs.readFileSync(queueFile, 'utf8');
  const reordered = JSON.parse(queueBefore);
  reordered.items.find((i) => i.id === 2).releases = [{ release: Y }, { release: Z }, { release: X }];
  fs.writeFileSync(queueFile, JSON.stringify(reordered));
  check((await req('/api/apply-staged', { method: 'POST', body: { ids: [1] } })).status === 403, 'approving needs CSRF');
  check((await req('/api/apply-staged', { method: 'POST', body: { ids: [99] }, csrf })).status === 400, 'approving something not staged is refused');
  check((await req('/api/apply-staged', { method: 'POST', body: { ids: [2, '1; ls'] }, csrf })).status === 400, 'approve takes integer ids');
  r = await req('/api/apply-staged', { method: 'POST', body: { ids: [2, 1] }, csrf });
  check(r.status === 202 && (await r.json()).n === 2, 'approving starts one job');
  await new Promise((res) => setTimeout(res, 1500));
  check(new RegExp(`apply-staged (1:keep_flac,2:refetch:${Y}|2:refetch:${Y},1:keep_flac)$`).test(lastCall()),
    `the engine gets what was staged, from the server, as the release's MBID, so it can't name another one (${lastCall()})`);
  fs.writeFileSync(queueFile, queueBefore);
  check((await stagedNow()).length === 0, 'and the staged list is empty');
  await req('/api/decide', { method: 'POST', body: { id: 1, decision: 'keep_flac' }, csrf });
  await req('/api/decide', { method: 'POST', body: { id: 2, decision: 'keep_mp3' }, csrf });
  check((await req('/api/apply-staged', { method: 'POST', body: { ids: [1] }, csrf })).status === 202
    && (await stagedNow()).map((e) => e.id).join() === '2', 'approving some leaves the rest staged');
  check((await req('/api/apply-staged', { method: 'POST', body: { ids: [2] }, csrf })).status === 409
    && (await stagedNow()).map((e) => e.id).join() === '2', 'and a second approval while one runs is refused, keeping its album staged');
  await new Promise((res) => setTimeout(res, 1500));
  await req('/api/unstage', { method: 'POST', body: { ids: [2] }, csrf });

  console.log('track tools');
  await new Promise((res) => setTimeout(res, 200));
  check((await req('/api/track', { method: 'POST', body: { id: 1, tool: 'bin_track', f: 5 }, csrf })).status === 400, 'track index past the end refused');
  check((await req('/api/track', { method: 'POST', body: { id: 1, tool: 'bin_track', f: '0; rm' }, csrf })).status === 400, 'non-integer index refused');
  check((await req('/api/track', { method: 'POST', body: { id: 1, tool: 'reorder', order: [0, 0, 1] }, csrf })).status === 400, 'order repeating a track refused');
  check((await req('/api/track', { method: 'POST', body: { id: 1, tool: 'one_album', on: true }, csrf })).status === 400, 'one album refused when the folder holds no other album');
  check((await req('/api/track', { method: 'POST', body: { id: 1, tool: 'reorder', order: [2, 0, 1] }, csrf })).status === 202, 'a valid reorder starts a job');
  await new Promise((res) => setTimeout(res, 1500));
  const last = fs.readFileSync(path.join(T, 'calls'), 'utf8').trim().split('\n').pop();
  check(last.endsWith('reorder 1 2,0,1'), 'engine gets the order as integers only');

  console.log('bin');
  check((await req('/api/undo', { method: 'POST', body: { entry: '../../etc' }, csrf })).status === 404, 'unknown bin entry refused');
  check((await req('/api/bin/empty', { method: 'POST', body: { password: 'nope' }, csrf })).status === 401, 'emptying needs the password');
  check((await req('/api/bin/empty', { method: 'POST', body: { password: 'a-long-test-password' } })).status === 403, 'and a CSRF token');
  const shown = (await (await req('/api/state')).json()).bin.map((e) => e.id);
  check((await req('/api/bin/empty', { method: 'POST', body: { password: 'a-long-test-password', older: true, shown }, csrf })).status === 400, 'emptying the old part needs a retention setting');
  check((await req('/api/bin/empty', { method: 'POST', body: { password: 'a-long-test-password', shown: [] }, csrf })).status === 409
    && (await req('/api/bin/empty', { method: 'POST', body: { password: 'a-long-test-password' }, csrf })).status === 400,
    'emptying refuses unless the bin is exactly what the page showed');
  check((await req('/api/settings', { method: 'POST', body: { retention_days: '30; rm' }, csrf })).status === 400, 'retention must be a whole number of days');
  check((await req('/api/settings', { method: 'POST', body: { retention_days: 30 }, csrf })).status === 200
    && (await (await req('/api/state')).json()).settings.retention_days === 30, 'retention is saved');
  check((await req('/api/bin/empty', { method: 'POST', body: { password: 'a-long-test-password', older: true, shown }, csrf })).status === 202, 'then the old part can be emptied');
  await new Promise((res) => setTimeout(res, 1500));
  check(fs.readFileSync(path.join(T, 'calls'), 'utf8').trim().split('\n').pop().endsWith('empty-bin 30'), 'with the days from the setting, not the browser');

  console.log('engine output');
  const jobText = JSON.stringify(await (await req('/api/job')).json()) + JSON.stringify(await (await req('/api/history')).json());
  check(jobText.includes("can't") && !jobText.includes('/secret'), 'paths in job output and history are hidden, quoted or not');

  console.log('downloads');
  await new Promise((res) => setTimeout(res, 1500));                   // any earlier job done
  const stdl = await (await req('/api/state')).json();
  check(stdl.downloads.length === 1 && stdl.downloads[0].id === 700000001 && stdl.downloads[0].n === 2 && stdl.downloads[0].source.user === 'seeder'
    && !JSON.stringify(stdl.downloads).includes('/secret') && !JSON.stringify(stdl.downloads).includes(MUSIC) && !JSON.stringify(stdl.downloads).includes('_dir'),
    'state lists each download without paths');
  check(stdl.wanted.length === 1 && stdl.wanted[0].title === 'Still Out There' && !JSON.stringify(stdl.wanted).includes('/secret'),
    "state lists Soularr's wanted albums, and only their names");
  check((await req('/api/unwant', { method: 'POST', body: { id: 99 }, csrf })).status === 400, 'unwant refuses an album not on the wanted list');
  check((await req('/api/want/retry', { method: 'POST', body: { id: 4242 }, csrf })).status === 400, 'Try again refuses an album Soularr is not skipping');
  check((await req('/api/cover/w4242/../../auth')).status === 404, "a wanted album's cover can't reach outside covers");
  fs.writeFileSync(path.join(STATE, 'want-search.json'), JSON.stringify({ id: 1765000000000, items: [
    { artist: 'Fresh Face', title: 'New One', year: '2019', type: 'Album', more: '', note: '', wanted: false, _mbid: 'mb-secret' },
    { artist: 'Kept', title: 'Cover', year: '', type: 'Album', more: '', note: '', wanted: false, _mbid: '0b6b4ba0-d9d4-4d2b-9a9c-5c2c4d1b0a11' }] }));
  fs.mkdirSync(path.join(STATE, 'covers'), { recursive: true });
  fs.writeFileSync(path.join(STATE, 'covers', 's-0b6b4ba0-d9d4-4d2b-9a9c-5c2c4d1b0a11.jpg'), 'jpegbytes');
  const ws = await req('/api/want/search', { method: 'POST', body: { term: '--help\nfresh face' }, csrf });
  const wsr = await ws.json();
  check(ws.status === 200 && wsr.id === 1765000000000 && wsr.items[0].title === 'New One' && !JSON.stringify(wsr).includes('mb-secret'),
    'a search answers with the albums found, and not their MusicBrainz ids');
  check(lastCall().endsWith('want-search help fresh face'), `the engine gets the term as one argument, with no leading dash or control characters (${lastCall()})`);
  const keepSearch = fs.readFileSync(path.join(STATE, 'want-search.json'));
  fs.writeFileSync(path.join(STATE, 'want-search.json'), JSON.stringify({ id: 1, items: [], failed: true }));
  const wf = await req('/api/want/search', { method: 'POST', body: { term: 'daft punk' }, csrf });
  check(wf.status === 502 && /Add the album's title/.test((await wf.json()).error), 'a search Lidarr fails on says to add the title');
  fs.writeFileSync(path.join(STATE, 'want-search.json'), keepSearch);
  check((await req('/api/want/search', { method: 'POST', body: { term: ' ' }, csrf })).status === 400
    && (await req('/api/want/search', { method: 'POST', body: { term: ['x'] }, csrf })).status === 400, 'an empty or non-text search is refused');
  const wc = await req('/api/want/cover/1765000000000/1');
  check(wc.status === 200 && (await wc.text()) === 'jpegbytes', "a search result's cover is served from what was kept");
  const nocover = await req('/api/want/cover/1765000000000/0');
  check(nocover.status === 200 && nocover.headers.get('content-type') === 'image/gif', 'one with no real MusicBrainz id gets the blank picture, and nothing is fetched');
  check((await req('/api/want/cover/1/1')).status === 404 && (await req('/api/want/cover/1765000000000/9')).status === 404,
    'and only a result of the current search is served');

  console.log('recently added');
  check((await (await req('/api/added')).json()).items.length === 0, 'no added.json is an empty list');
  fs.mkdirSync(path.join(MUSIC, 'Hand/Made'), { recursive: true });
  fs.writeFileSync(path.join(MUSIC, 'Hand/Made/back.jpg'), 'back');
  fs.writeFileSync(path.join(MUSIC, 'Hand/Made/Cover.png'), 'pngcover');
  fs.mkdirSync(path.join(T, 'outside'), { recursive: true });
  fs.writeFileSync(path.join(T, 'outside/cover.jpg'), 'secretpic');
  fs.symlinkSync(path.join(T, 'outside'), path.join(MUSIC, 'Hand/Linked'));
  fs.writeFileSync(path.join(STATE, 'added.json'), JSON.stringify([
    { artist: 'Old', title: 'First', date: '2026-10-01T10:00:00', how: 'ledger', mbid: null, _dest: path.join(MUSIC, 'Hand/Made') },
    { artist: 'New', title: 'Latest', date: '2026-12-12T09:00:00', how: 'add', mbid: '0b6b4ba0-d9d4-4d2b-9a9c-5c2c4d1b0a11', _dest: '/secret/FLAC/New/Latest' },
    { artist: 'Mid', title: 'Escapes', date: '2026-11-05T08:00:00', how: 'keep', mbid: null, _dest: path.join(MUSIC, 'Hand/Linked') },
    { artist: 'Far', title: 'Away', date: '2026-11-01T08:00:00', how: 'hand', mbid: null, _dest: path.join(T, 'outside') }]));
  const ad = await req('/api/added');
  const adt = await ad.text(), adj = JSON.parse(adt);
  check(ad.status === 200 && adj.items.map((i) => i.title).join() === 'Latest,Escapes,Away,First', 'added albums come newest first');
  check(!adt.includes('/secret') && !adt.includes(MUSIC) && !adt.includes(T) && !adt.includes('_dest') && !adt.includes('Hand/'),
    'and no path, whole or part, reaches the browser');
  check(adj.items.every((i) => Object.keys(i).sort().join() === 'artist,cover,date,how,id,mbid,title' && /^[0-9a-f]{16}$/.test(i.id) && i.cover === `/api/added/cover/${i.id}`),
    'each has its name, date, how it came, and a cover URL by id');
  // an album whose files have no picture (listed in Missing artwork) carries that album's id, for its No artwork link
  const artFile = path.join(STATE, 'artwork.json'), artClean = fs.readFileSync(artFile, 'utf8');
  fs.writeFileSync(artFile, JSON.stringify({ items: [{ id: 654321, artist: 'New', title: 'Latest', _dir: '/secret/FLAC/New/Latest' }] }));
  const withArt = await req('/api/added'), wat = await withArt.text();
  check(JSON.stringify(JSON.parse(wat).items.map((i) => i.art ?? null)) === '[654321,null,null,null]' && !wat.includes('/secret'),
    'an album in Missing artwork gets its id as art, the rest none, and still no path');
  // the No artwork fix end to end: sift.py art writes cover.jpg and takes the album out of Missing
  // artwork, so the row loses its link and shows the picture; Undo puts both back
  const addedFile = path.join(STATE, 'added.json'), addedClean = fs.readFileSync(addedFile, 'utf8');
  const bareDir = path.join(MUSIC, 'Hand/Bare');
  fs.mkdirSync(bareDir, { recursive: true });
  fs.writeFileSync(addedFile, JSON.stringify([{ artist: 'Bare', title: 'One', date: '2026-12-01T09:00:00', how: 'add', mbid: null, _dest: bareDir }]));
  const bareArt = JSON.stringify({ items: [{ id: 654322, artist: 'Bare', title: 'One', _dir: bareDir }] });
  fs.writeFileSync(artFile, bareArt);
  const bare = async () => { const i = (await (await req('/api/added')).json()).items[0]; const c = await req(i.cover); return [i.art ?? null, c.headers.get('content-type')]; };
  check(JSON.stringify(await bare()) === '[654322,"image/gif"]', 'an album with no picture: its id for the No artwork link, and the blank cover');
  execFileSync('ffmpeg', ['-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=blue:s=300x300', '-frames:v', '1', path.join(bareDir, 'cover.jpg')]);
  fs.writeFileSync(artFile, artClean);
  check(JSON.stringify(await bare()) === '[null,"image/jpeg"]', 'once art has written its cover.jpg, no link, and the new cover is served');
  fs.unlinkSync(path.join(bareDir, 'cover.jpg'));
  fs.writeFileSync(artFile, bareArt);
  check(JSON.stringify(await bare()) === '[654322,"image/gif"]', 'after Undo, the No artwork link and the blank cover are back');
  fs.writeFileSync(addedFile, addedClean);
  fs.writeFileSync(artFile, artClean);
  const ac = await req(adj.items[0].cover);
  check(ac.status === 200 && (await ac.text()) === 'jpegbytes', "one with a MusicBrainz id gets the Cover Art Archive's kept cover");
  const fc = await req(adj.items[3].cover);
  check(fc.status === 200 && fc.headers.get('content-type') === 'image/png' && (await fc.text()) === 'pngcover', 'one without gets its folder picture, cover first');
  // a real folder picture is shrunk to 250 px, kept, and still revalidated by its own ETag
  execFileSync('ffmpeg', ['-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=red:s=1200x1200', '-frames:v', '1', path.join(MUSIC, 'Hand/Made/Cover.png')]);
  const big = fs.statSync(path.join(MUSIC, 'Hand/Made/Cover.png')).size;
  const sc = await req(adj.items[3].cover);
  const sb = Buffer.from(await sc.arrayBuffer());
  fs.writeFileSync(path.join(T, 'small.jpg'), sb);
  const dims = execFileSync('ffprobe', ['-v', 'error', '-show_entries', 'stream=width,height', '-of', 'csv=p=0', path.join(T, 'small.jpg')]).toString().trim();
  check(sc.status === 200 && sc.headers.get('content-type') === 'image/jpeg' && dims === '250,250' && sb.length < big,
    `a large folder cover is sent shrunk to 250 px (${dims}, ${sb.length} of ${big} bytes)`);
  check(fs.readdirSync(path.join(STATE, 'covers')).some((n) => /^f-[0-9a-f]{40}\.jpg$/.test(n)), 'and the small one is kept for next time');
  // several phones asking at once each get the small one, and no half-written file is left behind
  for (const n of fs.readdirSync(path.join(STATE, 'covers'))) if (n.startsWith('f-')) fs.unlinkSync(path.join(STATE, 'covers', n));
  const many = await Promise.all([1, 2, 3, 4].map(() => req(adj.items[3].cover)));
  check(many.every((r) => r.status === 200 && r.headers.get('content-type') === 'image/jpeg'), 'four requests at once all get the shrunk cover');
  check(!fs.readdirSync(path.join(STATE, 'covers')).some((n) => n.includes('.tmp')), 'and leave no temporary file');
  check((await req(adj.items[3].cover, { headers: { 'If-None-Match': sc.headers.get('etag') } })).status === 304, 'and a phone that has it gets Not Modified');
  // a %d in the picture's name is part of its name, not a numbered sequence that finds Cover1.png
  const hand = (n) => path.join(MUSIC, 'Hand/Made', n);
  fs.renameSync(hand('Cover.png'), hand('Cover%d.png'));
  execFileSync('ffmpeg', ['-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=green:s=600x600', '-frames:v', '1', hand('Cover1.png')]);
  fs.writeFileSync(path.join(T, 'pct.jpg'), Buffer.from(await (await req(adj.items[3].cover)).arrayBuffer()));
  const px = execFileSync('ffmpeg', ['-v', 'error', '-i', path.join(T, 'pct.jpg'), '-vf', 'scale=1:1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-']);
  check(px[0] > 200 && px[1] < 60, `a cover named with %d is shrunk from itself, not from Cover1.png (rgb ${[...px]})`);
  fs.unlinkSync(hand('Cover1.png'));
  fs.renameSync(hand('Cover%d.png'), hand('Cover.png'));
  for (const i of [1, 2]) {
    const oc = await req(adj.items[i].cover);
    check(oc.status === 200 && oc.headers.get('content-type') === 'image/gif', `a folder outside the music roots gives the blank picture (${adj.items[i].title})`);
  }
  check((await req('/api/added/cover/0123456789abcdef')).status === 404 && (await req('/api/added/cover/0')).status === 404, 'an unknown id is not found');
  // Play: the id and a zone; with no Roon connected, no zone is awake
  const zn = await req('/api/zones');
  const znj = zn.status === 200 && await zn.json();
  check(znj && Array.isArray(znj.zones) && !znj.zones.length && /can't reach Roon/.test(znj.error), 'with Roon not connected, zones is an empty list and the reason');
  const late = adj.items[0];
  check((await req(`/api/added/play/${late.id}`, { method: 'POST', body: { zone: 'z' } })).status === 403, 'play needs CSRF');
  check((await req('/api/added/play/0123456789abcdef', { method: 'POST', body: { zone: 'z' }, csrf })).status === 404
    && (await req('/api/added/play/0', { method: 'POST', body: { zone: 'z' }, csrf })).status === 404, 'play an unknown id is not found');
  const pl = await req(`/api/added/play/${late.id}`, { method: 'POST', body: { zone: 'z' }, csrf });
  const plj = pl.status === 200 && await pl.json();
  check(plj && plj.result === 'no_zone' && !JSON.stringify(plj).includes('/'), 'with Roon not connected, play says no zone is awake, and no path');
  check(!('_err' in plj) && fs.readFileSync(path.join(STATE, 'audit.log'), 'utf8').split('\n').some((l) => l.includes('"roon-error"') && l.includes(late.id) && l.includes('not connected to Roon')),
    'the zone lookup failure goes to audit.log as roon-error, not to the browser');
  // an Undo takes an album out of the list (two share a date to the second): the others keep their ids
  const all = JSON.parse(fs.readFileSync(path.join(STATE, 'added.json')));
  all.push({ artist: 'Twin', title: 'Same Second', date: late.date, how: 'add', mbid: null, _dest: '/secret/FLAC/Twin/Same' });
  fs.writeFileSync(path.join(STATE, 'added.json'), JSON.stringify(all.filter((e) => e.title !== 'First')));
  const after = (await (await req('/api/added')).json()).items;
  check(adj.items.slice(0, 3).every((i) => after.find((x) => x.title === i.title).id === i.id)
    && new Set(after.map((x) => x.id)).size === after.length, 'ids survive an Undo, and albums added in the same second get different ids');
  check((await req(adj.items[3].cover)).status === 404
    && (await req(`/api/added/play/${adj.items[3].id}`, { method: 'POST', body: { zone: 'z' }, csrf })).status === 404,
    "a removed album's cover and play are not found, never another album's");
  // Undo frees a folder and a later Keep files a different album there: the old id still finds nothing
  const freed = after.find((x) => x.title === 'Latest');
  fs.writeFileSync(path.join(STATE, 'added.json'), JSON.stringify([...JSON.parse(fs.readFileSync(path.join(STATE, 'added.json'))).filter((e) => e.title !== 'Latest'),
    { artist: 'New', title: 'Latest Replacement', date: '2026-12-13T09:00:00', how: 'keep', mbid: null, _dest: '/secret/FLAC/New/Latest' }]));
  const reused = (await (await req('/api/added')).json()).items.find((x) => x.title === 'Latest Replacement');
  check(reused.id !== freed.id && (await req(freed.cover)).status === 404
    && (await req(`/api/added/play/${freed.id}`, { method: 'POST', body: { zone: 'z' }, csrf })).status === 404,
    "an album that reuses a folder freed by Undo gets a new id; the old one finds nothing");
  // an id stored by bin/added.py is the album's for good, even if its name or date is corrected
  const kept = { id: '0123456789abcdef', artist: 'Stored', title: 'Id', date: '2026-12-14T09:00:00', how: 'keep', mbid: null, _dest: '/secret/FLAC/Stored/Id' };
  fs.writeFileSync(path.join(STATE, 'added.json'), JSON.stringify([{ ...kept, title: 'Id (fixed)', date: '2026-12-14T10:00:00' }]));
  const sid = (await (await req('/api/added')).json()).items;
  check(sid.length === 1 && sid[0].id === kept.id && sid[0].cover === `/api/added/cover/${kept.id}`
    && (await req(`/api/added/play/${kept.id}`, { method: 'POST', body: { zone: 'z' }, csrf })).status === 200,
    'a stored id is used as it is, and still finds the album after its title and date change');
  // an entry with no stored id: bin/added.py's legacy_id must give the id the server already shows
  const unpinned = { artist: 'Sigur Rós', title: 'Ágætis byrjun — “Live”', date: '2026-12-01T09:00:00', how: 'hand', mbid: null, _dest: '/secret/FLAC/Sigur Rós/Ágætis' };
  fs.writeFileSync(path.join(STATE, 'added.json'), JSON.stringify([unpinned]));
  const legacy = (await (await req('/api/added')).json()).items[0].id;
  const pinned = execFileSync('python3', ['-c', 'import json,sys; sys.path.insert(0, sys.argv[1]); import added; print(added.legacy_id(json.loads(sys.argv[2])))',
    path.join(ROOT, 'bin'), JSON.stringify(unpinned)], { encoding: 'utf8' }).trim();
  check(legacy === pinned, `legacy_id in bin/added.py matches the server's addedId for a non-ASCII name (${legacy} ${pinned})`);
  fs.writeFileSync(path.join(STATE, 'added.json'), '[{"artist": "half');
  check((await req('/api/added')).status === 500, 'a damaged added.json is an error, not an empty list');
  fs.rmSync(path.join(STATE, 'added.json'));

  check((await req('/api/want/add', { method: 'POST', body: { search: 1, n: 0 }, csrf })).status === 400
    && (await req('/api/want/add', { method: 'POST', body: { search: 1765000000000, n: 2 }, csrf })).status === 400
    && (await req('/api/want/add', { method: 'POST', body: { search: 1765000000000, n: 'mb-x' }, csrf })).status === 400,
    'an add must name the current search and a result in it');
  check((await req('/api/want/add', { method: 'POST', body: { search: 1765000000000, n: 0 }, csrf })).status === 202, 'a result of the current search can be added');
  await new Promise((res) => setTimeout(res, 1500));
  check(lastCall().endsWith('want-add 1765000000000 0'), 'and the engine gets the search and the index, nothing else');
  const dl = await (await req('/api/download/700000001')).json();
  check(!JSON.stringify(dl).includes('/secret') && !JSON.stringify(dl).includes(MUSIC) && dl.paths[0] === 'Alb/01.flac' && dl.paths[1] === null,
    `a download shows each file inside its folder, and nothing for one outside it (${JSON.stringify(dl.paths)})`);
  check((await req('/api/download/700000002')).status === 404, 'a download not listed is 404');
  check((await req('/api/audio/d700000001/flac/0')).status === 200, "a download's track plays from the downloads folder");
  check((await req('/api/audio/d700000001/flac/1')).status === 404 && (await req('/api/audio/d700000001/mp3/0')).status === 404
    && (await req('/api/audio/d700000001/flac/5')).status === 404, 'never a file outside the music folders, an MP3 side, or an index past the end');
  check((await req('/api/download', { method: 'POST', body: { id: 700000001, action: 'bin' } })).status === 403, 'no CSRF token, refused');
  check((await req('/api/download', { method: 'POST', body: { id: 700000001, action: 'rm' }, csrf })).status === 400, 'unknown action refused');
  check((await req('/api/download', { method: 'POST', body: { id: 700000001, action: 'import' }, csrf })).status === 400, 'an action the download does not allow refused');
  check((await req('/api/download', { method: 'POST', body: { id: 700000001, action: 'release', release: 2 }, csrf })).status === 400
    && (await req('/api/download', { method: 'POST', body: { id: 700000001, action: 'release', release: 'r-b' }, csrf })).status === 400, 'a release past the list, or by name, refused');
  check((await req('/api/download', { method: 'POST', body: { id: 700000001, action: 'import_anyway', password: 'wrong-password-here' }, csrf })).status === 401,
    'Import anyway wants the password');
  check((await req('/api/download', { method: 'POST', body: { id: 700000001, action: 'release', release: 1 }, csrf })).status === 202, 'a release by index runs');
  await new Promise((res) => setTimeout(res, 1500));
  check(lastCall().endsWith('download 700000001 release 1'), 'as download ID release N');
  check((await req('/api/download', { method: 'POST', body: { id: 700000001, action: 'import_anyway', password: 'a-long-test-password' }, csrf })).status === 202,
    'Import anyway runs with the password');
  await new Promise((res) => setTimeout(res, 1500));
  check(lastCall().endsWith('download 700000001 import-anyway'), 'as download ID import-anyway');
  for (const [action, word] of [['keep', 'keep'], ['keep_find', 'keep-find']]) {
    const r = await req('/api/download', { method: 'POST', body: { id: 700000001, action }, csrf });
    const body = await r.text();
    await new Promise((res) => setTimeout(res, 1500));
    check(r.status === 202 && lastCall().endsWith(`download 700000001 ${word}`) && !body.includes(MUSIC) && !body.includes('/secret'),
      `${action} runs as download ID ${word}, and its reply holds no path`);
  }

  console.log('artwork');
  await new Promise((res) => setTimeout(res, 1500));
  const art = (id, type, body, token = csrf) => fetch(`http://127.0.0.1:${PORT}/api/art/${id}`, { method: 'POST',
    headers: { Cookie: jar, 'Content-Type': type, ...(token ? { 'X-CSRF': token } : {}) }, body });
  check((await art(1, 'image/png', Buffer.alloc(100, 1), null)).status === 403, 'no CSRF token, refused');
  check((await art(1, 'text/plain', Buffer.alloc(100, 1))).status === 415, 'only a JPEG or PNG');
  check((await art(3, 'image/png', Buffer.alloc(100, 1))).status === 404, 'nothing to write it into, refused');
  check((await art(1, 'image/png', Buffer.alloc(13 * 1024 * 1024, 1))).status === 400, 'too big, refused');
  check((await art(1, 'image/png', Buffer.alloc(100, 1))).status === 202, 'a picture for an album starts the job');
  await new Promise((res) => setTimeout(res, 1500));
  const artCall = lastCall();
  check(/ art 1 .*\/uploads\/1-[a-z0-9]+\.png$/.test(artCall) && fs.existsSync(artCall.split(' ').pop()),
    `as art ID FILE, with the picture saved under the state folder (${artCall})`);
  check((await art(700000001, 'image/jpeg', Buffer.alloc(100, 1))).status === 202, 'and for a download');
  await new Promise((res) => setTimeout(res, 1500));

  console.log('missing artwork');
  const sa = await (await req('/api/state')).json();
  const row = (sa.artwork || []).find((a) => a.id === ART);
  check(row && row.found && row.found.state === 'suggested' && row.found.pick === 0 && row.found.count === 2 && !JSON.stringify(sa.artwork).includes('/secret'),
    'state lists the albums missing artwork, with what was found, and no paths');
  const page = await (await req(`/api/artwork/${ART}`)).text();
  const pj = JSON.parse(page);
  check(pj.cands.length === 2 && pj.cands[1].w === 3000 && pj.cands[0].n === 0 && !page.includes(KEYA) && !page.includes('/secret') && !page.includes('_dir'),
    'an album\'s page has its candidates by index: sizes and sources, no file names or paths');
  const pic = await req(`/api/artwork/${ART}/pic/1`);
  check(pic.status === 200 && pic.headers.get('content-type') === 'image/png', 'a candidate picture is served by index');
  check((await req(`/api/artwork/${ART}/pic/2`)).status === 404 && (await req('/api/artwork/1/pic/0')).status === 404, 'any other index or album, not found');
  check((await req('/api/artwork/use', { method: 'POST', body: { id: ART, n: 1 } })).status === 403, 'using one needs the CSRF token');
  check((await req('/api/artwork/use', { method: 'POST', body: { id: ART, n: 5 }, csrf })).status === 404
    && (await req('/api/artwork/use', { method: 'POST', body: { id: ART, n: '1' }, csrf })).status === 404
    && (await req('/api/artwork/use', { method: 'POST', body: { id: 1, n: 0 }, csrf })).status === 404, 'an index it hasn\'t got, or an album not listed, is refused');
  check((await req('/api/artwork/use', { method: 'POST', body: { id: 'q999999', n: 0 }, csrf })).status === 404
    && (await req('/api/artwork/find', { method: 'POST', body: { id: '../q1' }, csrf })).status === 404
    && (await req('/api/artwork/x1')).status === 404, 'a queue or download key not listed, or anything else, is refused');
  check((await req('/api/artwork/use', { method: 'POST', body: { id: ART, n: 1 }, csrf })).status === 202, 'using one starts the job');
  await new Promise((res) => setTimeout(res, 1500));
  const useCall = lastCall();
  check(new RegExp(` art ${ART} .*/uploads/${ART}-[a-z0-9]+-1\\.png$`).test(useCall) && fs.readFileSync(useCall.split(' ').pop()).equals(Buffer.from([0x89, 0x50])),
    `as art ID FILE, with that candidate copied into uploads (${useCall})`);
  check((await req('/api/artwork/use-suggested', { method: 'POST', body: { ids: ['../x'] }, csrf })).status === 400
    && (await req('/api/artwork/use-suggested', { method: 'POST', body: { ids: [ART + 1] }, csrf })).status === 400, 'Use suggestions wants ids that have one');
  check((await req('/api/artwork/use-suggested', { method: 'POST', body: { ids: [ART, ART + 1, ART] }, csrf })).status === 202, 'and runs one job for them');
  await new Promise((res) => setTimeout(res, 1500));
  const manyCall = lastCall();
  check(new RegExp(` art-many ${ART} \\S+/uploads/${ART}-[a-z0-9]+-0\\.jpg$`).test(manyCall), `as art-many ID FILE, each with its suggestion (${manyCall})`);
  check((await req('/api/artwork/skip', { method: 'POST', body: { id: ART }, csrf })).status === 200
    && (await (await req('/api/state')).json()).artwork.find((a) => a.id === ART).found.state === 'skipped', 'Skip marks it skipped');
  check((await req('/api/artwork/use-suggested', { method: 'POST', body: { ids: [ART] }, csrf })).status === 400, 'and Use suggestions leaves it out');
  await req('/api/artwork/skip', { method: 'POST', body: { id: ART, on: false }, csrf });
  check((await req('/api/artwork/skip', { method: 'POST', body: { ids: [ART, ART + 1], on: true }, csrf })).status === 200
    && (await (await req(`/api/artwork/${ART}`)).json()).state === 'skipped', 'Skip takes several ids at once');
  await req('/api/artwork/skip', { method: 'POST', body: { ids: [ART], on: false }, csrf });
  check((await req('/api/artwork/skip', { method: 'POST', body: { ids: ['x'] }, csrf })).status === 400
    && (await req('/api/artwork/find-all', { method: 'POST', body: { ids: [{}] }, csrf })).status === 400
    && (await req('/api/artwork/find-all', { method: 'POST', body: { ids: [1, 2] }, csrf })).status === 404, 'and ids that are not listed album ids are refused');
  check((await art(ART, 'image/png', Buffer.alloc(100, 1))).status === 202, 'a dropped picture is taken for a Missing artwork album too');
  await new Promise((res) => setTimeout(res, 1500));

  console.log('change password');
  {
    const before = jar;
    const authFile = path.join(T, 'auth.json');
    const was = JSON.parse(fs.readFileSync(authFile, 'utf8'));
    fs.writeFileSync(authFile, JSON.stringify({ ...was, extra: 'kept' }), { mode: 0o600 });
    const change = (body, opts = {}) => req('/api/auth/password', { method: 'POST', body, csrf, ...opts });
    jar = '';
    check((await change({ current: 'a-long-test-password', password: 'a-new-long-password' })).status === 401, 'signed out, refused');
    jar = before;
    check((await change({ current: 'a-long-test-password', password: 'a-new-long-password' }, { csrf: null })).status === 403, 'no CSRF token, refused');
    check((await change({ current: 'wrong-password-here', password: 'a-new-long-password' })).status === 401, 'wrong current password refused');
    check((await change({ current: 'a-long-test-password', password: 'short' })).status === 400, 'too short refused');
    check(JSON.parse(fs.readFileSync(authFile, 'utf8')).hash === was.hash, 'and none of those changed it');
    const r = await change({ current: 'a-long-test-password', password: 'a-new-long-password' });
    check(r.status === 200 && jar !== before && (await req('/api/state')).status === 200, 'changed, and a fresh cookie keeps this device signed in');
    const now = JSON.parse(fs.readFileSync(authFile, 'utf8'));
    check(now.secret === was.secret && now.extra === 'kept' && now.gen === 1 && now.hash !== was.hash
      && (fs.statSync(authFile).mode & 0o777) === 0o600, 'every other field kept, gen raised, still 0600');
    jar = before;
    check((await req('/api/state')).status === 401, 'an older session is now refused');
    jar = '';
    check((await req('/api/auth/login', { method: 'POST', body: { password: 'a-long-test-password' } })).status === 401, 'the old password no longer signs in');
    check((await req('/api/auth/login', { method: 'POST', body: { password: 'a-new-long-password' } })).status === 200, 'the new one does');
    // back to the old password, so the rest of the run is unchanged
    const c = (await (await req('/api/csrf')).json()).csrf;
    check((await req('/api/auth/password', { method: 'POST', body: { current: 'a-new-long-password', password: 'a-long-test-password' }, csrf: c })).status === 200
      && (await req('/api/state')).status === 200, 'and back again');
  }
  csrf = (await (await req('/api/csrf')).json()).csrf;

  console.log('sign out');
  const old = jar;
  check((await req('/api/auth/logout', { method: 'POST' })).status === 403 && (await req('/api/state')).status === 200,
    'signing out needs the CSRF token, so a page on a sibling port can\'t');
  await req('/api/auth/logout', { method: 'POST', csrf });
  jar = old;
  check((await req('/api/state')).status === 401, 'signing out ends the session, even if its cookie is kept');
  check((await req('/api/auth/login', { method: 'POST', body: { password: 'a-long-test-password' } })).status === 200
    && (await req('/api/state')).status === 200, 'and signing in again works');
  const csrf2 = (await (await req('/api/csrf')).json()).csrf;

  console.log('lockout');
  const signedIn = jar;
  const foreign = await Promise.all(Array.from({ length: 15 }, () =>
    req('/api/auth/login', { method: 'POST', body: { password: 'wrong-password-here' }, headers: { 'Content-Type': 'text/plain' } })));
  check(foreign.every((r) => r.status === 403)
    && (await req('/api/auth/login', { method: 'POST', body: { password: 'a-long-test-password' } })).status === 200,
    'sign-ins another site sends are refused, and don\'t use up the lockout');
  jar = signedIn;
  const burst = await Promise.all(Array.from({ length: 30 }, () =>
    req('/api/auth/login', { method: 'POST', body: { password: 'wrong-password-here' } })));
  check(burst.filter((r) => r.status === 401).length <= 10 && burst.some((r) => r.status === 429),
    'guesses sent all at once still stop at the limit');
  check((await req('/api/bin/empty', { method: 'POST', body: { password: 'wrong-password-here' }, csrf: csrf2 })).status === 429,
    'and the password re-ask for emptying shares the lockout');
  const { createRequire } = await import('node:module');
  const lock = createRequire(import.meta.url)('../lib/auth.js');
  for (let i = 0; i < 10; i++) lock.startAttempt('100.64.0.9');
  check(!lock.startAttempt('100.64.0.9') && lock.startAttempt('100.64.0.2'), 'one device guessing doesn\'t lock out another');
  for (let i = 0; i < 60; i++) lock.startAttempt(`100.64.1.${i}`);
  check(!lock.startAttempt('100.64.0.3'), 'but many devices together still hit a limit');

  console.log('audio while a job runs');
  await new Promise((res) => setTimeout(res, 1500));                   // any earlier job done
  check((await req('/api/check', { method: 'POST', body: {}, csrf: csrf2 })).status < 300, 'a job starts');
  check((await req('/api/audio/1/flac/0')).status === 503, 'and none opens until the job is done');
  await new Promise((res) => setTimeout(res, 1500));
  check((await req('/api/audio/1/flac/0')).status === 200, 'then play again');

  console.log('a damaged staged.json');
  fs.writeFileSync(path.join(STATE, 'staged.json'), '{"entries": [{"id": 1, "deci');
  check((await req('/api/decide', { method: 'POST', body: { id: 1, decision: 'keep_flac' }, csrf: csrf2 })).status === 500
    && fs.readFileSync(path.join(STATE, 'staged.json'), 'utf8') === '{"entries": [{"id": 1, "deci',
    'staging refuses, and does not write over it');
  fs.rmSync(path.join(STATE, 'staged.json'));

  console.log('a damaged auth.json');
  fs.writeFileSync(path.join(T, 'auth.json'), '{"salt": "half-writ');
  check((await req('/api/auth/status')).status === 500
    && (await req('/api/auth/setup', { method: 'POST', body: { password: 'a-long-evil-password' } })).status === 500
    && fs.readFileSync(path.join(T, 'auth.json'), 'utf8') === '{"salt": "half-writ',
    'fails closed: setup does not reopen');

} finally {
  server.kill();
  fs.rmSync(T, { recursive: true, force: true });
}
console.log(failures ? `\n${failures} FAILED` : '\nall passed');
process.exit(failures ? 1 : 0);
