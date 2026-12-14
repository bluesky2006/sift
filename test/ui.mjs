// Drives the real page in headless Chrome against a throwaway instance with a stub engine,
// to catch what the API tests can't: a handler that doesn't fire, a mode that doesn't
// render, a script error. Needs Chrome at /usr/bin/google-chrome and playwright-core, taken
// from Switchboard's node_modules (or PLAYWRIGHT_CORE), since /tmp is wiped at every boot.
import { spawn, execFileSync } from 'node:child_process';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const { chromium } = await import(process.env.PLAYWRIGHT_CORE
  || path.join(os.homedir(), 'switchboard/node_modules/playwright-core/index.mjs'));

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const T = fs.mkdtempSync(path.join(os.tmpdir(), 'sift-ui-'));
const STATE = path.join(T, 'state');
// a free port, so two runs at once don't collide
const PORT = await new Promise((ok) => { const s = net.createServer().listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => ok(p)); }); });
const BASE = `http://127.0.0.1:${PORT}`;
fs.mkdirSync(STATE, { recursive: true });
const stub = path.join(T, 'engine.sh');
// apply-staged ($1 is the engine's path) answers as the engine does, a line per album as it starts and ends, slowly
// enough to watch rows leave the Staged list one at a time
fs.writeFileSync(stub, `#!/bin/sh\necho "$@" >> ${T}/calls\n`
  + `if [ "$2" = apply-staged ]; then for e in $(echo "$3" | tr , ' '); do id=\${e%%:*}; echo "working [$id] x"; sleep 0.8; `
  + `if [ "$id" = 3 ]; then echo "skipped [$id] x: no longer in the queue"; else echo "done [$id] keep: x"; fi; done; sleep 1; fi\n`, { mode: 0o755 });
const calls = () => { try { return fs.readFileSync(path.join(T, 'calls'), 'utf8').trim().split('\n'); } catch { return []; } };

// real audio for the A/B test: a 20 s tone per version
const MEDIA = path.join(T, 'media');
fs.mkdirSync(MEDIA, { recursive: true });
for (const [name, codec, freq] of [['a.mp3', 'libmp3lame', 440], ['a.flac', 'flac', 660]]) {
  execFileSync('ffmpeg', ['-v', 'error', '-f', 'lavfi', '-i', `sine=frequency=${freq}:duration=20`, '-c:a', codec, path.join(MEDIA, name)]);
}
const t = (title, secs, track, disc) => ({ name: `${title}.x`, title, secs, fmt: '16-bit / 44.1 kHz', track, disc });
fs.writeFileSync(path.join(STATE, 'queue.json'), JSON.stringify({
  checked: new Date().toISOString(),
  suspect_hz: 20500,
  items: [
    { id: 1, artist: 'Band', title: 'Record', queue: 'different', reasons: ['1 MP3 track not matched'],
      diagnosis: { kind: 'pair', suggest: 'pair', text: "Three has no fingerprint match, but the FLAC's Two again is the same length." },
      allowed: ['keep_flac', 'keep_mp3', 'refetch', 'watch'], watch: false, foreign: true, one_album: false, reorder: true,
      flac: { tracks: [t('One', 100, 1, 1), t('Three', 300, 3, 1), t('Two', 200, 2, 1), t('Two again', 200, 1, 2)], seconds: 800 },
      mp3: { tracks: [t('One', 100, 1), t('Two', 200, 2), t('Three', 300)], seconds: 600 },
      pairs: [{ m: 0, f: 0, sim: 0.97, same: true }, { m: 1, f: 2, sim: 0.96, same: true }, { m: 2, f: 3, sim: 0.6, same: false }],
      cover: false, _files: { flac: [], mp3: [] } },
    { id: 2, artist: 'Other', title: 'Fine', queue: 'ready', reasons: ['Every track matches'],
      allowed: ['keep_flac', 'refetch', 'watch'], watch: true, reorder: true,
      flac: { tracks: [{ ...t('A', 60), lufs: -11, cutoff: 22050 }], seconds: 60,
        details: { release: 'aaaaaaaa-1111-2222-3333-444444444444', date: '2012-03-01', original: '1971-05-10', label: 'Rhino', imported: '2026-09-17T08:11:32', tags: { catalognumber: 'R2 1234' } } },
      mp3: { tracks: [{ ...t('A', 60), lufs: -14, cutoff: 16000 }], seconds: 60,
        details: { release: 'bbbbbbbb-1111-2222-3333-444444444444', date: '1971-05-10', original: '1971-05-10', label: 'Cotillion', imported: '2019-01-12T10:00:00', tags: {} } },
      pairs: [{ m: 0, f: 0, sim: 0.99, same: true }], cover: false,
      _files: { flac: [path.join(MEDIA, 'a.flac')], mp3: [path.join(MEDIA, 'a.mp3')] } },
    { id: 3, artist: 'Faker', title: 'Transcode', queue: 'suspect', reasons: ['Possibly a converted MP3: 1 of 1 FLAC tracks stop around 16.0 kHz'],
      allowed: ['keep_flac', 'keep_mp3', 'refetch', 'bin_album', 'watch'], watch: false, suspect: { low: 1, of: 1, hz: 16000, mp3_hz: 16000 },
      source: { user: 'faker99', albums: 2, bad: 2, blocked: false },
      flac: { tracks: [{ ...t('A', 60), cutoff: 16000, edge: 0.4, short: true }], seconds: 60 }, mp3: { tracks: [t('A', 60)], seconds: 60 },
      pairs: [{ m: 0, f: 0, sim: 0.99, same: true }], cover: false, _files: { flac: [], mp3: [] } },
    { id: 4, artist: 'Cband', title: 'Next One', queue: 'different', reasons: ['r'], allowed: ['keep_mp3', 'refetch', 'watch'],
      refetched: { on: '2026-09-21T12:52:00', checked: true },
      releases: [{ release: 'r-1', title: 'Next One', date: '1999-01-01', format: 'CD', country: 'UK', label: 'L', tracks: 1, selected: true },
        { release: 'r-2', title: 'Next One (deluxe)', date: '2010-01-01', format: 'CD', country: 'UK', label: 'L', tracks: 2, selected: false }],
      diagnosis: { kind: 'missing', suggest: 'refetch', text: 'The FLAC is missing 1 track the MP3 has: A.' },
      flac: { tracks: [t('A', 60)], seconds: 60 }, mp3: { tracks: [t('A', 60), t('B', 60)], seconds: 120, details: { release: 'r-2', tags: {} } },
      pairs: [{ m: 0, f: 0, sim: 0.99, same: true }, { m: 1, f: null, sim: null, same: false }], cover: false, _files: { flac: [], mp3: [] } },
    { id: 9, artist: 'Lone', title: 'White Label', queue: 'ready', status: 'no_mp3',
      reasons: ['No MP3 of this album to replace; every FLAC file decodes cleanly'],
      allowed: ['keep_flac', 'bin_album', 'refetch', 'watch'], watch: false,
      flac: { tracks: [{ ...t('A', 60), cutoff: 19200, edge: 0.12, short: false }], seconds: 60 }, mp3: null, pairs: [], cover: false, _files: { flac: [], mp3: [] } },
    { id: 800000001, artist: 'Old', title: 'Library Rip', queue: 'health', reasons: ['2 FLAC file(s) with damaged audio'], allowed: ['bin_album', 'dismiss'],
      health: true, flac: { tracks: [{ ...t('A', 60), damaged: true, decoded_s: 60, bad_at: [45, 52] }, { ...t('B', 60), damaged: true, decoded_s: 20, bad_at: [20] }], seconds: 120 },
      mp3: null, pairs: [], cover: false, _files: { flac: [], mp3: [] } },
  ],
}));
// two library albums with no artwork: one searched, with a suggestion, one not yet searched
const ART = 612345678;
fs.writeFileSync(path.join(STATE, 'artwork.json'), JSON.stringify({ checked: new Date().toISOString(), items: [
  { id: ART, artist: 'Bare', title: 'One', folder: 'One (2020)', year: '2020', n: 2, first_seen: '2026-10-16T10:00:00', _dir: '/x/Bare/One (2020)' },
  { id: ART + 1, artist: 'Able', title: 'Two', folder: 'Two', year: '', n: 1, first_seen: '2026-10-16T10:00:00', _dir: '/x/Able/Two' }] }));
fs.mkdirSync(path.join(STATE, 'artwork/cand'), { recursive: true });
execFileSync('ffmpeg', ['-v', 'error', '-f', 'lavfi', '-i', 'color=c=orange:s=64x64', '-frames:v', '1', path.join(STATE, 'artwork/cand', `${'a'.repeat(40)}.jpg`)]);
execFileSync('ffmpeg', ['-v', 'error', '-f', 'lavfi', '-i', 'color=c=teal:s=64x64', '-frames:v', '1', path.join(STATE, 'artwork/cand', `${'b'.repeat(40)}.jpg`)]);
fs.mkdirSync(path.join(STATE, 'covers'), { recursive: true });
fs.copyFileSync(path.join(STATE, 'artwork/cand', `${'a'.repeat(40)}.jpg`), path.join(STATE, 'covers', 'w4242.jpg'));
fs.writeFileSync(path.join(STATE, 'artwork/found.json'), JSON.stringify({ albums: { [ART]: {
  found: new Date().toISOString(), state: 'suggested', pick: 0, small: 1,
  cands: [{ key: 'a'.repeat(40), ext: 'jpg', w: 1200, h: 1200, source: 'Cover Art Archive', album: 'One', artist: 'Bare', sure: true, same: true },
    { key: 'b'.repeat(40), ext: 'jpg', w: 3000, h: 3000, source: 'Apple', album: 'One (Remastered)', artist: 'Bare', sure: false, same: true }] },
  // queue album 2's search, from its Find artwork online
  q2: { found: new Date().toISOString(), state: 'suggested', pick: 0, small: 0,
    cands: [{ key: 'b'.repeat(40), ext: 'jpg', w: 1400, h: 1400, source: 'Deezer', album: 'Fine', artist: 'Other', sure: false, same: true }] } } }));
fs.writeFileSync(path.join(STATE, 'soularr-wanted.json'), JSON.stringify({ checked: new Date().toISOString(),
  items: [{ id: 4242, artist: 'Wanted One', title: 'Still Out There', year: '1999', type: 'EP', cover: true },
    { id: 4343, artist: 'Wanted Two', title: 'Failed Once', year: '', type: 'Album', cover: false, skipped: true }] }));
fs.writeFileSync(path.join(STATE, 'want-search.json'), JSON.stringify({ id: 1765000000000, items: [
  { artist: 'Fresh Face', title: 'New One', year: '2019', type: 'Album', more: 'Live', note: 'deluxe', wanted: false, _mbid: 'mb-new' },
  { artist: 'Wanted One', title: 'Still Out There', year: '1999', type: 'EP', more: '', note: '', wanted: true, _mbid: 'mb-old' }] }));
fs.writeFileSync(path.join(STATE, 'downloads.json'), JSON.stringify({ checked: new Date().toISOString(), items: [{
  id: 700000001, name: 'Found It Folder', artist: 'Someone', title: 'Found It', kind: 'flac', inst: 'flac', busy: false, cover: false,
  blocked: "Lidarr-FLAC doesn't know this album: add it first", allowed: ['add', 'bin'], force_ok: false, damaged: 0, date: '2020',
  tracks: [{ ...t('A', 60), cutoff: 22050, lufs: -12 }], seconds: 60, bytes: 1e6, first_seen: '2026-09-29T14:00:00',
  source: { user: 'seeder', when: '2026-09-29T13:00:00' }, add: { artist: 'Someone', title: 'Found It', mbid: 'mb-1', year: '2020', by_id: true, type: 'EP' }, releases: [],
  lidarr: { error: null, artist: null, title: null, album_id: null, artist_id: null, albums: 0, unmapped: 1, rejections: ["Couldn't find similar album"],
    release: null, files: [{ mapped: false, tracks: '', why: ["Couldn't find similar album"] }] },
  _dir: MEDIA, _files: [path.join(MEDIA, 'a.flac')],
}] }));
// Recently added: two albums in one week and an older one, out of order in the file
fs.writeFileSync(path.join(STATE, 'added.json'), JSON.stringify([
  { artist: 'Older', title: 'Kept With A Title Long Enough To Need A Second Line On A Phone, And Then Some More Words Past It', date: '2026-11-20T10:00:00', how: 'keep', mbid: null, _dest: '/secret/Older/Kept' },
  { artist: 'Newest', title: 'Added', date: '2026-12-10T09:00:00', how: 'add', mbid: null, _dest: '/secret/Newest/Added' },
  { artist: 'Middle', title: 'Imported', date: '2026-12-08T09:00:00', how: 'import', mbid: null, _dest: '/x/Bare/One (2020)' }]));   // in Missing artwork as ART
fs.writeFileSync(path.join(STATE, 'bin.json'), JSON.stringify({ entries: [
  { id: 'e0', at: '2026-01-01T00:00:00Z', decision: 'keep_flac', label: 'Old — One', bytes: 2e9, ops: [] },
  { id: 'e1', at: new Date().toISOString(), decision: 'reorder', label: 'Band — Record', bytes: 0, ops: [] }] }));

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
    SIFT_AUTH_FILE: path.join(T, 'auth.json'), SIFT_PYTHON: stub, SIFT_ARTWORK_AUTO: '0', SIFT_NO_ROON: '1', SIFT_AUDIO_ROOTS: MEDIA },
  stdio: 'ignore',
});
for (let i = 0; i < 50; i++) {
  try { await fetch(BASE + '/api/auth/status'); break; } catch { await new Promise((r) => setTimeout(r, 100)); }
}

let failures = 0;
const check = (cond, what) => { console.log(`${cond ? '  ok  ' : '  FAIL'} ${what}`); if (!cond) failures++; };
const browser = await chromium.launch({ executablePath: '/usr/bin/google-chrome', headless: true, args: ['--autoplay-policy=user-gesture-required'] });
const errors = [];
try {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });

  await page.goto(BASE + '/');
  await page.fill('#password', 'ui-test-password-long');
  await page.click('#go');
  await page.waitForURL(BASE + '/app');
  await page.waitForSelector('.queue');
  check(await page.locator('#approve').textContent() === 'Stage all 1', 'Ready queue offers Stage all');
  check(await page.locator('#q-ready a.row').count() === 2
    && (await page.locator('#q-ready .badge.warn').textContent()) === 'No MP3 to replace',
    'a ready album with no MP3 to replace says so, and Stage all counts only the other one');
  check((await page.locator('.jump [role=tab]').allTextContents()).join('|') === 'Ready 2|Suspect FLAC 1|Different or unconfirmed 2|Health 1|Artwork 2|Downloads 1|Wanted 2', 'queue tabs with counts');
  check(await page.locator('section.queue').count() === 1 && await page.locator('#q-ready').count() === 1, 'only the Ready tab shows at first');
  await page.click('[data-tab="suspect"]');
  check((await page.locator('#q-suspect .badge.bad').textContent()) === 'FLAC stops at 16.0 kHz', 'a tab shows its queue; a suspect album shows where its FLAC stops');
  check(await page.locator('#q-ready').count() === 0 && await page.evaluate(() => localStorage.getItem('sift-tab')) === 'suspect', 'and the tab is remembered');
  // with nothing Ready, a remembered Ready tab gives way to the first queue with albums in it
  await page.route('**/api/state', async (r) => {
    const res = await r.fetch(); const j = await res.json();
    j.items = j.items.filter((i) => i.queue !== 'ready');
    await r.fulfill({ response: res, json: j });
  });
  await page.evaluate(() => localStorage.setItem('sift-tab', 'ready'));
  await page.reload(); await page.waitForSelector('.queue');
  check(await page.locator('[data-tab="ready"]').count() === 0 && await page.locator('#q-suspect').count() === 1
    && await page.locator('.stat', { hasText: 'ready' }).evaluate((e) => e.tagName) === 'SPAN',
    'an empty Ready has no tab: the list opens on the first queue with albums, and "0 ready" is not a link');
  await page.unroute('**/api/state');
  await page.reload(); await page.waitForSelector('.queue');
  await page.click('[data-tab="different"]');
  check((await page.locator('#q-different a.row', { hasText: 'Next One' }).locator('.badge', { hasText: 'Refetched' }).textContent()).startsWith('Refetched 21 Sep')
    && await page.locator('#q-different .badge', { hasText: 'No MP3' }).count() === 0, 'a refetched album says when it went back, not that it has no MP3');
  await page.click('[data-tab="ready"]');

  console.log('search, sort, select');
  await page.fill('#search', 'fine');
  await page.waitForTimeout(200);
  check(await page.locator('a.row').count() === 1 && (await page.locator('.jump [role=tab]').allTextContents()).join('|') === 'Ready 1', 'search filters every queue');
  await page.fill('#search', 'zzz');
  check((await page.locator('#queues').textContent()).includes('No album matches'), 'and says when nothing matches');
  await page.fill('#search', '');
  await page.selectOption('#sort', 'arrived');
  check(await page.evaluate(() => localStorage.getItem('sift-sort')) === 'arrived', 'sort is remembered');
  await page.click('#selecting');
  check(await page.locator('input.pick').count() === 2 && await page.locator('#selbar').isVisible(), 'Select shows checkboxes and the decision bar');
  await page.click('[data-all="ready"]');
  check((await page.locator('#selcount').textContent()) === '2 selected', 'Select all takes the whole queue, no-MP3 album included');
  await page.locator('input[data-pick="9"]').uncheck();   // left out by hand, as Stage all would have done for us
  await page.click('[data-tab="suspect"]');
  await page.locator('input[data-pick="3"]').check();
  check((await page.locator('#selcount').textContent()) === '2 selected', 'Select all and a tick both count');
  check((await page.locator('[data-many="keep_mp3"]').textContent()) === 'Keep MP3 (1)', 'a decision says how many albums it applies to');
  await page.click('[data-many="refetch"]');
  await page.waitForSelector('[data-tab="staged"]');
  check(!calls().some((c) => /resolve|apply-staged/.test(c)), 'a decision on the selection is staged, and nothing runs');
  check(await page.locator('#selbar').isHidden() && await page.locator('input.pick').count() === 0, 'and Select mode ends');
  check((await page.locator('.jump [role=tab]').allTextContents()).join('|') === 'Staged 2|Ready 1|Different or unconfirmed 2|Health 1|Artwork 2|Downloads 1|Wanted 2',
    'the staged albums leave their queues for a Staged tab');

  console.log('staged');
  await page.click('[data-tab="staged"]');
  check(await page.locator('.stagedrow').count() === 2 && (await page.locator('.badge.decision').first().textContent()) === 'Get a better FLAC',
    'each staged album says what it will do');
  check((await page.locator('#applystaged').textContent()) === 'Approve 2', 'everything starts ticked');
  await page.locator('input[data-approve="3"]').uncheck();
  check((await page.locator('#applystaged').textContent()) === 'Approve 1', 'unticking leaves it out');
  await page.click('#applystaged');
  check((await page.locator('#dlist h4').allTextContents()).join('|') === 'Get a better FLAC · 1'
    && (await page.locator('#dlist .dname').allTextContents()).join('|') === 'Other — Fine'
    && (await page.locator('#dlist .dwhy').first().textContent()) === 'Every track matches', 'approving lists each album under its decision, with its reason');
  check((await page.locator('#dlist .dwhat').textContent()) === 'The FLAC goes in the bin, and Soularr looks for another copy.', 'and says what each decision does to the files');
  check(await page.evaluate(() => consequence('refetch', { dupe: true, lidarr_flac: false }).endsWith('nothing will look for another copy')
    && consequence('refetch', { queue: 'health', lidarr_flac: true }).endsWith('looks for another copy')),
    'a re-fetch Lidarr-FLAC cannot search for never promises another copy');
  await page.click('#dok');
  await page.waitForTimeout(1500);
  check(calls().some((c) => c.endsWith('apply-staged 2:refetch')), 'only the ticked decision runs');
  await page.click('[data-tab="staged"]').catch(() => {});
  await page.waitForSelector('[data-unstage="3"]');
  await page.click('[data-unstage="3"]');
  await page.waitForSelector('[data-tab="staged"]', { state: 'detached', timeout: 3000 }).catch(() => {});
  check(await page.locator('[data-tab="staged"]').count() === 0 && await page.locator('[data-tab="suspect"]').count() === 1,
    'Remove sends an album back to its queue, and the tab goes when empty');
  await page.evaluate(async () => {
    const { csrf } = await (await fetch('/api/csrf')).json();
    await fetch('/api/decide-many', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF': csrf },
      body: JSON.stringify({ decision: 'refetch', ids: [2, 3] }) });
  });
  await page.goto(BASE + '/app#/'); await page.reload(); await page.waitForSelector('[data-tab="staged"]');
  await page.click('[data-tab="staged"]');
  await page.waitForTimeout(1500);   // the first approval's bar clears
  await page.click('#applystaged');
  await page.click('#dok');
  await page.waitForSelector('.stagedrow.working', { timeout: 4000 }).catch(() => {});
  check(await page.locator('.stagedrow.working').count() === 1 && await page.locator('.stagedrow.queued').count() === 2,
    'approving marks the rows, and the one being done spins');
  await page.waitForFunction(() => document.querySelectorAll('.stagedrow').length === 1, null, { timeout: 5000 }).catch(() => {});
  check(await page.locator('.stagedrow').count() === 1 && await page.locator('.jobbar #jobspin').isVisible(),
    'a done album leaves the list while the job is still running');
  await page.waitForSelector('.stagedrow.failed', { timeout: 5000 }).catch(() => {});
  check((await page.locator('.stagedrow.failed .rreason').textContent().catch(() => '')) === 'Skipped: no longer in the queue',
    'a skipped album stays, saying why');
  await page.waitForSelector('#jobclose:visible', { timeout: 5000 }).catch(() => {});
  await page.click('#jobclose').catch(() => {});
  await page.click('[data-tab="ready"]');

  await page.click('[data-tab="different"]');
  await page.click('a.row[href="#/album/1"]');
  await page.waitForSelector('.tracks');
  check(await page.locator('.trow').count() === 4, 'aligned rows include the unpaired FLAC track');
  check((await page.locator('.trow').first().locator('.tnum').allTextContents()).join('|') === '1|1-01'
    && (await page.locator('.cell:has-text("Two again") .tnum').textContent()) === '2-01',
    'track numbers, with the disc where a side spans more than one');
  check(await page.locator('.trow').nth(2).locator('.cell').first().locator('.tnum').count() === 0
    && (await page.locator('.trow').nth(2).locator('.cell').first().textContent()).includes('Three'), 'and none for a track without a tag');
  check(await page.locator('#tone').isVisible(), '"folder is all one album" offered');

  console.log('pairing');
  await page.keyboard.press('ArrowDown');
  check(await page.evaluate(() => playing) === null, 'with nothing playing, the down arrow leaves the player alone');
  await page.click('#tpair');
  await page.waitForSelector('.pairing');
  await page.locator('.trow').nth(2).locator('.cell').first().locator('.ttitle').focus();
  await page.keyboard.press('Enter');
  await page.waitForSelector('.cell.picked', { timeout: 5000 }).catch(() => {});
  check(await page.locator('.cell.picked').count() === 1, 'a track can be picked from the keyboard too');
  await page.locator('.trow').nth(2).locator('.cell').first().click();
  await page.waitForSelector('.cell.picked', { timeout: 5000 }).catch(() => {});
  check(await page.locator('.cell.picked').count() === 1, 'tapping an MP3 track selects it');
  await page.locator('.trow').nth(1).locator('.cell').last().click();
  await page.waitForTimeout(1500);
  check(calls().some((c) => c.endsWith('pair 1 2 2')), 'tapping a FLAC track pairs them');
  // the engine marks a hand pair manual, with no similarity; show it as one, with a way to forget it
  const queueFile = path.join(STATE, 'queue.json');
  const unpaired = fs.readFileSync(queueFile, 'utf8');
  const handPaired = JSON.parse(unpaired);
  handPaired.items[0].pairs[2] = { m: 2, f: 3, sim: null, same: true, manual: true };
  fs.writeFileSync(queueFile, JSON.stringify(handPaired));
  await page.goto(BASE + '/app');
  await page.waitForSelector('.queue');
  await page.click('[data-tab="different"]');
  await page.click('a.row[href="#/album/1"]');
  await page.waitForSelector('.tracks');
  check(await page.locator('.match.manual [data-unpair="2"]').isVisible(), 'a hand pair shows as one, with Forget this pair');
  await page.click('[data-unpair="2"]');
  await page.waitForTimeout(1500);
  check(calls().some((c) => c.endsWith('unpair 1 2')), 'which forgets it');
  fs.writeFileSync(queueFile, unpaired);

  console.log('a job the server forgets');
  await page.route('**/api/job', (r) => r.fulfill({ contentType: 'application/json', body: '{"job":null}' }));
  const lostJob = await page.evaluate(() => watchJob());
  check(lostJob === null && await page.locator('#jobspin').isHidden()
    && (await page.locator('#joblabel').textContent()).includes('restarted') && await page.locator('#jobclose').isVisible(),
    'a restart mid-job ends the spinner and says so, rather than spinning forever');
  await page.unroute('**/api/job');
  await page.click('#jobclose');

  console.log('ordering');
  const openAlbum = async () => {
    await page.goto(BASE + '/app');
    await page.waitForSelector('.queue');
    await page.click('[data-tab="different"]');
    await page.click('a.row[href="#/album/1"]');
    await page.waitForSelector('#torder');
  };
  await openAlbum();
  await page.click('#torder');
  await page.waitForSelector('.ordering');
  await page.waitForTimeout(300);
  const flacTitles = async () => page.locator('.ordering .trow').evaluateAll((rows) =>
    rows.map((r) => (r.querySelectorAll('.cell')[1]?.querySelector('.ttitle')?.lastChild?.textContent) || ''));   // the title, not its track number
  check((await flacTitles()).join() === 'One,Three,Two,Two again', 'order mode lists FLAC tracks as they are');
  check(await page.locator('#tsave').isDisabled(), 'save disabled until something moves');
  await page.click('#tmatch');
  await page.waitForTimeout(400);
  const got = (await flacTitles()).join();
  check(got === 'One,Two,Three,Two again', `Match MP3 order follows the pairs (${got})`);
  await page.click('[data-down="1"]');
  await page.waitForTimeout(400);
  check((await flacTitles()).join() === 'One,Three,Two,Two again', 'arrows move a track');
  await page.click('[data-up="2"]');
  await page.waitForTimeout(400);
  check((await flacTitles()).join() === 'One,Two,Three,Two again', 'and back');
  await page.click('#tsave');
  await page.click('#dok');
  await page.waitForTimeout(1500);
  check(calls().some((c) => c.endsWith('reorder 1 0,2,1,3')), 'saving sends the order');

  console.log('bin a track');
  await openAlbum();
  await page.click('#torder');
  await page.click('[data-bin="3"]');
  check((await page.locator('#dbody').textContent()).includes('Two again'), 'confirm names the track');
  await page.click('#dok');
  await page.waitForTimeout(1500);
  check(calls().some((c) => c.endsWith('bin-track 1 3')), 'the track goes to the bin');

  console.log('A/B');
  await page.goto(BASE + '/app');
  await page.waitForSelector('.queue');
  await page.click('[data-tab="ready"]');
  await page.click('a.row[href="#/album/2"]');
  await page.waitForSelector('.play[data-side="mp3"]');
  await page.click('.play[data-side="mp3"]');
  await page.waitForTimeout(3000);
  const decks = () => page.evaluate(() => [...document.querySelectorAll('audio')].map((d) =>
    ({ src: d.getAttribute('src') || '', paused: d.paused, t: d.currentTime, ready: d.readyState })));
  let d = await decks();
  const mp3Deck = d.find((x) => x.src.endsWith('/mp3/0'));
  const flacDeck = d.find((x) => x.src.endsWith('/flac/0'));
  check(mp3Deck && !mp3Deck.paused && mp3Deck.t > 1, 'MP3 plays');
  check(flacDeck && flacDeck.paused && flacDeck.ready >= 1, 'the FLAC waits loaded beside it');
  const before = mp3Deck.t;
  await page.click('#ab');
  await page.waitForTimeout(250);
  d = await decks();
  const nowFlac = d.find((x) => x.src.endsWith('/flac/0'));
  const nowMp3 = d.find((x) => x.src.endsWith('/mp3/0'));
  check(!nowFlac.paused && nowMp3.paused, 'A/B switches to the FLAC at once');
  check(Math.abs(nowFlac.t - before) < 1.5, `at the same moment (${before.toFixed(1)} → ${nowFlac.t.toFixed(1)})`);
  check((await page.locator('#pside').textContent()) === 'FLAC', 'player says FLAC');
  await page.waitForTimeout(1000);
  await page.click('#ab');
  await page.waitForTimeout(250);
  d = await decks();
  check(!d.find((x) => x.src.endsWith('/mp3/0')).paused && d.find((x) => x.src.endsWith('/flac/0')).paused, 'and back again');

  console.log('volume matching');
  check((await page.locator('#pdiff').textContent()) === 'FLAC is 3.0 dB louder', 'the player shows the loudness difference');
  await page.check('#match');
  await page.waitForTimeout(1500);
  d = await decks();
  const live = d.find((x) => !x.paused);
  check(live && live.t > 0 && (await page.locator('#pdiff').textContent()).endsWith('matched'), 'matching keeps it playing');
  const g = Object.fromEntries(await page.evaluate(() => decks.map((dk) =>
    [dk.getAttribute('src').includes('/flac/') ? 'flac' : 'mp3', Math.round(gains.get(dk).gain.value * 1000) / 1000])));
  check(g.flac === 0.708 && g.mp3 === 1, `the louder FLAC is turned down 3 dB (${JSON.stringify(g)})`);

  console.log('keyboard');
  await page.keyboard.press(' ');
  await page.waitForTimeout(200);
  check((await decks()).every((x) => x.paused), 'Space pauses');
  await page.keyboard.press(' ');
  await page.waitForTimeout(300);
  const t0 = (await decks()).find((x) => !x.paused).t;
  await page.keyboard.press('ArrowRight');
  await page.waitForTimeout(200);
  check((await decks()).find((x) => !x.paused).t > t0 + 8, 'Right arrow skips 10 seconds');
  const sideBefore = await page.locator('#pside').textContent();
  await page.keyboard.press('a');
  await page.waitForTimeout(300);
  check((await page.locator('#pside').textContent()) !== sideBefore, 'A switches version');
  await page.keyboard.press('?');
  check(await page.locator('#keys').isVisible(), '? lists the shortcuts');
  await page.keyboard.press('Escape');
  await page.click('#pclose');

  console.log('release details and spectrograms');
  const said = await page.locator('#facts summary').textContent();
  check(said.includes('FLAC is the 2012 reissue; MP3 is the 1971 original.'), `details say which release is which (${said})`);
  await page.click('#facts summary');
  check(await page.locator('#facts tr.differ').count() === 3, 'differences are highlighted: release, year, label');
  check((await page.locator('.totals').textContent()) === 'MP3 16/44.1FLAC 16/44.11 trk · 1:00arrived 12 Jan 201917 Sep 2026',
    'the pass says what each side is, and when each arrived');
  check((await page.locator('#facts').textContent()).includes('17 Sep 2026, 08:11'), 'release details give the full date and time');
  check((await page.locator('#facts').textContent()).includes('R2 1234'), 'catalogue number from the tags');
  check(await page.locator('.tmeta .low').count() === 0 && (await page.locator('.tmeta').first().textContent()).includes('to 16.0 kHz'), 'tracks show where they stop');
  check(await page.locator('.tpath').count() === 0, 'file paths are hidden until asked for');
  await page.click('#more');
  await page.click('#paths');
  await page.waitForSelector('.tpath');
  check((await page.locator('.tpath').allTextContents()).join('|') === 'media/a.mp3|media/a.flac'
    && await page.evaluate(() => localStorage.getItem('sift-paths')) === 'on', 'Show file paths shows each file inside its music folder, and is remembered');
  await page.click('#more');
  check((await page.locator('#paths').textContent()).includes('Hide file paths'), 'the menu offers to hide them again');
  await page.click('#paths');
  await page.waitForSelector('.tpath', { state: 'detached' });
  check(await page.locator('.tpath').count() === 0, 'and does');
  await page.click('#tspectra');
  await page.waitForSelector('.spec img');
  await page.waitForFunction(() => [...document.querySelectorAll('.spec img')].every((i) => i.complete && i.naturalWidth > 0), null, { timeout: 30000 }).catch(() => {});
  check(await page.evaluate(() => [...document.querySelectorAll('.spec img')].map((i) => i.naturalWidth > 0)).then((v) => v.length === 2 && v.every(Boolean)), 'both versions get a spectrogram');
  check(await page.locator('#decidebar:not([hidden]) [data-decide]').count() > 0 && await page.locator('#view [data-decide]').count() === 0,
    'the decisions sit in the bottom bar while the spectrograms are open');
  check((await page.locator('.smark.cut b').allTextContents()).some((t) => t.includes('16.0 kHz')), 'each spectrogram marks where its sound stops');
  // MP3 stops at 16 kHz, the FLAC reaches the 22.05 kHz top
  const heights = await page.evaluate(() => [...document.querySelectorAll('.smark.cut')]
    .map((m) => parseFloat(getComputedStyle(m).bottom) / m.parentElement.getBoundingClientRect().height * 22050));
  check(heights.length === 2 && Math.abs(heights[0] - 16000) < 150 && Math.abs(heights[1] - 22050) < 150, 'at the height of its frequency');
  await page.keyboard.press('Escape');
  await page.waitForTimeout(300);
  check(await page.locator('.spec').count() === 0 && await page.locator('[data-decide]').count() > 0, 'Esc leaves spectrograms');
  check(await page.locator('#decidebar:not([hidden]) [data-decide]').count() > 0, 'and the decisions stay in the bottom bar');

  await page.goto(BASE + '/app#/album/800000001');
  await page.waitForSelector('.badge.bad');
  check((await page.locator('.badge.bad').allTextContents()).join('|') === 'damaged · corrupt near 0:45 and 1 more place|damaged · decodes to 0:20 of 1:00',
    'a corrupt file says where, a truncated one how much');

  await page.goto(BASE + '/app#/album/3');
  await page.waitForSelector('.tmeta');
  check(await page.locator('.tmeta .low').count() === 1, 'a FLAC track stopping short is marked');
  check(await page.locator('.spec').count() === 0 && await page.locator('.cutbar').count() > 0 && await page.locator('#tspectra').count() === 1
    && (await page.locator('.pass .headline').textContent()) === '1 of 1 track cut sharp at 16.0 kHz, level with the MP3'
    && (await page.locator('.seg.alert', { hasText: 'Cut' }).textContent()).includes('1 of 1 sharp')
    && !(await page.locator('.pass .reasons').count()),
    'a suspect album opens on its board of cut-offs, with the count in the verdict and spectrograms a tap away');
  check(await page.evaluate(() => !!(document.querySelector('.tracks').compareDocumentPosition(document.querySelector('p.source')) & Node.DOCUMENT_POSITION_FOLLOWING)),
    'who sent it comes after the evidence');
  check((await page.locator('p.source').textContent()).includes('faker99') && (await page.locator('p.source .bad').textContent()) === '2 suspect or damaged', 'the source user and their record show');
  await page.click('#block');
  check((await page.locator('#dtitle').textContent()) === 'Block faker99?', 'Block asks first');
  await page.click('#dok');
  await page.waitForTimeout(1500);
  check(calls().some((c) => c.endsWith('block-user 3')), 'and blocks by album id');

  console.log('how a FLAC track ends');
  await page.goto(BASE + '/app#/album/3'); await page.waitForSelector('.tracks');
  check((await page.locator('.tmeta .low').textContent()) === 'sharp cut at 16.0 kHz', 'a sharp cut below the line says so, in red');
  await page.goto(BASE + '/app#/album/9'); await page.waitForSelector('.tracks');
  check((await page.locator('.ends').getAttribute('title')) === 'Fades out by 19.2 kHz' && (await page.locator('.ends .ekind').textContent()) === 'fade'
    && await page.locator('.ends .low').count() === 0, 'a gentle fade below the line says so, and is not red');
  await page.click('#tspectra'); await page.waitForSelector('.smark.cut');
  check((await page.locator('.smark.rule i').textContent()) === "20.5 kHz, Sift's line" && (await page.locator('.smark.cut b').textContent()) === 'Fades out by 19.2 kHz',
    "the spectrogram draws Sift's line and names the fade");
  await page.keyboard.press('Escape');

  console.log('phone and undo');
  await page.goto(BASE + '/app#/album/3'); await page.waitForSelector('#decidebar [data-decide]');
  check(await page.locator('#status').isHidden(), 'the counts stay on the list, off an album page');
  const size = page.viewportSize();
  await page.setViewportSize({ width: 390, height: 844 });
  const shown = () => page.evaluate(() => [...document.querySelectorAll('#decidebar button')].filter((b) => b.offsetParent)
    .map((b) => ({ t: b.textContent.trim(), top: Math.round(b.getBoundingClientRect().top), fits: b.scrollWidth <= b.clientWidth })));
  const row = await shown();
  check(new Set(row.map((b) => b.top)).size === 1 && row.every((b) => b.fits) && row.map((b) => b.t).join('|') === 'Keep FLAC|Keep MP3|Get a better FLAC|More',
    'on a phone four decisions fit one row, unclipped: Put in the bin waits behind More');
  await page.click('#decidemore');
  check((await shown()).some((b) => b.t === 'Put in the bin'), 'and More shows it');
  await page.setViewportSize(size);
  await page.goto(BASE + '/app#/album/9'); await page.waitForSelector('[data-decide="bin_album"]');
  await page.click('[data-decide="bin_album"]');
  await page.waitForSelector('#toast button');
  check((await page.locator('#toast button').textContent()) === 'Undo'
    && (await page.locator('#toast').textContent()).startsWith('Staged Put in the bin: the album goes in the bin, and nothing replaces it'), 'staging says what will happen, and offers Undo');
  await page.click('#toast button');
  await page.waitForFunction(() => location.hash === '#/album/9');
  await page.waitForTimeout(300);
  check(!(await page.evaluate(() => fetch('/api/state').then((r) => r.json())).then((s) => (s.staged || []).some((e) => e.id === 9))),
    'and Undo takes it off Staged and back to the album');
  await page.goto(BASE + '/app#/'); await page.waitForSelector('.queue');
  check(await page.locator('#status').isVisible(), 'the counts are back on the list');

  console.log('diagnosis and next album');
  await page.goto(BASE + '/app#/album/1');
  await page.waitForSelector('.diag');
  check((await page.locator('.diag').textContent()).startsWith('Three has no fingerprint match'), 'the diagnosis leads the album');
  check(await page.locator('#tpair.primary').count() === 1, 'a suggested pairing is the highlighted tool');
  check((await page.locator('#later').textContent()) === 'Next album', 'Later offers the next album in the queue');
  await page.keyboard.press('k');
  await page.waitForSelector('.diag >> text=missing');
  check(await page.locator('[data-decide="refetch"].primary .sugg').count() === 1, 'K opens the next album, whose suggested decision is highlighted');
  await page.keyboard.press('j');
  await page.waitForSelector('.diag >> text=Three');
  check(true, 'J goes back');
  await page.keyboard.press('2');
  await page.waitForSelector('.diag >> text=missing', { timeout: 8000 }).catch(() => {});
  check(!calls().some((c) => c.endsWith('keep_mp3')) && page.url().endsWith('#/album/4'), '2 stages Keep MP3 and the next album opens');
  await page.goto(BASE + '/app#/album/1');
  await page.waitForSelector('.stagednote');
  check((await page.locator('.stagednote b').textContent()) === 'Keep MP3', 'a staged album says so');
  await page.click('#unstage');
  await page.waitForTimeout(500);
  check(await page.locator('.stagednote').count() === 0, 'and Remove unstages it there');

  console.log('no MP3 to replace');
  await page.goto(BASE + '/app#/album/9');
  await page.waitForSelector('[data-decide="keep_flac"]');
  check(await page.locator('[data-decide="keep_flac"].primary').count() === 0, 'Keep FLAC is not the suggested decision when nothing confirms the album');
  await page.click('[data-decide="keep_flac"]');
  check((await page.locator('#dbody').textContent()).includes('no MP3 of it to bin'), 'and the confirmation says nothing is being replaced');
  await page.click('#dcancel');
  // a question left open while going elsewhere (the phone's back gesture) is cancelled, so
  // OK can never decide an album that is no longer on screen
  await page.click('[data-decide="keep_flac"]');
  check((await page.locator('#dtitle').textContent()).includes('—'), 'the question names the album it is about');
  let decided = false;
  const spy = (r) => { if (r.url().includes('/api/decide')) decided = true; };
  page.on('request', spy);
  await page.evaluate(() => { location.hash = '#/bin'; });
  await page.waitForTimeout(300);
  check(!(await page.locator('#dialog').evaluate((d) => d.open)) && !decided, 'leaving the page closes the question, deciding nothing');
  page.off('request', spy);
  await page.goto(BASE + '/app#/album/9');
  await page.waitForSelector('[data-decide="keep_flac"]');
  check((await page.locator('#decidebar button').allTextContents()).join('|') === 'Keep FLAC|Get a better FLAC|Put in the bin',
    'Put in the bin is offered, so an album that is not a good match can go');
  await page.click('[data-decide="bin_album"]');
  await page.waitForTimeout(400);
  await page.evaluate(() => { location.hash = '#/'; });
  await page.click('[data-tab="staged"]');
  await page.waitForSelector('[data-unstage="9"]');
  check((await page.locator('.stagedrow:has([data-unstage="9"]) .badge.decision').textContent()) === 'Put in the bin',
    'binning it waits in Staged like any other decision');
  await page.click('[data-unstage="9"]');                 // leave the queue as it was
  await page.waitForTimeout(300);
  // Keep FLAC with nothing to replace adds an album: Approve says so beside it
  await page.goto(BASE + '/app#/album/9');
  await page.waitForSelector('[data-decide="keep_flac"]');
  await page.click('[data-decide="keep_flac"]');
  await page.click('#dok');
  await page.waitForTimeout(400);
  await page.evaluate(() => { location.hash = '#/'; });
  await page.click('[data-tab="staged"]');
  await page.click('#applystaged');
  check((await page.locator('#dlist li:has-text("Lone — White Label") .badge.warn').textContent()) === "No MP3: adds an album you didn't have",
    'Approve flags a Keep FLAC that adds an album you never had');
  await page.click('#dcancel');
  await page.click('[data-unstage="9"]');
  await page.waitForTimeout(300);

  console.log('library health');
  await page.goto(BASE + '/app#/album/800000001');
  await page.waitForSelector('[data-decide="dismiss"]');
  check((await page.locator('#decidebar button').allTextContents()).join('|') === 'Put in the bin|Looks fine', 'a Library health album offers Put in the bin or Looks fine');
  await page.click('[data-decide="dismiss"]');
  await page.click('#dok');
  await page.waitForTimeout(1500);
  check(calls().some((c) => c.endsWith('resolve 800000001 dismiss')), 'Looks fine is sent');
  await page.goto(BASE + '/app#/album/4');
  await page.waitForSelector('[data-decide="refetch"]');

  console.log('choosing a release');
  await page.click('[data-decide="refetch"]');
  check(await page.locator('#dselect').isVisible() && (await page.locator('#dselect').inputValue()) === '1', "the MP3's release is preselected");
  await page.selectOption('#dselect', '0');
  await page.click('#dok');
  await page.waitForTimeout(800);
  const staged4 = await page.evaluate(async () => (await (await fetch('/api/state')).json()).staged.find((e) => e.id === 4));
  check(staged4 && staged4.release === '1999 · Next One · CD · UK', 'the chosen release is staged with it');
  await page.goto(BASE + '/app');
  await page.waitForSelector('.queue');
  await page.click('[data-tab="staged"]');
  const row4 = page.locator('.stagedrow:has([data-approve="4"])');
  check(await row4.locator('.rdetail').isVisible() && (await row4.locator('.rdetail').textContent()) === 'Release: 1999 · Next One · CD · UK'
    && await row4.locator('a.rlink [role="button"], a.rlink button').count() === 0,
    'the Staged row says which release, with nothing to press inside its link');
  if (process.env.SIFT_SHOT) await page.screenshot({ path: process.env.SIFT_SHOT });
  await page.evaluate(async () => {
    const { csrf } = await (await fetch('/api/csrf')).json();
    await fetch('/api/unstage', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF': csrf }, body: JSON.stringify({ ids: [4] }) });
  });

  console.log('buffering');
  await page.goto(BASE + '/app#/album/2');
  await page.waitForSelector('.play[data-side="flac"]');
  await page.route('**/api/audio/**', async (r) => { await new Promise((res) => setTimeout(res, 1500)); await r.continue(); });
  await page.click('.play[data-side="flac"]');
  await page.waitForTimeout(400);
  check(await page.locator('#pp.loading').count() === 1 && await page.locator('.play.on.loading').count() === 1
    && (await page.locator('#ptime').textContent()) === 'Loading…', 'a track still loading spins, and says so');
  await page.waitForFunction(() => !document.querySelector('#pp.loading'), null, { timeout: 8000 }).catch(() => {});
  check(await page.locator('.loading').count() === 0, 'and stops once it plays');
  await page.unroute('**/api/audio/**');
  await page.click('#pclose');

  console.log('previous and next');
  await page.goto(BASE + '/app#/album/1');
  await page.waitForSelector('.play[data-side="mp3"]');
  await page.locator('.play[data-side="mp3"]').first().click();
  await page.waitForTimeout(300);
  check(await page.locator('#pprev').isDisabled() && await page.locator('#pnext').isEnabled(), 'on the first track only Next is offered');
  await page.click('#pnext');
  await page.waitForTimeout(300);
  check((await page.locator('#ptitle').textContent()) === 'Two' && await page.locator('#pprev').isEnabled(), 'Next plays the next track');
  await page.click('#pprev');
  await page.waitForTimeout(300);
  check((await page.locator('#ptitle').textContent()) === 'One', 'and Previous goes back');
  // the player kept playing when we left the album, and both bars dock at the foot of the page
  await page.evaluate(() => { location.hash = '#/'; });
  await page.waitForSelector('.queue');
  await page.click('#selecting');
  check(await page.evaluate(() => {
    const b = document.getElementById('selbar').getBoundingClientRect();
    const at = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
    return !document.getElementById('player').hidden && b.height > 0 && document.getElementById('selbar').contains(at);
  }), 'the selection bar sits clear of the player, not under it');
  await page.click('#selcancel');
  await page.goto(BASE + '/app#/album/1');
  await page.waitForSelector('.play[data-side="mp3"]');
  await page.click('#pclose');
  errors.length = 0; // the album has no audio files, so the decks' load errors are expected here

  console.log('one album and bin view');
  await openAlbum();
  await page.click('#tone');
  await page.click('#dok');
  await page.waitForTimeout(1500);
  check(calls().some((c) => c.endsWith('one-album 1 on')), 'one album sent');
  await page.goto(BASE + '/app');
  await page.waitForSelector('.queue');
  await page.evaluate(() => { location.hash = '#/bin'; });
  await page.waitForSelector('.binrow');
  check((await page.locator('.binrow .rreason').first().textContent()).startsWith('FLAC tracks renumbered'), 'bin names a reorder');
  await page.selectOption('#retention', '30');
  await page.waitForSelector('#emptyold');
  check((await page.locator('#emptyold').textContent()) === 'Empty 1 older than 30 days (2.0 GB)', 'a retention setting offers to empty the old part');
  await page.click('#emptyold');
  await page.fill('#dpassword', 'ui-test-password-long');
  await page.click('#dok');
  await page.waitForTimeout(1500);
  check(calls().some((c) => c.endsWith('empty-bin 30')), 'with the password, only the old part is emptied');
  await page.evaluate(() => { location.hash = '#/'; });
  await page.evaluate(() => { location.hash = '#/bin'; });
  await page.waitForSelector('#empty');
  await page.click('#empty');
  await page.fill('#dpassword', 'not-the-password');
  await page.click('#dok');
  await page.waitForSelector('#derror:visible', { timeout: 5000 }).catch(() => {});
  check((await page.locator('#derror').textContent()) === 'Wrong password.' && await page.locator('#dialog').isVisible()
    && !calls().some((c) => c.endsWith(' empty-bin')), 'a wrong password empties nothing, and asks again');
  // the browser logs the refusal (a 401) as a console error: expected here
  errors.splice(0, errors.length, ...errors.filter((m) => !m.includes('status of 401')));
  await page.click('#dcancel');
  await page.click('[data-undo="e1"]');
  await page.click('#dok');
  await page.waitForTimeout(1500);
  check(calls().some((c) => c.endsWith('undo e1')), 'Undo asks, then sends that bin entry');
  await page.evaluate(() => { location.hash = '#/history'; });
  await page.waitForSelector('.tiles');
  check((await page.locator('.histrow .rtitle').first().textContent()) === 'Band — Record' && await page.locator('.tile').count() === 4, 'history lists decisions with totals');
  console.log('recently added');
  await page.evaluate(() => { location.hash = '#/added'; });
  await page.waitForSelector('.addedrow');
  check(JSON.stringify(await page.locator('.addedrow .rtitle').allTextContents()) === JSON.stringify(['Newest — Added', 'Middle — Imported', 'Older — Kept With A Title Long Enough To Need A Second Line On A Phone, And Then Some More Words Past It']),
    'Recently added lists albums newest first');
  // at phone width (390) a long title wraps to two lines, no more, and a cover-less square says so
  const [oneLine, longTitle] = await page.evaluate(() => [...document.querySelectorAll('.addedrow .rtitle')].filter((_, i) => i !== 1)
    .map((e) => e.getBoundingClientRect().height));
  check(longTitle > oneLine * 1.5 && longTitle < oneLine * 2.5, `a long title wraps to two lines (${oneLine} → ${longTitle} px)`);
  await page.waitForSelector('.addedrow span.thumb.none');
  check(await page.evaluate(() => [...document.querySelectorAll('.addedrow .thumb:not(a)')].every((t) => t.matches('span.none')
    && getComputedStyle(t, '::after').content === '"No artwork"')), 'a row with no cover shows a No artwork mark');
  check(JSON.stringify(await page.locator('#view .bandhead').allTextContents()) === JSON.stringify(['Week of 7 Dec 20262 albums', 'Week of 16 Nov 20261 album']),
    'a board per week, headed by its Monday and count');
  check((await page.locator('.addedrow .rreason').first().textContent()) === 'Added with Add an album · 10 Dec 2026' && !(await page.content()).includes('/secret/'),
    'each row says how and when it arrived, and no folder reaches the page');
  check(await page.evaluate(() => [...document.querySelectorAll('.addedrow .rreason')].every((e) => e.scrollWidth <= e.clientWidth)),
    'at phone width the date beside Play wraps rather than being cut off');
  check(await page.locator('#menupop a[href="#/added"]').count() === 1, 'the menu links to it');
  // Play: this server never connects to Roon (SIFT_NO_ROON), so no zone is awake and the head says why
  await page.waitForSelector('#addzone .hint', { timeout: 8000 });
  const awayHint = await page.locator('#addzone .hint').textContent();
  check(awayHint === 'Sift can\'t reach Roon just now. Tap Play again in a minute.' && await page.locator('.addedrow [data-play]').count() === 3,
    `each row has Play, and with Roon away the zone picker says so (${awayHint})`);
  const plays = [];
  let zoneList = [{ id: 'z1', name: 'Kitchen', state: 'stopped' }, { id: 'z2', name: 'Lounge', state: 'playing' }];
  await page.route('**/api/zones', (r) => r.fulfill({ contentType: 'application/json', body: JSON.stringify({ zones: zoneList }) }));
  await page.route('**/api/added/play/*', (r) => {
    const body = r.request().postDataJSON();
    plays.push([r.request().url().split('/').pop(), body]);
    const result = plays.length === 1 ? { result: 'found' } : plays.length === 2 ? { result: 'not_found' } : { result: 'no_zone', error: 'That zone has gone to sleep. Pick another.' };
    r.fulfill({ contentType: 'application/json', body: JSON.stringify(result) });
  });
  await page.locator('.addedrow [data-play]').first().click();
  await page.waitForSelector('#zone');
  await page.waitForFunction(() => !document.querySelector('#toast').hidden);
  const ids = await page.evaluate(() => [...document.querySelectorAll('[data-play]')].map((b) => b.dataset.play));
  check(JSON.stringify(plays[0]) === JSON.stringify([ids[0], { zone: 'z1' }]) && (await page.locator('#toast').textContent()) === 'Playing in Kitchen'
    && await page.locator('#zone option').nth(1).textContent() === 'Lounge (playing)',
    'Play looks for a zone again, sends only the id and a zone, and says where it plays');
  check(await page.evaluate(() => [...document.querySelectorAll('.addedrow [data-play]'), document.querySelector('#zone')].every((e) => e.getBoundingClientRect().height >= 44))
    && await page.getByRole('button', { name: 'Play Newest — Added in Roon' }).count() === 1 && await page.getByRole('combobox', { name: /^Play in/ }).count() === 1
    && await page.locator('.addedrow .rnote[role="status"]').count() === 3, 'Play and the picker are thumb-sized, each Play names its album, the picker is Play in, and row notes are announced');
  await page.selectOption('#zone', 'z2');
  await page.locator('.addedrow [data-play]').nth(1).click();
  await page.waitForSelector('.addedrow .rnote:not([hidden])');
  check(JSON.stringify(plays[1]) === JSON.stringify([ids[1], { zone: 'z2' }]) && (await page.locator('.addedrow').nth(1).locator('.rnote').textContent()) === 'Roon doesn\'t have this album.'
    && await page.evaluate(() => localStorage.getItem('sift-zone')) === 'z2', 'an album Roon lacks says so on its row, and the zone is kept');
  zoneList = [];
  await page.locator('.addedrow [data-play]').nth(2).click();
  await page.waitForSelector('#addzone .hint');
  check((await page.locator('.addedrow').nth(2).locator('.rnote').textContent()) === 'That zone has gone to sleep. Pick another.'
    && (await page.locator('#addzone .hint').textContent()) === 'No Roon zone is awake', 'a zone gone to sleep says so on the row, and the picker gives way to No Roon zone is awake');
  await page.unroute('**/api/zones');
  await page.unroute('**/api/added/play/*');
  // an album in Missing artwork: its No artwork mark opens that album's Edit artwork by id, and comes back here once written
  const fix = page.locator('.addedrow a.thumb.none');
  check(await fix.count() === 1 && await fix.getAttribute('href') === `#/art/${ART}` && await page.locator('.addedrow').nth(1).locator('a.thumb').count() === 1
    && /^"No artwork\\a ?Tap to fix"$/i.test(await fix.evaluate((t) => getComputedStyle(t, '::after').content)), 'a row whose files have no picture links its mark, which says Tap to fix, to Edit artwork by id');
  await fix.click();
  await page.waitForSelector('.artgrid');
  check((await page.locator('.albumnav .back').textContent()) === 'Back to Recently added' && await page.locator('.albumnav .pager').count() === 0,
    'Edit artwork opened from Recently added leads back there, without stepping through Missing artwork');
  await page.locator('[data-use="0"]').click();
  await page.click('#dok');
  await page.waitForTimeout(1500);
  check(calls().some((c) => new RegExp(` art ${ART} \\S+-0\\.jpg$`).test(c)) && new URL(page.url()).hash === '#/added',
    'Use this writes the picture through sift.py art (Undo from the bin), then Recently added shows again');
  // once written the album leaves Missing artwork (as sift.py art does): the row shows its cover, fetched afresh
  const artFile = path.join(STATE, 'artwork.json'), artClean = fs.readFileSync(artFile, 'utf8');
  fs.writeFileSync(artFile, JSON.stringify({ items: JSON.parse(artClean).items.filter((i) => i.id !== ART) }));
  execFileSync('ffmpeg', ['-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=red:s=8x8', '-frames:v', '1', path.join(T, 'fixed.png')]);
  await page.route('**/api/added/cover/*', (r) => r.fulfill({ contentType: 'image/png', body: fs.readFileSync(path.join(T, 'fixed.png')) }));
  await page.evaluate(() => { location.hash = '#/'; });
  await page.evaluate(() => { location.hash = '#/added'; });
  await page.waitForSelector('.addedrow img.thumb');
  const fixed = page.locator('.addedrow').nth(1);
  check(await fixed.locator('a.thumb').count() === 0 && /^\/api\/added\/cover\/[0-9a-f]{16}\?v=/.test(await fixed.locator('img.thumb').getAttribute('src'))
    && await fixed.locator('img.thumb').evaluate((i) => i.complete && i.naturalWidth === 8), 'the row then shows the new cover, not a cached blank, and no No artwork mark');
  await page.unroute('**/api/added/cover/*');
  fs.writeFileSync(artFile, artClean);
  const addedFile = path.join(STATE, 'added.json');
  const addedClean = fs.readFileSync(addedFile, 'utf8');
  fs.writeFileSync(addedFile, '[]');
  await page.reload();
  await page.waitForSelector('#view .empty');
  check((await page.locator('#view .empty').textContent()).startsWith('Nothing added yet'), 'an empty list says so');
  fs.writeFileSync(addedFile, addedClean);
  console.log('hostile tag text');
  // tags and Lidarr text are the only strings the page shows that no one here wrote
  const queueFile2 = path.join(STATE, 'queue.json');
  const clean = fs.readFileSync(queueFile2, 'utf8');
  const bad = '<img src=x onerror="window.pwned=1">';
  const hostile = JSON.parse(clean);
  const h = hostile.items.find((i) => i.id === 1);
  Object.assign(h, { artist: bad, title: bad, reasons: [bad] });
  h.flac.tracks[0].title = bad;
  fs.writeFileSync(queueFile2, JSON.stringify(hostile));
  await page.goto(BASE + '/app');
  await page.waitForSelector('.queue');
  await page.click('[data-tab="different"]');
  await page.click('a.row[href="#/album/1"]');
  await page.waitForSelector('.tracks');
  await page.waitForTimeout(500);
  check(await page.evaluate(() => window.pwned === undefined && !document.querySelector('img[src="x"]'))
    && (await page.content()).includes('&lt;img src=x'), 'is shown as text, never run');
  fs.writeFileSync(queueFile2, clean);

  console.log('downloads');
  await page.goto(BASE + '/app');
  await page.waitForSelector('.queue');
  await page.click('[data-tab="downloads"]');
  check((await page.locator('#q-downloads a.row .rtitle').textContent()) === 'Someone — Found It'
    && (await page.locator('#q-downloads a.row .rreason').textContent()) === "Lidarr-FLAC doesn't know this album: add it first"
    && (await page.locator('#q-downloads .badge', { hasText: 'from seeder' }).count()) === 1, 'the Downloads tab lists a download with why it waits and who it came from');
  await page.click('#q-downloads a.row');
  await page.waitForSelector('[data-act="add"]');
  check((await page.locator('.decisions button').allTextContents()).join('|') === 'Add to Lidarr|Put in the bin', 'a download Lidarr does not know offers Add and Put in the bin');
  check((await page.locator('.trow').count()) === 1 && (await page.locator('.trow .badge.warn').textContent()) === 'no track'
    && (await page.locator('.reasons li', { hasText: 'MusicBrainz has Someone — Found It (2020), ep' }).count()) === 1, 'each file shows how Lidarr would file it, and what Add would add');
  await page.click('.trow .play');
  await page.waitForSelector('#player:not([hidden])');
  check((await page.locator('#pside').textContent()) === 'FLAC' && await page.locator('#ab').isDisabled(), "a download's track plays, with no other version to A/B");
  await page.click('#pclose');
  await page.click('[data-act="add"]');
  check((await page.locator('#dbody').textContent()).startsWith('Someone — Found It (2020) is added to Lidarr-FLAC unmonitored'), 'Add says what it adds');
  await page.click('#dok');
  await page.waitForTimeout(1500);
  check(calls().some((c) => c.endsWith('download 700000001 add')), 'Add is sent');
  await page.click('[data-act="bin"]');
  await page.click('#dok');
  await page.waitForTimeout(1500);
  check(calls().some((c) => c.endsWith('download 700000001 bin')) && (location => true)(), 'Put in the bin is sent');

  console.log('artwork');
  await page.goto(BASE + '/app#/album/2');
  await page.waitForSelector('#tartweb');
  check((await page.locator('#tartweb').textContent()) === 'Edit artwork' && await page.locator('#tart').count() === 0, 'an album offers Edit artwork, and no separate Set artwork');
  await page.setInputFiles('#artfile', { name: 'front.png', mimeType: 'image/png', buffer: Buffer.alloc(2048, 3) });
  check((await page.locator('#dbody').textContent()).startsWith('front.png (0 MB) goes into 1 file of Other — Fine'), 'dropping a picture asks first, naming the album and its files');
  await page.click('#dok');
  await page.waitForTimeout(1500);
  check(calls().some((c) => / art 2 .*\.png$/.test(c)), 'and the picture is sent for the album on screen');

  console.log('artwork online for a queue album');
  await page.goto(BASE + '/app#/album/2');
  await page.waitForSelector('#tartweb');
  check((await page.locator('#tartweb').getAttribute('href')) === '#/art/q2', 'Edit artwork opens its search');
  await page.click('#tartweb');
  await page.waitForSelector('.artgrid');
  check((await page.locator('.artcand').count()) === 1 && (await page.locator('.qname').textContent()) === 'Artwork online'
    && await page.locator('#artskip').count() === 0 && (await page.locator('.back').getAttribute('href')) === '#/album/2',
    'it shows what was found, without Skip, and leads back to the album');
  check(await page.locator('#tart').isVisible(), 'Set artwork from a file is there');
  await page.click('[data-use="0"]');
  check((await page.locator('#dbody').textContent()).includes('1400 × 1400 picture from Deezer'), 'using one asks first');
  await page.click('#dok');
  await page.waitForTimeout(1500);
  check(calls().some((c) => / art 2 \S+q2-\S+-0\.jpg$/.test(c)), 'and writes it into the queue album');
  check(new URL(page.url()).hash === '#/album/2', 'then goes back to the album');
  await page.goto(BASE + '/app#/download/700000001');
  await page.waitForSelector('#tartweb');
  check((await page.locator('#tartweb').getAttribute('href')) === '#/art/d700000001', 'a download offers it too');

  console.log('still wanted');
  await page.goto(BASE + '/app#/');
  await page.reload();
  await page.click('[data-tab="wanted"]');
  await page.waitForSelector('#q-wanted');
  check((await page.locator('#q-wanted .rtitle').first().textContent()) === 'Wanted One — Still Out There'
    && await page.locator('#q-wanted a.row').count() === 0, "the Still wanted tab lists Soularr's albums, with nothing to open");
  check(await page.locator('#q-wanted img[src="/api/cover/w4242"]').count() === 1, 'with its cover');
  await page.click('[data-unwant="4242"]');
  check((await page.locator('#dtitle').textContent()) === 'Stop looking for this album?', 'Remove asks first');
  await page.keyboard.press('Escape');
  check(await page.locator('#q-wanted [data-retry]').count() === 1
    && (await page.locator('#q-wanted .row').nth(1).textContent()).includes('Skipped after a failed import'),
    'an album Soularr skips says so, and only it offers Try again');
  await page.click('[data-retry="4343"]');
  check((await page.locator('#dtitle').textContent()) === 'Try again for this album?', 'Try again asks first');
  await page.click('#dok');
  await page.waitForFunction(() => !document.querySelector('#dialog').open);
  for (let k = 0; k < 20 && !calls().some((c) => c.endsWith('want-retry 4343')); k++) await page.waitForTimeout(100);
  check(calls().some((c) => c.endsWith('want-retry 4343')), 'and then runs it by the album id');
  await page.click('#q-wanted a[href="#/want"]');
  await page.fill('#wantterm', 'fresh face new one');
  await page.click('#wantgo');
  await page.waitForSelector('#wantlist .row');
  check(calls().some((c) => c.endsWith('want-search fresh face new one')), 'Add an album searches with what was typed');
  check((await page.locator('#wantlist .row').first().textContent()).includes('deluxe') && await page.locator('#wantlist [data-want]').count() === 1
    && (await page.locator('#wantlist .row').nth(1).textContent()).includes('Already wanted'),
    'the results show each album with its type and note, and one already wanted has nothing to press');
  await page.waitForFunction(() => document.querySelectorAll('#wantlist .row > .thumb.none').length === 2);
  check(await page.locator('#wantlist .row > .thumb').count() === 2, 'a result with no cover to be had shows the empty square');
  await page.click('[data-want="0"]');
  check((await page.locator('#dtitle').textContent()) === 'Look for this album?', 'Look for it asks first');
  await page.click('#dok');
  await page.waitForFunction(() => location.hash === '#/' || location.hash === '');
  check(calls().some((c) => c.endsWith('want-add 1765000000000 0')), 'and then adds it by its place in the search');

  console.log('missing artwork');
  await page.click('[data-tab="artwork"]');
  await page.waitForSelector('#q-artwork');
  check((await page.locator('#q-artwork .row').count()) === 2 && await page.locator(`#q-artwork img[src="/api/artwork/${ART}/pic/0"]`).count() === 1,
    'the Missing artwork tab lists both albums, the searched one showing its suggestion');
  check((await page.locator('#q-artwork .rtitle').first().textContent()) === 'Bare — One', 'the suggestion comes first, ahead of Able in artist order');
  check((await page.locator('#artfind').textContent()).includes('the 1 not searched') && (await page.locator('#artuse').textContent()).includes('Use 1 suggestion'),
    'it offers to search the one not searched, and to use the one suggestion');
  check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'nothing spills sideways on a phone');
  await page.click('#artuse');
  check((await page.locator('#dtitle').textContent()) === 'Write 1 picture?', 'using the suggestions asks first');
  await page.click('#dok');
  await page.waitForTimeout(1500);
  check(calls().some((c) => new RegExp(` art-many ${ART} \\S+-0\\.jpg$`).test(c)), 'and writes them as one job');
  await page.goto(BASE + `/app#/art/${ART}`);
  await page.waitForSelector('.artgrid');
  check((await page.locator('.artcand').count()) === 2 && (await page.locator('.artcand.picked figcaption').textContent()).includes('1200 × 1200'),
    'an album\'s page shows each picture found, with its size, the suggestion marked');
  check((await page.locator('.diag').textContent()).includes('1 under 1000 px left out'), 'and says how many smaller ones were left out');
  check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'the pictures fit a phone\'s width');
  await page.locator('[data-use="1"]').click();
  check((await page.locator('#dbody').textContent()).includes('3000 × 3000 picture from Apple Music'), 'choosing another asks first, naming its size and source');
  await page.click('#dok');
  await page.waitForTimeout(1500);
  check(calls().some((c) => new RegExp(` art ${ART} \\S+-1\\.jpg$`).test(c)), 'and writes that one, by its index');
  check(new URL(page.url()).hash === '#/', 'once written, it goes back to the list');
  await page.goto(BASE + `/app#/art/${ART}`);
  await page.waitForSelector('#artskip');
  await page.click('#artskip');
  await page.waitForSelector('#artskip:has-text("Suggest again")');
  check(true, 'Skip turns into Suggest again');
  await page.click('#artskip');
  await page.waitForSelector('#artskip:has-text("Skip")');

  console.log('selecting on Missing artwork');
  await page.goto(BASE + '/app#/');
  await page.click('[data-tab="artwork"]');
  await page.click('#selecting');
  await page.waitForSelector('#q-artwork input.pick');
  check(await page.locator('[data-artpick="suggested"]').count() === 1 && await page.locator('[data-artpick="unsearched"]').count() === 1
    && await page.locator('[data-artpick="choose"]').count() === 0, 'Select offers quick picks for the groups the list has');
  check(await page.locator('[data-many="keep_flac"]').isHidden() && await page.locator('[data-art="find"]').isVisible(),
    'the bar offers artwork actions, not album decisions');
  await page.click('[data-all="artwork"]');
  check((await page.locator('#selcount').textContent()) === '2 selected' && (await page.locator('[data-art="use"]').textContent()) === 'Use suggestions (1)'
    && (await page.locator('[data-art="find"]').textContent()) === 'Find artwork' && (await page.locator('[data-art="skip"]').textContent()) === 'Skip (1)'
    && await page.locator('[data-art="unskip"]').isHidden(), 'each action counts the ticked albums it applies to');
  check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'the bar and quick picks fit a phone');
  await page.click('[data-art="skip"]');
  await page.waitForSelector('#q-artwork .badge.muted');
  check((await page.locator('#q-artwork .row').last().textContent()).includes('Bare') && !(await page.locator('#selbar').isVisible()),
    'Skip on the ticked albums skips them, sinks them to the bottom, and ends Select');
  await page.click('#selecting');
  await page.click('[data-all="artwork"]');
  check(await page.locator('[data-art="unskip"]').isVisible(), 'Suggest again appears once a ticked album is skipped');
  await page.click('[data-art="unskip"]');
  await page.waitForSelector('#q-artwork .badge.decision');
  check(true, 'and puts the suggestion back');
  await page.click('#selecting');
  await page.click('[data-artpick="suggested"]');
  await page.click('[data-art="use"]');
  check((await page.locator('#dtitle').textContent()) === 'Write 1 picture?', 'Use suggestions on the ticked albums asks first');
  await page.click('#dok');
  await page.waitForTimeout(1500);
  check(calls().filter((c) => c.includes(' art-many ')).length === 2, 'and writes them');
  await page.goto(BASE + '/app#/');
  await page.click('#selecting');
  await page.click('[data-artpick="unsearched"]');
  check((await page.locator('#selcount').textContent()) === '1 selected', 'a quick pick ticks just that group');
  console.log('previous and next on Missing artwork');
  await page.goto(BASE + `/app#/art/${ART}`);
  await page.waitForSelector('#artskip');
  check(await page.locator('#earlier').isDisabled() && (await page.locator('.albumnav .pager').textContent()).includes('1 of 2'),
    'the first album in the list offers Next album only');
  await page.click('#later');
  await page.waitForSelector('#earlier:not([disabled])');
  check(new URL(page.url()).hash !== `#/art/${ART}` && (await page.locator('.albumnav .pager').textContent()).includes('2 of 2'),
    'Next album opens the next one in the list, and Previous comes back');
  await page.click('#earlier');
  await page.waitForSelector('#artskip');
  check(new URL(page.url()).hash === `#/art/${ART}`, 'Previous goes back to the first');
  check(errors.length === 0, `no script errors${errors.length ? ': ' + errors.join(' | ') : ''}`);
} finally {
  await browser.close();
  server.kill();
  fs.rmSync(T, { recursive: true, force: true });
}
console.log(failures ? `\n${failures} FAILED` : '\nall passed');
process.exit(failures ? 1 : 0);
