// node test/roon.mjs — the Roon connection keeps retrying when the handshake fails, which Node's
// WebSocket reports with 'error' and no 'close' (that once left Sleeve disconnected for eight days)
import assert from 'node:assert/strict';
import net from 'node:net';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { createRequire } from 'node:module';
const { Roon } = createRequire(import.meta.url)('../lib/roon.js');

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
