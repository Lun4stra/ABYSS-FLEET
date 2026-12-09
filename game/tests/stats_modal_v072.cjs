'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '..');
const app = fs.readFileSync(path.join(root, 'web/app.js'), 'utf8');
const css = fs.readFileSync(path.join(root, 'web/hotfix.css'), 'utf8');
const begin = app.indexOf('    const BATTLE_STAT_COLUMNS = ');
const end = app.indexOf('    function exportResults() {', begin);
assert.ok(begin > 0 && end > begin, 'Stats functions are present');
const extracted = app.slice(begin, end);
const defaultStats = {damage:6,sunk:2,kills:0,accuracy:75,hits:7,points_earned:11,points_spent:9,radars:1,mines_triggered:0,interceptions:1};
let state = {id:'demo', phase:'battle', name:'Архипелаг',round:7,you:'p1',format:'free_for_all',rating:{status:'pending'},players:[{id:'p1',name:'Луна',alive:true,place:1,stats:defaultStats,rating:null},{id:'p2',name:'Игрок 2',alive:true,place:2,stats:{...defaultStats,damage:2},rating:null}]};
let modalCalls = 0, destroyedScene = 0;
const panel={dataset:{},classList:{add(){}}};
const fakeElement={focus(){},scrollTop:0,innerHTML:'',addEventListener(){}};
const env={state, finalReview:{blocking:false}, toast(){},
    playerById(id){return state.players.find(p=>p.id===id);},
    teamGame(){return state.format==='teams';},teamName(){return 'Синий флот';},
    skillLevelBadge(){return ''},esc(v){return String(v).replaceAll('<','&lt;')},
    button(label,id){return `<button id="${id}">${label}</button>`},
    guardProfileNavigation(){return false},
    modal(title,body,wide,kind){assert.ok(wide);assert.equal(kind,'battle-stats');modalCalls++;return panel;},
    $(){return fakeElement;}, exportResults(){}, closeModal(){},showDirectory(){},
    stopScene(){destroyedScene++;}
};
const api=vm.runInNewContext(extracted+'; ({battleStatsHTML, battleStatsKey, showBattleStats})',env);
const html=api.battleStatsHTML();
assert.ok(html.includes('СТАТИСТИКА')===false);
assert.ok(html.includes('Луна') && html.includes('Игрок 2'));
for(const key of ['УРОН','КОРАБЛИ','ФЛОТЫ','ТОЧНОСТЬ','ПОПАДАНИЯ','НАБРАНО ОЧКОВ','ПОТРАЧЕНО','РАДАРЫ','МИНЫ','ПЕРЕХВАТЫ'])
    assert.ok(html.includes(key),`Metric ${key} is present`);
api.showBattleStats();
assert.equal(modalCalls,1);
assert.equal(destroyedScene,0,'Opening the stats does not tear down the battlefield');
assert.ok(panel.dataset.statsKey);
assert.match(app,/e\.key === 'Tab'[\s\S]{0,800}showBattleStats\(\);/);
assert.match(app,/result\.completed\)[\s\S]{0,200}showBattleStats\(true\);/);
assert.ok(css.includes('.modal.match-stats-dialog'));
assert.ok(css.includes('overflow-y:auto'));
console.log('PASS v0.7.2 stats overlay: direct button/Tab/automatic finish, all metrics, no scene teardown');
