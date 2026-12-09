/* Persistent career regressions: deduplication, weighted totals and safe import. */
const assert = require('node:assert/strict');
require('../web/profile.js');
class Storage {
  constructor(){this.values=new Map();this.writes=0;this.fail=false;}
  getItem(key){return this.values.get(key)||null;}
  setItem(key,value){if(this.fail)throw Error('quota');this.values.set(key,value);this.writes++;}
}
let checks=0;
function check(name,run){run();checks++;console.log('PASS',name);}
const store=new Storage(),profile=new AbyssProfile(store);
function state(room,stats={},options={}){
 return {id:room,you:'captain',name:'Операция',mode:'advanced',phase:'battle',
   revision:1,round:1,winner_id:null,role:'player',
   players:[{id:'captain',name:'КАПИТАН',alive:true,bot:false,stats:{shots:10,hits:6,damage:6,sunk:2,kills:0,turns:2,points_earned:10,...stats}},
     {id:'enemy',name:'Противник',alive:true,bot:false,stats:{}}],...options};
}
const endpoint='http://127.0.0.1:8787';
check('An active match is persisted without counting a completed game',()=>{
 assert.equal(profile.record(state('room1'),endpoint,'local').saved,true);
 assert.equal(profile.summary().matches,0);assert.equal(profile.summary().in_progress,1);
});
check('A completed win uses authoritative totals',()=>{
 profile.record(state('room1',{}, {phase:'finished',winner_id:'captain',revision:2}),endpoint,'local');
 assert.equal(profile.summary().matches,1);assert.equal(profile.summary().wins,1);assert.equal(profile.summary().accuracy,60);
});
check('Repeated polls and reopening the same match never double count',()=>{
 const writes=store.writes;
 for(let i=0;i<20;i++)profile.record(state('room1',{}, {phase:'finished',winner_id:'captain',revision:2}),endpoint,'local');
 assert.equal(profile.summary().matches,1);assert.equal(store.writes,writes);
 const restored=new AbyssProfile(store);assert.equal(restored.summary().wins,1);
 restored.record(state('room1',{}, {phase:'finished',winner_id:'captain',revision:2}),'http://192.168.1.25:8787','local');
 assert.equal(restored.summary().matches,1);
});
check('Elimination counts a loss before the entire match ends',()=>{
 const v=state('room2',{shots:2,hits:2,damage:2,sunk:1,points_earned:4});v.players[0].alive=false;v.role='spectator';
 profile.record(v,endpoint,'practice');assert.equal(profile.summary().losses,1);assert.equal(profile.summary().matches,2);
});
check('Accuracy is weighted by shots rather than averaging match percentages',()=>{
 assert.equal(profile.summary().accuracy,66.7);
});
check('Posthumous mine statistics update the loss without duplicating it',()=>{
 const v=state('room2',{shots:4,hits:3,damage:3,sunk:1,points_earned:5,mines_triggered:1},{revision:5});v.players[0].alive=false;v.role='spectator';
 profile.record(v,endpoint,'practice');assert.equal(profile.summary().losses,1);assert.equal(profile.summary().hits,9);assert.equal(profile.summary().mines_triggered,1);
});
check('Older or active snapshots cannot downgrade a finished record',()=>{
 const before=profile.export();profile.record(state('room1'),endpoint,'local');assert.equal(profile.export().replace(/"exported_at": "[^"]+"/,''),before.replace(/"exported_at": "[^"]+"/,''));
});
check('Late spectators do not inherit another captain career',()=>{
 const v=state('room3');v.you='watcher';v.role='spectator';profile.record(v,endpoint,'server');assert.equal(profile.summary().matches,2);assert.equal(profile.summary().history.length,2);
});
check('Training and network totals can be viewed separately',()=>{
 assert.equal(profile.summary('practice').matches,1);assert.equal(profile.summary('network').wins,1);assert.equal(profile.summary('network').losses,0);
});
check('Backup import merges and is idempotent',()=>{
 const other=new AbyssProfile(new Storage()),raw=profile.export();
 assert.equal(other.import(raw).added,2);assert.equal(other.import(raw).added,0);assert.deepEqual(other.summary(),profile.summary());
});
check('Invalid backups cannot replace the existing history',()=>{
 const old=profile.summary();
 for(const raw of ['not json','{}',JSON.stringify({format:'abyss-fleet-profile',version:99,matches:[]})])assert.throws(()=>profile.import(raw));
 const invalid=JSON.parse(profile.export());invalid.matches[0].stats.hits=999;assert.throws(()=>profile.import(JSON.stringify(invalid)));
 assert.deepEqual(profile.summary(),old);
});
check('Quota failures never claim that a match was saved',()=>{
 const bad=new Storage(),p=new AbyssProfile(bad);bad.fail=true;
 const result=p.record(state('room4'),endpoint,'local');assert.equal(result.saved,false);assert.ok(result.error);assert.equal(p.summary().history.length,0);
 bad.fail=false;assert.equal(p.record(state('room4'),endpoint,'local').saved,true);
});
check('Corrupt stored data remains untouched until a valid backup is imported',()=>{
 const broken=new Storage();broken.setItem('abyss_profile_v1','broken-data');const p=new AbyssProfile(broken),writes=broken.writes;
 assert.equal(p.record(state('room5'),endpoint,'local').saved,false);assert.equal(broken.writes,writes);
 p.import(profile.export());assert.equal(p.summary().matches,2);assert.equal(p.blocked,false);
});
check('No session tokens or hidden fleet layouts enter the career file',()=>{
 const raw=profile.export();assert.ok(!/token|inventory|board|ships|Authorization/.test(raw));
});
console.log(`ALL ${checks} PROFILE CHECKS PASSED`);
