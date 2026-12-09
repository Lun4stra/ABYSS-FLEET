const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const checks=[];
require('../web/profile.js');
class Storage{constructor(){this.map=new Map();}getItem(k){return this.map.get(k)||null;}setItem(k,v){this.map.set(k,v);}}
let count=0;function check(name,run){run();count++;checks.push({name,ok:true});console.log('PASS',name);}
const store=new Storage(),p=new AbyssProfile(store);
check('New profiles keep the local cursor standard while storing an allied color',()=>{assert.equal(p.useCursorColor,false);p.setAppearance({cursor_color:'#61E5C4',use_cursor_color:false});assert.equal(p.cursorColor,'#61e5c4');assert.equal(p.ownCursorColor,'#d5bd80');});
check('Cursor opt-in persists separately from the shared color',()=>{p.setAppearance({cursor_color:'#61e5c4',use_cursor_color:true});const restored=new AbyssProfile(store);assert.equal(restored.useCursorColor,true);assert.equal(restored.ownCursorColor,'#61e5c4');});
check('Import returns appearance as a draft without silently applying it',()=>{const other=new AbyssProfile(new Storage());other.setAppearance({cursor_color:'#bc93d2',use_cursor_color:false});const draft=p.import(other.export());assert.equal(draft.cursor_color,'#bc93d2');assert.equal(draft.use_cursor_color,false);assert.equal(p.cursorColor,'#61e5c4');assert.equal(p.useCursorColor,true);});
check('Old version-one backups safely default the new appearance option',()=>{const data=JSON.parse(p.export());delete data.appearance;const other=new AbyssProfile(new Storage());const draft=other.import(JSON.stringify(data));assert.equal(draft.cursor_color,'#d5bd80');assert.equal(draft.use_cursor_color,false);});
const view={id:'team_match',you:'captain',name:'Командный бой',mode:'advanced',format:'teams',phase:'battle',revision:1,round:2,winner_id:null,winner_team_id:null,role:'spectator',players:[{id:'captain',name:'СЕВЕР',team_id:1,alive:false,bot:false,stats:{shots:3,hits:2,damage:2}},{id:'ally',name:'ГОРИЗОНТ',team_id:1,alive:true,bot:false,stats:{}},{id:'enemy',name:'ЮГ',team_id:2,alive:true,bot:false,stats:{}}]};
check('Eliminated team members retain an active result until their team outcome',()=>{p.record(view,'http://127.0.0.1:8787','local');assert.equal(p.summary().in_progress,1);assert.equal(p.summary().losses,0);});
check('An eliminated teammate receives the actual team victory exactly once',()=>{view.phase='finished';view.winner_team_id=1;view.winner_id='ally';view.revision++;p.record(view,'http://127.0.0.1:8787','local');p.record(view,'http://127.0.0.1:8787','local');assert.equal(p.summary().wins,1);assert.equal(p.summary().matches,1);assert.equal(p.summary().history[0].format,'teams');});
console.log(`ALL ${count} V0.6 PROFILE CHECKS PASSED`);

const root=path.resolve(__dirname,'..'),out=path.join(root,'artifacts','profile-v060');fs.mkdirSync(out,{recursive:true});fs.writeFileSync(path.join(out,'report.json'),JSON.stringify({version:'0.6.0',checks,source_sha256:Object.fromEntries(['app.js','profile.js','v05.css'].map(name=>[name,crypto.createHash('sha256').update(fs.readFileSync(path.join(root,'web',name))).digest('hex')]))},null,2));
