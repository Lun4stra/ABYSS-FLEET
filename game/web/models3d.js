'use strict';
/* Original procedural naval meshes. The same geometry is shaded through WebGL,
   or a deterministic triangle renderer when a device has no WebGL context.
   High resolution cached views keep the tactical canvas and cell geometry stable. */
(() => {
const TAU=Math.PI*2;
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
const add=(a,b)=>a.map((v,i)=>v+b[i]);
const sub=(a,b)=>a.map((v,i)=>v-b[i]);
const mul=(a,s)=>a.map(v=>v*s);
const dot=(a,b)=>a.reduce((n,v,i)=>n+v*b[i],0);
const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
const unit=a=>mul(a,1/Math.max(1e-8,Math.hypot(...a)));
const rgb=c=>Array.isArray(c)?c:[1,3,5].map(i=>parseInt(c.slice(i,i+2),16)/255);
const shade=(c,k)=>rgb(c).map(v=>clamp(v*k,0,1));

function triangulate(points){
 let p=points.map(v=>[...v]);
 const area=p.reduce((a,v,i)=>{const n=p[(i+1)%p.length];return a+v[0]*n[1]-n[0]*v[1];},0);
 if(area<0)p.reverse();
 const idx=p.map((_,i)=>i),out=[],turn=(a,b,c)=>(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
 let guard=0;
 while(idx.length>3&&guard++<p.length*p.length){
  let cut=false;
  for(let n=0;n<idx.length;n++){
   const ai=idx[(n+idx.length-1)%idx.length],bi=idx[n],ci=idx[(n+1)%idx.length],a=p[ai],b=p[bi],c=p[ci];
   if(turn(a,b,c)<1e-7)continue;
   if(idx.some(i=>i!==ai&&i!==bi&&i!==ci&&turn(a,b,p[i])>=-1e-7&&turn(b,c,p[i])>=-1e-7&&turn(c,a,p[i])>=-1e-7))continue;
   out.push([a,b,c]);idx.splice(n,1);cut=true;break;
  }
  if(!cut)break;
 }
 if(idx.length===3)out.push(idx.map(i=>p[i]));
 return {points:p,faces:out};
}

class Builder {
 constructor(){this.data=[];}
 triangle(a,b,c,color,normals=null){
  const normal=unit(cross(sub(b,a),sub(c,a))),tone=rgb(color);
  if(Math.hypot(...cross(sub(b,a),sub(c,a)))<1e-8)return this;
  [a,b,c].forEach((p,i)=>this.data.push(...p,...(normals?normals[i]:normal),...tone));return this;
 }
 quad(a,b,c,d,color,normals=null){this.triangle(a,b,c,color,normals?normals.slice(0,3):null);this.triangle(a,c,d,color,normals?[normals[0],normals[2],normals[3]]:null);return this;}
 prism(poly,z0,z1,color,bevel=0){
  const {points:p}=triangulate(poly);if(p.length<3)return this;
  const cx=p.reduce((s,v)=>s+v[0],0)/p.length,cy=p.reduce((s,v)=>s+v[1],0)/p.length;
  const spanX=Math.max(...p.map(v=>v[0]))-Math.min(...p.map(v=>v[0])),spanY=Math.max(...p.map(v=>v[1]))-Math.min(...p.map(v=>v[1]));
  const bevelZ=Math.min(Math.max(0,bevel),(z1-z0)*.35),inset=Math.min(.18,bevelZ/Math.max(.5,Math.min(spanX,spanY)));
  const rings=bevelZ>0?[[z0,.96],[z0+bevelZ,1],[z1-bevelZ,1],[z1,1-inset*2]]:[[z0,1],[z1,1]];
  const ring=([z,s])=>p.map(([x,y])=>[cx+(x-cx)*s,cy+(y-cy)*s,z]);
  for(let j=0;j<rings.length-1;j++){
   const a=ring(rings[j]),b=ring(rings[j+1]);
   for(let i=0;i<p.length;i++){const n=(i+1)%p.length;this.quad(a[i],a[n],b[n],b[i],color);}
  }
  const top=ring(rings[rings.length-1]),bottom=ring(rings[0]);
  for(const f of triangulate(top.map(v=>v.slice(0,2))).faces)this.triangle(...f.map(v=>[...v,z1]),color);
  for(const f of triangulate(bottom.map(v=>v.slice(0,2))).faces)this.triangle(...[f[2],f[1],f[0]].map(v=>[...v,z0]),shade(color,.7));
  return this;
 }
 box(x,y,z,w,l,h,color,bevel=0){return this.prism([[x,y],[x+w,y],[x+w,y+l],[x,y+l]],z,z+h,color,bevel);}
 cone(a,b,r0,r1,color,sides=16){
  const axis=unit(sub(b,a)),u=unit(cross(axis,Math.abs(axis[2])<.9?[0,0,1]:[0,1,0])),v=cross(axis,u),length=Math.hypot(...sub(b,a));
  const pt=(o,r,t)=>add(o,add(mul(u,Math.cos(t)*r),mul(v,Math.sin(t)*r)));
  const normal=t=>unit(add(add(mul(u,Math.cos(t)),mul(v,Math.sin(t))),mul(axis,(r0-r1)/Math.max(.01,length))));
  for(let i=0;i<sides;i++){
   const t=i/sides*TAU,q=(i+1)/sides*TAU,pa=pt(a,r0,t),pb=pt(a,r0,q),pc=pt(b,r1,q),pd=pt(b,r1,t);
   this.quad(pa,pb,pc,pd,color,[normal(t),normal(q),normal(q),normal(t)]);
   if(r0)this.triangle(a,pb,pa,shade(color,.8));if(r1)this.triangle(b,pd,pc,color);
  }
  return this;
 }
 tube(a,b,r,color,sides=16){return this.cone(a,b,r,r,color,sides);}
 ellipsoid(cx,cy,cz,rx,ry,rz,color,rings=12,sides=20){
  const point=(p,t)=>[cx+rx*Math.sin(p)*Math.cos(t),cy+ry*Math.sin(p)*Math.sin(t),cz+rz*Math.cos(p)];
  const normal=p=>unit([(p[0]-cx)/(rx*rx),(p[1]-cy)/(ry*ry),(p[2]-cz)/(rz*rz)]);
  for(let j=0;j<rings;j++)for(let i=0;i<sides;i++){
   const p=j/rings*Math.PI,q=(j+1)/rings*Math.PI,t=i/sides*TAU,u=(i+1)/sides*TAU;
   const a=point(p,t),b=point(q,t),c=point(q,u),d=point(p,u);
   this.quad(a,b,c,d,color,[normal(a),normal(b),normal(c),normal(d)]);
  }
  return this;
 }
 finish(){return {vertices:new Float32Array(this.data),triangleCount:this.data.length/27};}
}
window.NavalMesh3D={Builder};

function hullOutline(len){
 const L=32*len-8,B=len===4?24:len===3?19.5:len===2?14.5:13.8;
 if(len===4){
  const bow=[];for(let i=0;i<=10;i++){const t=i/10,u=1-t;bow.push([3*u*u*t*3.8+3*u*t*t*8+t*t*t*10.8,3*u*u*t*5+3*u*t*t*11+t*t*t*20]);}
  return {L,B,points:[...bow,[B/2,32],[B/2,L-22],[10,L-7],[7.5,L],[-7.5,L],[-10,L-7],[-B/2,L-22],[-B/2,32],...bow.slice(1).reverse().map(([x,y])=>[-x,y])]};
 }
 const right=len===3?[[4,8],[8,19],[B/2,29],[B/2,L-18],[7.4,L-5],[5.5,L]]:len===2?[[2.6,6],[5.5,15],[B/2,25],[B/2,L-11],[5.3,L]]:[[5.7,7.5],[B/2,15],[5.1,L]];
 return {L,B,points:[[0,0],...right,...right.slice().reverse().map(([x,y])=>[-x,y])]};
}

function buildShip(len,sunk,damage){
 const b=new Builder(),{L,B,points}=hullOutline(len),pal=sunk?{hull:'#7f3b2e',side:'#4d2a27',deck:'#6b3b2d',steel:'#ac6a43',bright:'#d38c57',dark:'#251f20',glass:'#26383a'}:{hull:'#72918f',side:'#3c5965',deck:len===4?'#8f9988':'#7f9a91',steel:'#aebfb2',bright:'#d7d9bb',dark:'#294652',glass:'#2d6076'};
 const deckZ=len===4?4.3:len===3?3.7:len===2?3:2.5;
 // The outline and component coordinates follow the original four hull designs.
 b.prism(points,0,deckZ,pal.side,.7);
 const deck=points.map(([x,y])=>[x*.89,y*.965+L*.022]);
 b.prism(deck,deckZ-.4,deckZ+.4,pal.deck,.25);
 const rail=(x1,y1,x2,y2,z=deckZ+.8,r=.22)=>b.tube([x1,y1,z],[x2,y2,z],r,pal.bright,8);
 const railPoints=points.map(([x,y])=>[x*.94,y*.975+L*.012]);
 for(let i=0;i<railPoints.length;i++){
  const a=railPoints[i],n=railPoints[(i+1)%railPoints.length];
  rail(a[0],a[1],n[0],n[1]);
  if(i%2===0)b.tube([a[0],a[1],deckZ],[a[0],a[1],deckZ+1.15],.16,pal.steel,6);
 }
 if(len>=2)for(let y=9;y<L-4;y+=4.5)b.box(-B*.29,y,deckZ+.42,B*.58,.11,.08,shade(pal.deck,.7));
 const panel=(x,y,w,h,tone=pal.steel,z=deckZ+.45,height=1)=>b.box(x,y,z,w,h,height,tone,.25);
 const turret=(x,y,r,barrels,angle=0)=>{
  const z=deckZ+.6,rot=p=>[x+p[0]*Math.cos(angle)-p[1]*Math.sin(angle),y+p[0]*Math.sin(angle)+p[1]*Math.cos(angle)];
  b.tube([x,y,z],[x,y,z+1.2],r+1.05,pal.dark,24);
  const cap=[[-r,-r*.25],[-r*.67,-r*.85],[r*.67,-r*.85],[r,-r*.25],[r*.8,r*.8],[-r*.8,r*.8]].map(rot);
  b.prism(cap,z+.8,z+3.1,pal.steel,.65);
  for(let n=0;n<barrels;n++){
   const xx=(n-(barrels-1)/2)*(barrels===3?2.45:2.7),a=rot([xx,-r*.45]),end=rot([xx,-r-7.5]);
   b.cone([...a,z+2],[...end,z+2.35],.74,.5,pal.bright,12);
   b.tube([...end,z+2.35],[...rot([xx,-r-7.7]),z+2.35],.36,pal.dark,12);
  }
  const hatch=rot([0,r*.3]);b.tube([...hatch,z+3.15],[...hatch,z+3.42],r*.28,pal.hull,16);
 };
 const bridge=(y,w,h)=>{
  panel(-w/2,y,w,h,pal.hull,deckZ+.45,2.4);
  panel(-w*.37,y+.8,w*.74,h*.45,pal.steel,deckZ+2.4,2.7);
  b.box(-w*.32,y+.75,deckZ+3.4,w*.64,.22,1.3,pal.glass,.05);
  for(let i=0;i<4;i++)b.box(-w*.32+i*w*.21,y+.58,deckZ+3.4,.22,.35,1.4,pal.bright);
  panel(-w*.27,y+h*.45,w*.54,h*.43,pal.steel,deckZ+2.4,1.4);
  for(const x of [-w*.42,w*.42])b.tube([x,y+h*.6,deckZ+2.9],[x,y+h*.6,deckZ+4.4],.24,pal.bright,8);
 };
 const funnel=(y,w,h)=>{
  panel(-w/2,y,w,h,pal.hull,deckZ+.45,3.8);
  b.ellipsoid(0,y+h*.45,deckZ+4.3,w*.39,h*.33,.3,pal.dark,4,20);
  b.box(-w*.39,y+h*.47,deckZ+4.4,w*.78,.35,.15,pal.steel);
  for(let i=0;i<3;i++)b.box(-w*.4,y+h-1-i*.9,deckZ+3.3,w*.8,.2,.3,pal.dark);
 };
 const mast=(y,span)=>{
  const z=deckZ+2;b.cone([0,y,z],[0,y,z+9],.52,.23,pal.steel,12);
  b.tube([-span,y,z+6],[span,y,z+6],.25,pal.bright,8);
  b.tube([-span*.7,y,z+3.2],[span*.7,y,z+3.2],.18,pal.steel,8);
  b.ellipsoid(0,y,z+9,.7,.7,.55,pal.bright,6,12);
  b.tube([-span*.75,y,deckZ+1],[0,y,z+6],.13,pal.steel,6);
  b.tube([span*.75,y,deckZ+1],[0,y,z+6],.13,pal.steel,6);
 };
 if(len===4){
  turret(0,25,5.1,3);turret(0,41,5,3);bridge(54,13.2,15);mast(71,7.8);funnel(75,7.5,9);turret(0,94,5,3,Math.PI);turret(0,108,4.6,3,Math.PI);
  for(const y of [52,79])for(const x of [-8.7,8.7]){b.tube([x,y,deckZ+.5],[x,y,deckZ+1.7],1.6,pal.steel,16);b.tube([x,y,deckZ+1.6],[x,y-3,deckZ+2.1],.3,pal.bright,8);}
  for(const x of [-8.2,8.2]){b.ellipsoid(x,68.5,deckZ+1.4,1.5,4.4,.9,pal.steel,8,16);b.box(x-.8,65,deckZ+2,1.6,7,.2,pal.dark);}
 }else if(len===3){
  turret(0,22,4.2,2);bridge(35,10.5,13);mast(50,6.6);funnel(54,6.5,7);funnel(64,6,6);turret(0,76,3.9,2,Math.PI);
  for(const x of [-6.6,6.6]){b.ellipsoid(x,58.5,deckZ+1.3,1.1,5.4,.75,pal.steel,8,12);b.box(x-.5,55,deckZ+1.9,1,6,.2,pal.dark);}rail(-5,30,5,30);
 }else if(len===2){
  turret(0,15,3.2,1);bridge(25,8,9);funnel(34,4.8,4.4);
  for(const tx of [-2.7,0,2.7]){
   const a=[tx*Math.cos(-.32)+4*Math.sin(-.32),43+tx*Math.sin(-.32)-4*Math.cos(-.32),deckZ+1.4],c=[tx*Math.cos(-.32)-5*Math.sin(-.32),43+tx*Math.sin(-.32)+5*Math.cos(-.32),deckZ+1.4];
   b.tube(a,c,.8,pal.steel,12);b.tube(sub(a,mul(unit(sub(c,a)),.1)),a,.54,pal.dark,12);
  }
  panel(-3.7,50,7.4,4,pal.hull);for(let i=0;i<3;i++)rail(-2.5+i*2.5,50,-2.5+i*2.5,54,deckZ+1.6,.2);
 }else{
  turret(0,7,2.2,1);bridge(12,7.6,7);
  for(const x of [-3.6,3.6])panel(x-1.4,20,2.8,3.5,pal.dark,deckZ+.5,1.1);
  rail(-4.7,9,-4.7,19);rail(4.7,9,4.7,19);
 }
 // Publicly damaged decks receive shallow charred craters; no hidden hull data is used.
 for(let deck=0;deck<len;deck++)if(damage&(1<<deck)){
  const y=deck*32+12,r=len===1?4:5;
  b.ellipsoid(0,y,deckZ+.6,r,r*1.16,.22,'#20272a',5,18);
  for(let i=0;i<8;i++){const a=i/8*TAU,rr=r*(.85+.13*Math.sin(i*8+len));b.cone([Math.cos(a)*rr,y+Math.sin(a)*rr*1.2,deckZ+.4],[Math.cos(a)*(rr+1.4),y+Math.sin(a)*(rr+1.4)*1.2,deckZ+1.7],.55,.14,sunk?'#a5623c':'#88744f',6);}
 }
 return {mesh:b.finish(),width:48,height:32*len+16,anchorX:24,anchorY:12,kind:'ship'};
}

const vertexSource='attribute vec3 aPosition;attribute vec3 aNormal;attribute vec3 aColor;uniform vec2 uSize;uniform vec2 uAnchor;uniform vec3 uRight;uniform vec3 uDown;uniform vec3 uEye;uniform float uBank;uniform mediump float uShadow;varying mediump vec3 vNormal;varying mediump vec3 vColor;vec3 roll(vec3 p){float c=cos(uBank),s=sin(uBank);return vec3(p.x,p.y*c-p.z*s,p.y*s+p.z*c);}void main(){vec3 p=roll(aPosition);vNormal=roll(aNormal);vColor=aColor;if(uShadow>0.5){p.xy+=vec2(.48,.65)*max(p.z,0.0);p.z=-.1;}vec2 q=vec2(dot(p,uRight),dot(p,uDown))+uAnchor;gl_Position=vec4(q.x/uSize.x*2.0-1.0,1.0-q.y/uSize.y*2.0,-dot(p,uEye)*.003,1.0);}';
const fragmentSource='precision mediump float;varying mediump vec3 vNormal;varying mediump vec3 vColor;uniform mediump float uShadow;void main(){if(uShadow>0.5){gl_FragColor=vec4(.008,.025,.035,.28);return;}vec3 n=normalize(vNormal);vec3 light=normalize(vec3(-.55,-.75,1.25));vec3 view=normalize(vec3(-.16,.42,1.0));float d=max(dot(n,light),0.0);float fill=max(dot(n,normalize(vec3(.8,.3,.45))),0.0);float spec=pow(max(dot(n,normalize(light+view)),0.0),38.0)*.2;vec3 linear=pow(vColor,vec3(2.2))*(.36+.12*max(n.z,0.0)+.65*d+.14*fill)+vec3(.82,.93,1.0)*spec;gl_FragColor=vec4(pow(clamp(linear,0.0,1.0),vec3(1.0/2.2)),1.0);}';

class Renderer {
 constructor(){
  this.canvas=document.createElement('canvas');this.gl=null;this.program=null;this.models=new Map();this.views=new Map();this.cachedPixels=0;this.gpuDraws=0;this.softwareDraws=0;this.meshCount=0;this.triangleCount=0;this.error=null;
  try{
   const gl=this.canvas.getContext('webgl',{alpha:true,antialias:true,premultipliedAlpha:false,preserveDrawingBuffer:true,depth:true,stencil:false});
   if(!gl)throw Error('WebGL unavailable; using shaded triangle renderer');
   const compile=(type,source)=>{const shader=gl.createShader(type);gl.shaderSource(shader,source);gl.compileShader(shader);if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(shader));return shader;};
   const program=gl.createProgram();gl.attachShader(program,compile(gl.VERTEX_SHADER,vertexSource));gl.attachShader(program,compile(gl.FRAGMENT_SHADER,fragmentSource));gl.linkProgram(program);if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
   this.gl=gl;this.program=program;this.buffers=new WeakMap();this.locations={};
   for(const name of ['uSize','uAnchor','uBank','uShadow','uRight','uDown','uEye'])this.locations[name]=gl.getUniformLocation(program,name);
   this.attributes=['aPosition','aNormal','aColor'].map(name=>gl.getAttribLocation(program,name));
   this.canvas.addEventListener('webglcontextlost',event=>{event.preventDefault();this.gl=null;this.views.clear();this.cachedPixels=0;this.error='WebGL context lost; shaded triangle fallback active';});
  }catch(error){this.error=String(error.message||error);}
 }
 quality(requested,height){
  const target=Math.max(2,Number(requested)||2)*1.2,tiers=[2,4,8,12,16];let q=tiers.find(n=>n>=target)||16;
  const max=this.gl?this.gl.getParameter(this.gl.MAX_RENDERBUFFER_SIZE):4096;while(height*q>Math.min(max,4096)&&q>2)q/=2;return q;
 }
 model(key,create){
  if(this.models.has(key))return this.models.get(key);
  const value=create();if(!value)return null;this.models.set(key,value);this.meshCount++;this.triangleCount+=value.mesh.triangleCount;return value;
 }
 render(key,model,options={}){
  const q=this.quality(options.pixelRatio,model.height),bank=Math.round((Number(options.bank)||0)/.06)*.06,cacheKey=key+':'+q+':'+bank;
  if(this.views.has(cacheKey)){const hit=this.views.get(cacheKey);this.views.delete(cacheKey);this.views.set(cacheKey,hit);return hit;}
  const out=document.createElement('canvas');out.width=Math.ceil(model.width*q);out.height=Math.ceil(model.height*q);
  if(this.gl){try{this.renderGL(out,model,bank);}catch(error){this.error=String(error.message||error);this.renderCPU(out,model,bank);}}
  else this.renderCPU(out,model,bank);
  if(model.eye){
   const image=out.getContext('2d');image.save();image.globalCompositeOperation='source-atop';
   image.fillStyle='rgba(16,44,66,.21)';image.fillRect(0,0,out.width,out.height);image.restore();
  }
  this.views.set(cacheKey,out);this.cachedPixels+=out.width*out.height;while(this.views.size>96||this.cachedPixels>16*1024*1024){const oldest=this.views.keys().next().value,removed=this.views.get(oldest);this.cachedPixels-=removed.width*removed.height;this.views.delete(oldest);}return out;
 }
 renderGL(out,model,bank){
  const gl=this.gl,loc=this.locations;this.canvas.width=out.width;this.canvas.height=out.height;gl.viewport(0,0,out.width,out.height);gl.clearColor(0,0,0,0);gl.clearDepth(1);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);gl.useProgram(this.program);gl.enable(gl.DEPTH_TEST);gl.depthFunc(gl.LESS);gl.disable(gl.CULL_FACE);gl.enable(gl.BLEND);gl.blendFuncSeparate(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA,gl.ONE,gl.ONE_MINUS_SRC_ALPHA);
  let buffer=this.buffers.get(model.mesh);
  if(!buffer){buffer=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,model.mesh.vertices,gl.STATIC_DRAW);this.buffers.set(model.mesh,buffer);}
  else gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
  this.attributes.forEach((location,i)=>{gl.enableVertexAttribArray(location);gl.vertexAttribPointer(location,3,gl.FLOAT,false,36,i*12);});
  gl.uniform3fv(loc.uRight,model.right || [1,0,.16]);gl.uniform3fv(loc.uDown,model.down || [0,1,-.42]);gl.uniform3fv(loc.uEye,model.eye || [-.16,.42,1]);
  gl.uniform2f(loc.uSize,model.width,model.height);gl.uniform2f(loc.uAnchor,model.anchorX,model.anchorY);gl.uniform1f(loc.uBank,bank);
  if(model.shadow!==false){gl.disable(gl.BLEND);gl.uniform1f(loc.uShadow,1);gl.drawArrays(gl.TRIANGLES,0,model.mesh.vertices.length/9);this.gpuDraws++;}
  gl.enable(gl.BLEND);gl.uniform1f(loc.uShadow,0);gl.drawArrays(gl.TRIANGLES,0,model.mesh.vertices.length/9);this.gpuDraws++;
  const ctx=out.getContext('2d');ctx.drawImage(this.canvas,0,0);if(gl.getError()!==gl.NO_ERROR)throw Error('WebGL mesh draw failed');
 }
 renderCPU(out,model,bank){
  const c=out.getContext('2d'),d=model.mesh.vertices,q=out.width/model.width,cs=Math.cos(bank),sn=Math.sin(bank),view=model.eye || unit([-.16,.42,1]),light=unit([-.55,-.75,1.25]),fill=unit([.8,.3,.45]),half=unit(add(light,view)),faces=[];
  const rot=p=>[p[0],p[1]*cs-p[2]*sn,p[1]*sn+p[2]*cs],project=p=>[(dot(p,model.right || [1,0,.16])+model.anchorX)*q,(dot(p,model.down || [0,1,-.42])+model.anchorY)*q,dot(p,view)];
  const illuminate=(normal,color)=>{const n=unit(normal),l=.36+.12*Math.max(n[2],0)+.65*Math.max(dot(n,light),0)+.14*Math.max(dot(n,fill),0),spec=Math.pow(Math.max(dot(n,half),0),38)*.2;return color.map((v,j)=>Math.pow(clamp(Math.pow(v,2.2)*l+[.82,.93,1][j]*spec,0,1),1/2.2)*255);};
  c.beginPath();
  for(let i=0;i<d.length;i+=27){
   const points=[0,9,18].map(j=>rot([d[i+j],d[i+j+1],d[i+j+2]]));
   const shadow=points.map(p=>project([p[0]+.48*Math.max(p[2],0),p[1]+.65*Math.max(p[2],0),-.1]));
   const sa=(shadow[1][0]-shadow[0][0])*(shadow[2][1]-shadow[0][1])-(shadow[1][1]-shadow[0][1])*(shadow[2][0]-shadow[0][0]);if(sa<0)[shadow[1],shadow[2]]=[shadow[2],shadow[1]];c.moveTo(shadow[0][0],shadow[0][1]);c.lineTo(shadow[1][0],shadow[1][1]);c.lineTo(shadow[2][0],shadow[2][1]);c.closePath();
   const normals=[0,9,18].map(j=>rot([d[i+j+3],d[i+j+4],d[i+j+5]]));
   if(dot(unit(add(add(normals[0],normals[1]),normals[2])),view)<-.05)continue;
   faces.push({points:points.map(project),colors:[0,9,18].map((j,k)=>illuminate(normals[k],[d[i+j+6],d[i+j+7],d[i+j+8]]))});
  }
  if(model.shadow!==false){c.fillStyle='rgba(2,7,9,.25)';c.fill();}
  // Per-pixel depth, not painter sorting: a long deck must never cover raised turrets.
  const image=c.getImageData(0,0,out.width,out.height),pixels=image.data,depth=new Float32Array(out.width*out.height);depth.fill(-Infinity);
  for(const f of faces){
   const [a,b,e]=f.points,area=(b[0]-a[0])*(e[1]-a[1])-(b[1]-a[1])*(e[0]-a[0]);if(Math.abs(area)<1e-8)continue;
   const minX=Math.max(0,Math.floor(Math.min(a[0],b[0],e[0]))),maxX=Math.min(out.width-1,Math.ceil(Math.max(a[0],b[0],e[0]))),minY=Math.max(0,Math.floor(Math.min(a[1],b[1],e[1]))),maxY=Math.min(out.height-1,Math.ceil(Math.max(a[1],b[1],e[1])));
   for(let y=minY;y<=maxY;y++)for(let x=minX;x<=maxX;x++){
    const px=x+.5,py=y+.5,w0=((b[0]-px)*(e[1]-py)-(b[1]-py)*(e[0]-px))/area,w1=((e[0]-px)*(a[1]-py)-(e[1]-py)*(a[0]-px))/area,w2=1-w0-w1;
    if(w0<-.00001||w1<-.00001||w2<-.00001)continue;
    const z=w0*a[2]+w1*b[2]+w2*e[2],offset=y*out.width+x;if(z<depth[offset])continue;depth[offset]=z;
    for(let k=0;k<3;k++)pixels[offset*4+k]=Math.round(w0*f.colors[0][k]+w1*f.colors[1][k]+w2*f.colors[2][k]);pixels[offset*4+3]=255;
   }
  }
  c.putImageData(image,0,0);this.softwareDraws++;
 }

 snapshot(){return {ready:true,backend:this.gl?'webgl':'software-3d',modelsBuilt:this.meshCount,triangles:this.triangleCount,cachedViews:this.views.size,cachedPixels:this.cachedPixels,pixelBudget:16*1024*1024,gpuDraws:this.gpuDraws,softwareDraws:this.softwareDraws,error:this.error,projection:'oblique-orthographic',geometry:'original procedural triangle meshes'};}
}
let instance=null;
const engine=()=>instance||(instance=new Renderer());
window.NavalModels3D={
 getShipMesh(len,sunk,damage){const r=engine(),key='ship:'+len+':'+Number(sunk)+':'+damage;return r.model(key,()=>buildShip(len,sunk,damage)).mesh;},
 getShip(len,sunk=false,damage=0,pixelRatio=2){const r=engine(),key='ship:'+len+':'+Number(sunk)+':'+damage,m=r.model(key,()=>buildShip(clamp(len,1,4),sunk,damage));return r.render(key,m,{pixelRatio});},
 // The board and model share their horizontal axes. Elevation is applied to
 // mesh vertices before the depth test, so masts stay upright in both headings.
 getShipView(len,sunk,damage,yaw,pitch,pixelRatio){
  const renderer=engine(),key='ship:'+len+':'+Number(sunk)+':'+damage;
  const source=renderer.model(key,()=>buildShip(len,sunk,damage));
  if(!source.corners){
   const min=[Infinity,Infinity,Infinity],max=[-Infinity,-Infinity,-Infinity],vertices=source.mesh.vertices;
   for(let i=0;i<vertices.length;i+=9)for(let axis=0;axis<3;axis++){
    min[axis]=Math.min(min[axis],vertices[i+axis]);max[axis]=Math.max(max[axis],vertices[i+axis]);
   }
   source.corners=[];
   for(const x of [min[0],max[0]])for(const y of [min[1],max[1]])for(const z of [min[2],max[2]])source.corners.push([x,y,z]);
  }
  const viewKey=yaw.toFixed(5)+':'+pitch.toFixed(5);
  source.views ??= new Map();
  let model=source.views.get(viewKey);
  if(!model){
   const right=[Math.cos(yaw),-Math.sin(yaw),0];
   const down=[Math.sin(yaw)*Math.sin(pitch),Math.cos(yaw)*Math.sin(pitch),-Math.cos(pitch)];
   const xs=source.corners.map(p=>dot(p,right)),ys=source.corners.map(p=>dot(p,down));
   const left=Math.min(...xs),top=Math.min(...ys);
   model={mesh:source.mesh,right,down,eye:cross(right,down),shadow:false,anchorX:2-left,anchorY:2-top,
    width:Math.ceil(Math.max(...xs)-left)+4,height:Math.ceil(Math.max(...ys)-top)+4};
   if(source.views.size>=12)source.views.delete(source.views.keys().next().value);
   source.views.set(viewKey,model);
  }
  return {...model,image:renderer.render(key+':'+viewKey,model,{pixelRatio})};
 },
 getObject(kind,options={}){if(!window.NavalObjectModels3D)return null;const r=engine(),key='object:'+kind,m=r.model(key,()=>window.NavalObjectModels3D(kind));if(!m)return null;m.shadow=!['bomber','fighter','nuke_plane','bomb','nuke_bomb','torpedo'].includes(kind);return {image:r.render(key,m,options),width:m.width,height:m.height,anchorX:m.anchorX,anchorY:m.anchorY};},
 snapshot(){return engine().snapshot();}
};
})();
