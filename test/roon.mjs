// node test/roon.mjs — the Roon connection keeps retrying when the handshake fails, which Node's
// WebSocket reports with 'error' and no 'close' (that once left Sleeve disconnected for eight days)
import assert from 'node:assert/strict';
import net from 'node:net';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { createRequire } from 'node:module';
const { Roon, findAlbum, playAdded, plain } = createRequire(import.meta.url)('../lib/roon.js');

// Play finds the album by artist and title: exact first, else loose; never an unrelated album
const lib = [
  { hint: 'list', title: '夜に駆ける', subtitle: 'YOASOBI', item_key: 'yoasobi' },
  { hint: 'list', title: 'ガラス', subtitle: '中島みゆき', item_key: 'garasu' },
  { hint: 'list', title: 'Sigur Rós', subtitle: 'Ágætis byrjun', item_key: 'sigur' },
  { hint: 'list', title: 'Мой рок-н-ролл', subtitle: 'Би-2', item_key: 'cyr' },
  { hint: 'list', title: 'Τα Τραγούδια', subtitle: 'Ελληνικά', item_key: 'greek' },
  { hint: 'list', title: 'Hồ Chí Minh', subtitle: 'Việt', item_key: 'viet' },
  { hint: 'list', title: '!!!', subtitle: '???', item_key: 'punct' },
  { hint: 'action_list', title: 'Blue', subtitle: 'Joni Mitchell', item_key: 'action' },
];
const key = (want) => (findAlbum(lib, want) || {}).item_key;
assert.equal(key({ title: '夜に駆ける', artist: 'YOASOBI' }), 'yoasobi');
assert.equal(key({ title: '夜に駆ける', artist: 'yoasobi' }), 'yoasobi', 'case is loose');
assert.equal(key({ title: 'sigur ros', artist: 'Agaetis byrjun' }) ?? 'none', 'none', 'æ is a letter of its own');
assert.equal(key({ title: 'Sigur Ros', artist: 'Ágætis byrjun' }), 'sigur', 'Latin accents are loose');
assert.equal(key({ title: '別の歌', artist: '別の人' }), undefined, 'other Japanese names don\'t match');
assert.equal(key({ title: 'カラス', artist: '中島みゆき' }), undefined, 'dakuten count: カラス is not ガラス');
assert.equal(key({ title: 'мой рок-н-ролл', artist: 'би-2' }), 'cyr', 'Cyrillic case is loose');
assert.equal(key({ title: 'Мои рок-н-ролл', artist: 'Би-2' }), undefined, 'Cyrillic breve counts: й is not и');
assert.equal(key({ title: 'Τα Τραγουδια', artist: 'Ελληνικά' }), undefined, 'Greek tonos counts');
assert.equal(key({ title: 'Ho Chi Minh', artist: 'Viet' }), 'viet', 'stacked Latin accents are loose');
assert.equal(key({ title: '!!!', artist: '???' }), 'punct', 'an exact name still matches');
assert.equal(key({ title: '...', artist: '---' }), undefined, 'a name that loosens to nothing never matches loosely');
assert.equal(key({ title: 'Blue', artist: 'Joni Mitchell' }), undefined, 'only albums, not actions');

// playAdded: found, not found, no zone awake, a zone that went to sleep, and other failures thrown
const fake = (zones, lib) => ({
  played: null,
  zones: async () => { if (zones instanceof Error) throw zones; return zones; },
  async play(album, zone) {
    if (!lib.includes(album.title)) throw Object.assign(new Error('Not found in Roon'), { code: 'not_found' });
    if (album.title === 'Broken') throw new Error('Roon offered no Play Now');
    this.played = { ...album, zone };
  },
});
const den = [{ id: 'den', name: 'Den', state: 'stopped' }];
const r1 = fake(den, ['Blue', 'Broken']);
assert.deepEqual(await playAdded(r1, { artist: 'Joni Mitchell', title: 'Blue', _dest: '/x' }, 'den'), { result: 'found' });
assert.deepEqual(r1.played, { artist: 'Joni Mitchell', title: 'Blue', zone: 'den' }, 'only artist and title go to Roon');
assert.deepEqual(await playAdded(r1, { artist: 'A', title: 'Gone' }, 'den'), { result: 'not_found' });
assert.equal((await playAdded(fake([], ['Blue']), { artist: 'A', title: 'Blue' }, 'den')).result, 'no_zone');
assert.equal((await playAdded(fake(new Error('not connected to Roon'), []), { artist: 'A', title: 'Blue' }, 'den')).result, 'no_zone');
const r2 = fake(den, ['Blue']);
assert.equal((await playAdded(r2, { artist: 'A', title: 'Blue' }, 'kitchen')).result, 'no_zone', 'a zone Roon doesn\'t list now');
assert.equal(r2.played, null, 'and nothing plays');
await assert.rejects(playAdded(r1, { artist: 'A', title: 'Broken' }, 'den'), /no Play Now/);

// errors reaching the browser: Sift's own messages as they are, never Roon's or Node's text (a path)
assert.equal(plain(new Error('not connected to Roon')), 'Sift can\'t reach Roon just now. Tap Play again in a minute.');
assert.equal(plain(new Error('Roon offered no Play Now')), 'Roon can\'t play this album.');
assert.equal(plain(new Error('Roon: InvalidRequest')), 'Roon couldn\'t play that. Tap Play again.');
for (const raw of ['Roon: InvalidRequest — /mnt/roon-data/music-flac/A/B/01.flac unreadable',
  "ENOENT: no such file or directory, open '/home/simon/sift/state/roon.json'"]) {
  assert.ok(!/\//.test(plain(new Error(raw))), 'no path from ' + raw);
}
assert.ok(!/\//.test(plain(undefined)));
const leaky = fake(new Error('Roon: Error — /mnt/roon-data/music-flac/x.flac'), []);
assert.ok(!/\//.test((await playAdded(leaky, { artist: 'A', title: 'Blue' }, 'den')).error), 'no_zone hides Roon\'s text');
assert.match((await playAdded(leaky, { artist: 'A', title: 'Blue' }, 'den'))._err, /x\.flac/, 'Roon\'s text kept for audit.log');

// zones: only id, name and state reach the browser, never Roon's now playing or outputs
const zr = new Roon({ state: os.tmpdir() });
zr.ready = async () => {};
zr.request = async () => ({ zones: [{ zone_id: 'den', display_name: 'Den', state: 'playing',
  now_playing: { two_line: { line1: 'Blue' } }, outputs: [{ output_id: 'o1' }] }] });
assert.deepEqual(await zr.zones(), [{ id: 'den', name: 'Den', state: 'playing' }]);

// Roon.play walks album → its first action list → Play Now, from Roon's own answers; never a stand-in
const menuRoon = (actions) => {
  const r = new Roon({ state: os.tmpdir() });
  r.ready = async () => {};
  r.sent = [];
  const lists = { '': [{ hint: 'list', title: 'Blue', subtitle: 'Joni Mitchell', item_key: 'blue' }],
    blue: [{ hint: 'action_list', title: 'Play Album', item_key: 'menu' }, { hint: 'action_list', title: 'All I Want', item_key: 't1' }],
    menu: actions.map((title, i) => ({ hint: 'action', title, item_key: `a${i}` })) };
  let at = '';
  r.request = async (name, body) => {
    r.sent.push([name.split('/').pop(), body.item_key]);
    if (name.endsWith('/load')) return { items: lists[at] || [], list: { count: (lists[at] || []).length } };
    if (body.pop_all) at = ''; else if (body.item_key) at = body.item_key;
    return { list: { level: 1 } };
  };
  return r;
};
const good = menuRoon(['Add Next', 'Start Radio', 'Play Now', 'Queue']);
assert.deepEqual(await good.play({ title: 'Blue', artist: 'Joni Mitchell' }, 'den'), { ok: true });
assert.deepEqual(good.sent.filter(([v]) => v === 'browse').map(([, k]) => k), [undefined, 'blue', 'menu', 'a2'], 'browses to Play Album, then presses Play Now only');
for (const offer of [['Add Next'], ['Start Radio'], ['Add Next', 'Start Radio', 'Queue'], []]) {
  const bad = menuRoon(offer);
  await assert.rejects(bad.play({ title: 'Blue', artist: 'Joni Mitchell' }, 'den'), /Play Now/, `refuses ${offer.join(', ') || 'an empty menu'}`);
  assert.ok(!bad.sent.some(([v, k]) => v === 'browse' && /^a\d/.test(k)), 'and presses nothing in the menu');
}
await assert.rejects(menuRoon(['Play Now']).play({ title: 'Red', artist: 'Joni Mitchell' }, 'den'), (e) => e.code === 'not_found');

const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'sift-roon-'));
// a "Roon" that takes the connection and drops it mid-handshake, as one restarting does
const srv = net.createServer((c) => c.destroy());
await new Promise((r) => srv.listen(0, '127.0.0.1', r));
const roon = new Roon({ state: dir, port: srv.address().port });
try {
  roon.start();
  const until = Date.now() + 5000;
  while (!roon.retry && Date.now() < until) await new Promise((r) => setTimeout(r, 50));
  assert.ok(roon.retry, 'a failed handshake schedules another attempt');
  assert.equal(roon.ws, null);
  assert.equal(roon.status, 'off');
  // only browse and get_zones go out: never transport control
  await assert.rejects(roon.request('com.roonlabs.transport:2/control', {}), /Sift doesn't ask Roon/);
  await assert.rejects(roon.play({ title: 'A', artist: 'B' }), /no zone chosen/);
  console.log('roon ok');
} finally {
  roon.stop();
  srv.close();
  await fs.rm(dir, { recursive: true, force: true });
}
