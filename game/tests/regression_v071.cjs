'use strict';
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const root = path.resolve(process.argv[2] || path.join(__dirname, '..'));
const app = fs.readFileSync(path.join(root, 'web/app.js'), 'utf8');
const sceneSource = fs.readFileSync(path.join(root, 'web/scene.js'), 'utf8');
const matcher = app.match(/const compatibleServerVersion = version => [^\n]+?; /);
assert.ok(matcher, 'Version guard must be present');
const compatible = vm.runInNewContext(matcher[0] + ' compatibleServerVersion;', {});
for (const version of ['0.7.0', '0.7.1', '0.7.2']) assert.equal(compatible(version), true, `${version} is compatible`);
for (const version of ['0.6.3', '0.8.0', 'garbage', '', null]) assert.equal(compatible(version), false, `${version} not supported`);
for (const id of ['menu-profile','menu-rating','menu-guide','menu-settings']) {
  assert.ok(app.includes(`$('#${id}')?.addEventListener('click'`), `${id} must be bound optionally`);
}
assert.ok(app.includes("id: 'menu-flagship'") && app.includes("id: 'menu-scout'"), 'Separate menu hull IDs');
assert.ok(app.includes('renderer.drawShip(ctx, { id:'), 'Menu must use animated per-hull renderer');
assert.equal(app.includes('h * .57 + Math.sin(now'), false, 'No shared menu heave');
const context = {window: {}, document: {}, console};
vm.createContext(context);
vm.runInContext(sceneSource, context, {filename: 'web/scene.js'});
const scene = Object.create(context.window.BattleScene.prototype);
scene.reduced = false;
const ships = [
  [{id: 'menu-flagship'}, {cells: [0,1,2,3]}],
  [{id: 'menu-escort'}, {cells: [0,1,2]}],
  [{id: 'menu-scout'}, {cells: [0,1]}]
];
const history=[];
for(let i=0;i<80;i++) {
  const t = i*.08;
  history.push(ships.map(([b,s])=>{
    const p = scene.shipWavePose(b,s,t,false);
    return [p.heave,p.sway,p.roll];
  }));
}
for(let i=0;i<3;i++) {
  assert.ok(Math.max(...history.map(h=>h[i][0])) - Math.min(...history.map(h=>h[i][0]))>.05, `Hull ${i} heaves`);
}
for(const pair of [[0,1],[1,2],[0,2]]) {
  const gap = Math.max(...history.map(h=>Math.abs(h[pair[0]][0] - h[pair[1]][0])));
  assert.ok(gap>.15, `Ships ${pair} cannot have synchronized heave`);
}
const reduced = Object.create(context.window.BattleScene.prototype); reduced.reduced=true;
const p = reduced.shipWavePose(ships[0][0],ships[0][1],5,false);
assert.equal(p.heave,0); assert.equal(p.roll,0); assert.equal(p.sway,0);
assert.ok(scene.shipWavePose(ships[0][0],ships[0][1],5,true).heave===0, 'Sunk hull has no bobbing');
console.log('PASS v0.7.1: version guard, menu handlers, 3 independent buoyancy springs, reduced motion');
