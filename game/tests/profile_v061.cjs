const assert = require('node:assert/strict');
const fs = require('node:fs'), path = require('node:path'), crypto = require('node:crypto');
require('../web/profile.js');
class Storage {
  constructor() { this.map = new Map(); }
  getItem(key) { return this.map.get(key) || null; }
  setItem(key, value) { this.map.set(key, value); }
}
const checks = [];
function check(name, run) { run(); checks.push({name, ok: true}); console.log('PASS', name); }
const fresh = new AbyssProfile(new Storage());
check('New profile uses the second mint swatch for shared and standard local cursors', () => {
  assert.equal(fresh.cursorColor, '#61e5c4'); assert.equal(fresh.ownCursorColor, '#61e5c4');
  assert.equal(fresh.useCursorColor, false); assert.equal(fresh.data.appearance.cursor_color_set, false);
});
const old = {format: 'abyss-fleet-profile', version: 1, created_at: '2026-12-01T12:00:00.000Z', matches: []};
function restore(appearance) {
  const store = new Storage(); store.setItem('abyss_profile_v1', JSON.stringify({...old, ...(appearance ? {appearance} : {})}));
  return new AbyssProfile(store);
}
check('Legacy profile without appearance receives mint without losing its creation date', () => {
  const p = restore(); assert.equal(p.cursorColor, '#61e5c4'); assert.equal(p.data.created_at, old.created_at); assert.equal(p.blocked, false);
});
check('Existing valid gold is retained because legacy files cannot distinguish user choice', () => {
  const p = restore({cursor_color: '#d5bd80', use_cursor_color: false});
  assert.equal(p.cursorColor, '#d5bd80'); assert.equal(p.ownCursorColor, '#61e5c4'); assert.equal(p.data.appearance.cursor_color_set, true);
});
check('Existing explicit custom color and local opt-in are retained', () => {
  const p = restore({cursor_color: '#BC93D2', use_cursor_color: true});
  assert.equal(p.cursorColor, '#bc93d2'); assert.equal(p.ownCursorColor, '#bc93d2'); assert.equal(p.useCursorColor, true);
});
check('Invalid legacy color falls back to mint without invalidating the history', () => {
  const p = restore({cursor_color: 'not-a-color', use_cursor_color: false});
  assert.equal(p.cursorColor, '#61e5c4'); assert.equal(p.blocked, false); assert.equal(p.data.appearance.cursor_color_set, false);
});
const store = new Storage(), current = new AbyssProfile(store);
check('Apply stores an explicit shared color while standard local cursor remains mint', () => {
  current.setAppearance({cursor_color: '#e99378', use_cursor_color: false});
  const p = new AbyssProfile(store); assert.equal(p.cursorColor, '#e99378'); assert.equal(p.ownCursorColor, '#61e5c4'); assert.equal(p.data.appearance.cursor_color_set, true);
});
check('Local opt-in changes only the local rendering choice and survives reload', () => {
  current.setAppearance({cursor_color: '#e99378', use_cursor_color: true});
  const p = new AbyssProfile(store); assert.equal(p.cursorColor, '#e99378'); assert.equal(p.ownCursorColor, '#e99378'); assert.equal(p.useCursorColor, true);
});
check('Imported appearance remains a draft until Apply', () => {
  const imported = restore({cursor_color: '#7ea6e7', use_cursor_color: false});
  const draft = current.import(imported.export());
  assert.equal(draft.cursor_color, '#7ea6e7'); assert.equal(draft.use_cursor_color, false);
  assert.equal(current.cursorColor, '#e99378'); assert.equal(current.ownCursorColor, '#e99378');
});
check('New explicit-color marker round trips through export and reload', () => {
  assert.equal(JSON.parse(current.export()).appearance.cursor_color_set, true);
  const p = new AbyssProfile(store); assert.equal(p.data.appearance.cursor_color_set, true);
});
const root = path.resolve(__dirname, '..'), out = path.join(root, 'artifacts', 'profile-v061');
fs.mkdirSync(out, {recursive: true});
fs.writeFileSync(path.join(out, 'report.json'), JSON.stringify({version: '0.6.1', checks, source_sha256: {'profile.js': crypto.createHash('sha256').update(fs.readFileSync(path.join(root, 'web/profile.js'))).digest('hex')}}, null, 2));
