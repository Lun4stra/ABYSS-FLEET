/* Focused client checks for the mandatory review clock and durable rating ID. */
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
const root=path.resolve(__dirname,'..');let checks=0;
function ok(condition,message){assert.ok(condition,message);checks++;}
vm.runInThisContext(fs.readFileSync(path.join(root,'web/matchflow.js'),'utf8'));
vm.runInThisContext(fs.readFileSync(path.join(root,'web/rating.js'),'utf8'));
const review=new FleetFinalReview();review.prepare('one');
review.update({now:0,visible:true,effectsPending:true});
ok(review.snapshot.stage==='waiting','Final attack must finish before disclosure');
review.update({now:100,visible:false,effectsPending:false});
ok(review.snapshot.stage==='waiting','A hidden view does not begin review');
ok(review.update({now:200,visible:true,effectsPending:false}).started,'Visible finished scene begins review');
let now=200;for(let i=0;i<50;i++)review.update({now:now+=100,visible:true,effectsPending:false});
ok(review.snapshot.elapsedMs===5000&&review.blocking,'Results remain blocked at five seconds');
review.prepare('one');ok(review.snapshot.elapsedMs===5000,'Repeated state cannot reset the countdown');
review.update({now:now+=100,visible:false,effectsPending:false});
review.update({now:now+=60000,visible:false,effectsPending:false});
ok(review.snapshot.elapsedMs===5000,'Background minute never consumes review time');
review.update({now:now+=100,visible:true,effectsPending:false});
for(let i=0;i<49;i++)review.update({now:now+=100,visible:true,effectsPending:false});
ok(review.blocking&&review.snapshot.elapsedMs===9900,'9.9 visible seconds cannot open results');
ok(review.update({now:now+=100,visible:true,effectsPending:false}).completed&&!review.blocking,'Ten full visible seconds open results');
review.prepare('two');ok(review.snapshot.stage==='waiting'&&review.snapshot.elapsedMs===0,'A new match has its own review');
function storage(){const data=new Map();return {getItem:k=>data.get(k)||null,setItem:(k,v)=>data.set(k,v),data};}
async function main(){
 const memory=storage(),calls=[];let created=0;
 const request=async(route,method,body,auth,endpoint)=>{
  calls.push({route,method,body,auth,endpoint});
  if(route==='/api/profiles')return {profile_id:'player1',profile_token:'private-key',profile:{id:'player1',nickname:body.nickname,rating:1000,games:0,wins:0,rank:'МИЧМАН'}};
  if(route==='/api/profiles/me')return {profile:{id:'player1',nickname:body?.nickname||'Капитан',rating:1016,games:1,wins:1,rank:'МИЧМАН'}};
  throw Error('unexpected route');
 };
 const client=new AbyssRating(request,memory),health={server_id:'serverA',rating_available:true};
 await client.connect(health,'http://192.168.1.2:8787','Капитан');
 ok(client.payload().profile_token==='private-key','Created credential is available only for authenticated requests');
 ok(!JSON.stringify(client.snapshot()).includes('private-key'),'Public debug/profile snapshot contains no secret');
 await client.connect(health,'http://26.10.20.30:8787','Новый ник');
 ok(calls.filter(c=>c.route==='/api/profiles').length===1,'LAN and Radmin addresses reuse stable server identity');
 ok(calls.at(-1).auth==='private-key'&&client.profile.rating===1016,'Changing nickname keeps authenticated rating');
 const reload=new AbyssRating(request,memory);await reload.connect(health,'http://192.168.1.2:8787','Капитан');
 ok(calls.filter(c=>c.route==='/api/profiles').length===1,'Restart reuses persisted credential');
 client.acceptState({you:'p',rating:{server_id:'serverA'},players:[{id:'p',name:'Капитан',rating:{profile_id:'player1',value:1032,rank:'МИЧМАН',games:2,wins:2}}]});
 ok(client.profile.rating===1032,'Settled metadata updates profile without requiring match revision');
 await client.connect(health,'http://127.0.0.1:12345','Капитан',true);
 ok(Object.keys(client.payload()).length===0,'Practice never attaches rating credential');
 const broken=storage();broken.setItem('abyss_rating_credentials_v1','{broken');const bad=new AbyssRating(request,broken);
 await bad.connect(health,'http://server','Капитан');
 ok(!bad.available&&!!bad.error&&broken.getItem('abyss_rating_credentials_v1')==='{broken','Corrupt identity is not silently reset');
 const raceStore=storage();let firstResolve;
 const racingRequest=async(route,method,body)=>body.nickname==='First'?new Promise(resolve=>{firstResolve=resolve;}):{profile_id:'b',profile_token:'secret-b',profile:{id:'b',nickname:'Second',rating:1000}};
 const racing=new AbyssRating(racingRequest,raceStore);
 const first=racing.connect({server_id:'first',rating_available:true},'http://first','First');
 await racing.connect({server_id:'second',rating_available:true},'http://second','Second');
 firstResolve({profile_id:'a',profile_token:'secret-a',profile:{id:'a',nickname:'First',rating:1000}});await first;
 const identities=JSON.parse(raceStore.getItem('abyss_rating_credentials_v1'));
 ok(racing.profile.id==='b'&&identities.second.profile_id==='b'&&!identities.first,'Slow abandoned connection cannot replace new identity');
 const report={version:'0.5.0',checks,errors:[],scope:'Visible review timing and client rating identity'};
 fs.mkdirSync(path.join(root,'artifacts/client-v05'),{recursive:true});fs.writeFileSync(path.join(root,'artifacts/client-v05/report.json'),JSON.stringify(report,null,2));
 console.log(JSON.stringify(report));
}
main().catch(error=>{console.error(error);process.exit(1);});
