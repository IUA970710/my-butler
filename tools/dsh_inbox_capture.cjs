#!/usr/bin/env node
// 零模型 Token：只读解压 DSH 本机会话，提取 source.kind=user 的真实用户文本，增量追加到本机收件箱。
// 只写 BUTLER_COMMITMENTS_DIR（默认 hengxu-shared/commitments，本机、不进公开仓库/不上云）。
const fs = require('fs'), path = require('path'), os = require('os'), z = require('zlib');
const [inboxPath, statePath] = process.argv.slice(2);
if (!inboxPath || !statePath) { console.error('usage: dsh_inbox_capture.cjs <inbox.jsonl> <inbox_state.json>'); process.exit(2); }
const root = process.env.DSH_SESSIONS_DIR || path.join(os.homedir(), '.dsh', 'sessions');
let state = {}; try { state = JSON.parse(fs.readFileSync(statePath, 'utf8')); } catch (_) {}
let added = 0, scanned = 0, failed = 0; const sessions = [];
function walk(dir) {
  let ents = []; try { ents = fs.readdirSync(dir, { withFileTypes: true }); } catch (_) { return; }
  for (const ent of ents) {
    const p = path.join(dir, ent.name);
    if (ent.isDirectory()) walk(p);
    else if (ent.isFile() && ent.name === 'session.v4.jsonl.zstd') scan(p);
  }
}
function scan(file) {
  const sid = path.basename(path.dirname(file)); scanned++;
  let raw; try { raw = z.zstdDecompressSync(fs.readFileSync(file)).toString('utf8'); } catch (e) { failed++; return; }
  const lines = raw.split('\n').filter(Boolean); let last = Number(state[sid] || 0), workspace = '', n = 0;
  const rows = [];
  for (let i = 0; i < lines.length; i++) {
    let o; try { o = JSON.parse(lines[i]); } catch (_) { continue; }
    if (i === 0 && o.type === 'session') workspace = o.cwd || '';
    if (o.type !== 'user/message' || !o.data || !o.data.source || o.data.source.kind !== 'user') continue;
    if (typeof o.seq !== 'number' || o.seq <= last) continue;
    const content = Array.isArray(o.data.content) ? o.data.content : [];
    const text = content.filter(c => c && c.type === 'text' && typeof c.text === 'string').map(c => c.text).join('\n').trim();
    if (!text) continue;
    rows.push({ session: sid, seq: o.seq, time: o.time || null, workspace, text }); n++;
  }
  if (rows.length) {
    fs.mkdirSync(path.dirname(inboxPath), { recursive: true });
    fs.appendFileSync(inboxPath, rows.map(r => JSON.stringify(r)).join('\n') + '\n', { encoding: 'utf8' });
    last = Math.max(...rows.map(r => r.seq)); state[sid] = last; added += rows.length;
  }
  sessions.push({ id: sid, new: n });
}
if (fs.existsSync(root)) walk(root);
fs.mkdirSync(path.dirname(statePath), { recursive: true });
const tmp = statePath + '.tmp'; fs.writeFileSync(tmp, JSON.stringify(state, null, 2)); fs.renameSync(tmp, statePath);
console.log(JSON.stringify({ ok: true, new: added, scanned, failed, sessions }));