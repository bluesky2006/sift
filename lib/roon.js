'use strict';
// Roon: Sift registers with the Roon Server on roon as its own extension, to start an album from
// the Recently added page. A copy of Sleeve's lib/roon.js (14 Dec 2026), trimmed to what Play
// needs; Crate keeps its own copy the same way. Copied, not required from ~/sleeve or called
// through Sleeve's API, so Sift never depends on Sleeve running or on Sleeve's code staying put
// (wiki: Sift/roon). A fix to the connection code belongs in Sleeve's copy too.
//
// The first time, Roon lists Sift under Settings → Extensions and it waits there until Simon
// presses Enable; the token Roon then gives is kept in STATE/roon.json.
//
// What Sift asks for, and all request() will send:
//   browse     walk one album to its "Play Album" → "Play Now" action, in the zone Simon picked
//   transport  get_zones only, to list the zones. No pause, seek, volume or queue calls.

const fsp = require('fs/promises');
const path = require('path');

const EXTENSION = {
  extension_id: 'uk.busby.sift',
  display_name: 'Sift',
  display_version: '1.0',
  publisher: 'Simon Busby',
  email: 'simon.busby@gmail.com',
  website: 'http://100.70.110.7:8305',
  required_services: ['com.roonlabs.browse:1', 'com.roonlabs.transport:2'],
  optional_services: [],
  provided_services: ['com.roonlabs.ping:1'],
};
const REGISTRY = 'com.roonlabs.registry:1';
const BROWSE = 'com.roonlabs.browse:1';
const TRANSPORT = 'com.roonlabs.transport:2';
const PAGE = 500;
const MAX_ITEMS = 50000;
const ALLOWED = new Set([
  `${REGISTRY}/info`, `${REGISTRY}/register`,
  `${BROWSE}/browse`, `${BROWSE}/load`,
  `${TRANSPORT}/get_zones`,
]);
const TIMEOUT = 30000;

function encode(first, id, body) {
  let head = `MOO/1 ${first}\nRequest-Id: ${id}\n`;
  let buf = Buffer.alloc(0);
  if (body !== undefined) {
    buf = Buffer.from(JSON.stringify(body));
    head += `Content-Length: ${buf.length}\nContent-Type: application/json\n`;
  }
  return Buffer.concat([Buffer.from(head + '\n'), buf]);
}

// A JSON body is parsed; anything else (an image) is handed back as { contentType, data }
function decode(data) {
  const buf = Buffer.from(data);
  const end = buf.indexOf('\n\n');
  if (end < 0) return null;
  const lines = buf.subarray(0, end).toString().split('\n');
  const m = /^MOO\/1 (\w+) (.*)$/.exec(lines[0]);
  if (!m) return null;
  const headers = {};
  for (const l of lines.slice(1)) { const i = l.indexOf(':'); if (i > 0) headers[l.slice(0, i).trim().toLowerCase()] = l.slice(i + 1).trim(); }
  let body = null;
  const raw = buf.subarray(end + 2);
  const type = headers['content-type'] || '';
  if (raw.length && /json/.test(type)) { try { body = JSON.parse(raw.toString()); } catch { body = null; } }
  else if (raw.length && type) body = { contentType: type, data: Buffer.from(raw) };
  return { verb: m[1], name: m[2], id: headers['request-id'], body };
}

// Loose comparison for matching Roon's names to ours: case, Latin accents and punctuation are
// ignored, but every other script's letters and marks are kept (dakuten: が is not か; Cyrillic
// й is not и), so accents are dropped only where they sit on a Latin letter
const norm = (s) => String(s || '').normalize('NFKD').replace(/(\p{Script=Latin})[\u0300-\u036f]+/gu, '$1').toLowerCase()
  .replace(/[^\p{L}\p{N}\p{M}]+/gu, ' ').trim();

// The album to play from Roon's list: the exact names first, else a loose match. A name that
// loosens to nothing (all punctuation) is never matched loosely, so it can't pick an unrelated album
function findAlbum(items, { title, artist }) {
  const lists = items.filter((i) => i.hint === 'list');
  const exact = lists.find((i) => i.title === title && (i.subtitle || '') === artist);
  if (exact) return exact;
  const t = norm(title), a = norm(artist);
  if (!t || !a) return null;
  return lists.find((i) => norm(i.title) === t && norm(i.subtitle) === a) || null;
}

class Roon {
  constructor({ state, host = '127.0.0.1', port = 9330, log = () => {} }) {
    this.file = path.join(state, 'roon.json');
    this.url = `ws://${host}:${port}/api`;
    this.log = log;
    this.ws = null;
    this.nextId = 0;
    this.pending = new Map();
    this.status = 'off';          // 'off', 'waiting' (to be enabled in Roon), 'ready'
    this.core = null;
    this.error = null;
    this.queue = Promise.resolve();
    this.stopped = false;
    this.retry = null;
    this.onReady = [];
  }

  start() { this.stopped = false; this.connect(); }
  stop() { this.stopped = true; clearTimeout(this.retry); if (this.ws) this.ws.close(); }

  async connect() {
    if (this.stopped) return;
    let saved = {};
    try { saved = JSON.parse(await fsp.readFile(this.file, 'utf8')); } catch {}
    let ws;
    try { ws = new WebSocket(this.url); } catch (e) { return this.lost(e); }
    ws.binaryType = 'arraybuffer';
    this.ws = ws;
    ws.addEventListener('open', async () => {
      try {
        const info = await this.request(`${REGISTRY}/info`);
        this.core = { id: info.core_id, name: info.display_name, version: info.display_version };
        const tokens = saved.tokens || {};
        this.status = 'waiting';
        this.error = null;
        this.request(`${REGISTRY}/register`, { ...EXTENSION, token: tokens[info.core_id] }, async (verb, name, body) => {
          if (name !== 'Registered') return;
          tokens[body.core_id] = body.token;
          await this.save({ tokens });
          this.status = 'ready';
          this.log({ event: 'roon-ready', core: this.core.name });
          for (const f of this.onReady.splice(0)) f();
        }).catch(() => {});
      } catch (e) { this.error = e.message; ws.close(); }
    });
    ws.addEventListener('message', (ev) => this.receive(ev.data));
    // A failed handshake (Roon down or restarting) fires 'error' and never 'close', so both
    // count; whichever comes first reconnects, and anything from a replaced socket is ignored
    const gone = () => { if (this.ws === ws) this.lost(); };
    ws.addEventListener('error', gone);
    ws.addEventListener('close', gone);
  }

  lost(e) {
    if (e) this.error = e.message;
    this.ws = null;
    this.status = 'off';
    for (const p of this.pending.values()) p.reject(new Error('Roon connection closed'));
    this.pending.clear();
    if (!this.stopped) { clearTimeout(this.retry); this.retry = setTimeout(() => this.connect(), 15000); }
  }

  async save(data) {
    const tmp = this.file + '.tmp';
    await fsp.writeFile(tmp, JSON.stringify(data, null, 1), { mode: 0o600 });
    await fsp.rename(tmp, this.file);
  }

  receive(data) {
    const msg = decode(data);
    if (!msg) return;
    if (msg.verb === 'REQUEST') {
      const ok = msg.name === 'com.roonlabs.ping:1/ping';
      this.ws.send(encode(ok ? 'COMPLETE Success' : 'COMPLETE InvalidRequest', msg.id, ok ? undefined : { error: 'not provided' }));
      return;
    }
    const p = this.pending.get(msg.id);
    if (!p) return;
    if (msg.verb === 'CONTINUE' && p.onContinue) { p.onContinue(msg.verb, msg.name, msg.body); return; }
    this.pending.delete(msg.id);
    if (msg.verb === 'COMPLETE' && msg.name === 'Success') p.resolve(msg.body || {});
    else p.reject(new Error(`Roon: ${msg.name}${msg.body && msg.body.message ? ' — ' + msg.body.message : ''}`));
  }

  request(name, body, onContinue) {
    return new Promise((resolve, reject) => {
      if (!ALLOWED.has(name)) return reject(new Error(`Sift doesn't ask Roon for ${name}`));
      if (!this.ws || this.ws.readyState !== 1) return reject(new Error('not connected to Roon'));
      const id = String(this.nextId++);
      const timer = name !== `${REGISTRY}/register` && setTimeout(() => {
        if (this.pending.delete(id)) reject(new Error('Roon didn\'t answer'));
      }, TIMEOUT);
      const done = (f) => (v) => { clearTimeout(timer); f(v); };
      this.pending.set(id, { resolve: done(resolve), reject: done(reject), onContinue });
      this.ws.send(encode(`REQUEST ${name}`, id, body));
    });
  }

  ready(ms = 10000) {
    if (this.status === 'ready') return Promise.resolve();
    return new Promise((resolve, reject) => {
      const f = () => { clearTimeout(t); resolve(); };
      const t = setTimeout(() => {
        this.onReady = this.onReady.filter((x) => x !== f);
        reject(new Error(this.status === 'waiting' ? 'Sift is waiting to be enabled in Roon (Settings → Extensions)' : 'not connected to Roon'));
      }, ms);
      this.onReady.push(f);
    });
  }

  // Browsing is one position per hierarchy, so one job at a time
  serial(fn) {
    const run = this.queue.then(fn);
    this.queue = run.catch(() => {});
    return run;
  }

  async loadAll(hierarchy, level) {
    const items = [];
    for (let offset = 0; offset < MAX_ITEMS; offset += PAGE) {
      const r = await this.request(`${BROWSE}/load`, { hierarchy, offset, count: PAGE, level });
      items.push(...(r.items || []));
      if (!r.list || items.length >= r.list.count || !(r.items || []).length) break;
    }
    return items;
  }

  async zones() {
    await this.ready(3000);
    const r = await this.request(`${TRANSPORT}/get_zones`);
    // what the zone picker needs, nothing else of Roon's (no now playing, no outputs)
    return (r.zones || []).map((z) => ({ id: z.zone_id, name: z.display_name, state: z.state }));
  }

  // Start one album playing in a zone, via the album's own "Play Album" → "Play Now" action
  play({ title, artist }, zone) {
    if (!zone) return Promise.reject(new Error('no zone chosen'));
    return this.serial(async () => {
      await this.ready(3000);
      const h = 'albums';
      const z = { zone_or_output_id: zone };
      await this.request(`${BROWSE}/browse`, { hierarchy: h, pop_all: true, ...z });
      const found = findAlbum(await this.loadAll(h, 0), { title, artist });
      if (!found) throw Object.assign(new Error('Not found in Roon'), { code: 'not_found' });
      const album = await this.request(`${BROWSE}/browse`, { hierarchy: h, item_key: found.item_key, ...z });
      const items = await this.loadAll(h, album.list && album.list.level);
      const actionLists = items.filter((i) => i.hint === 'action_list');
      // the first is "Play Album"; the tracks follow
      const target = actionLists[0];
      if (!target) throw new Error('Roon offered no way to play that album');
      const menu = await this.request(`${BROWSE}/browse`, { hierarchy: h, item_key: target.item_key, ...z });
      const actions = await this.loadAll(h, menu.list && menu.list.level);
      // Play Now and nothing else: never a stand-in like Add Next, Queue or Start Radio
      const now = actions.find((i) => i.hint === 'action' && /^play now$/i.test(i.title));
      if (!now) throw new Error('Roon offered no Play Now');
      const r = await this.request(`${BROWSE}/browse`, { hierarchy: h, item_key: now.item_key, ...z });
      if (r.action === 'message' && r.is_error) throw new Error(r.message || 'Roon refused');
      return { ok: true };
    });
  }
}

// What the browser may see of an error: Sift's own fixed messages in phone words (audit.log
// keeps the originals); anything else (Roon's own text, a Node error) can quote a file path, so
// it becomes one plain line instead
const AGAIN = 'Sift can\'t reach Roon just now. Tap Play again in a minute.';
const PLAIN = new Map([['not connected to Roon', AGAIN], ['Roon connection closed', AGAIN],
  ['Roon didn\'t answer', 'Roon didn\'t answer. Tap Play again.'],
  ['Sift is waiting to be enabled in Roon (Settings → Extensions)', 'Turn Sift on in Roon first: Settings, then Extensions.'],
  ['no zone chosen', 'Pick a zone to play in.'], ['Not found in Roon', 'Roon doesn\'t have this album.'],
  ['Roon offered no way to play that album', 'Roon can\'t play this album.'], ['Roon offered no Play Now', 'Roon can\'t play this album.']]);
const plain = (e) => (e && PLAIN.get(e.message)) || 'Roon couldn\'t play that. Tap Play again.';

// Play one Recently added album, for POST /api/added/play/ID. The zone must be one Roon lists
// now, so the browser can only pick among Roon's own ids. Gives { result: 'found' } (playing),
// 'not_found' (no such album in Roon) or 'no_zone' (no zone awake, or that one went to sleep);
// any other failure is thrown. A failed zone lookup also gives _err, Roon's own text for
// audit.log only: the caller must take it off before answering the browser.
async function playAdded(roon, { artist, title }, zone) {
  let zones;
  try { zones = await roon.zones(); } catch (e) { return { result: 'no_zone', error: plain(e), _err: e.message }; }
  if (!zones.length) return { result: 'no_zone', error: 'No Roon zone is awake' };
  if (!zones.some((z) => z.id === zone)) return { result: 'no_zone', error: 'That zone has gone to sleep. Pick another.' };
  try { await roon.play({ artist, title }, zone); } catch (e) {
    if (e.code === 'not_found') return { result: 'not_found' };
    throw e;
  }
  return { result: 'found' };
}

module.exports = { Roon, encode, decode, norm, findAlbum, playAdded, plain };
