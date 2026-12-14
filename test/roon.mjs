// node test/roon.mjs — the Roon connection keeps retrying when the handshake fails, which Node's
// WebSocket reports with 'error' and no 'close' (that once left Sleeve disconnected for eight days)
import assert from 'node:assert/strict';
import net from 'node:net';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { createRequire } from 'node:module';
const { Roon, findAlbum } = createRequire(import.meta.url)('../lib/roon.js');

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
