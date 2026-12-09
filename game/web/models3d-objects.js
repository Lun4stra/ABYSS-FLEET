'use strict';
(() => {
// Every body below is a closed volumetric mesh. Coordinates retain the original
// game silhouettes; the renderer supplies light, depth and orthographic view.
const cache=new Map(),TAU=Math.PI*2;
const rect=(x,y,w,h)=>[[x,y],[x+w,y],[x+w,y+h],[x,y+h]];
function loft(b,axis,sections,color,sides=20){
 const ring=s=>Array.from({length:sides},(_,i)=>{const a=i*TAU/sides;return axis==='x'?[s[0],Math.cos(a)*s[1],s[3]+Math.sin(a)*s[2]]:[Math.cos(a)*s[1],s[0],s[3]+Math.sin(a)*s[2]];});
 const rings=sections.map(ring);
 for(let r=1;r<rings.length;r++)for(let i=0;i<sides;i++){const j=(i+1)%sides,a=rings[r-1][i],bb=rings[r][i],c=rings[r][j],d=rings[r-1][j];if(axis==='x'){b.triangle(a,c,bb,color);b.triangle(a,d,c,color);}else{b.triangle(a,bb,c,color);b.triangle(a,c,d,color);}}
 for(const [index,first] of [[0,true],[rings.length-1,false]]){const s=sections[index],center=axis==='x'?[s[0],0,s[3]]:[0,s[0],s[3]],flip=axis==='x'?first:!first;for(let i=0;i<sides;i++){const j=(i+1)%sides;b.triangle(center,rings[index][flip?j:i],rings[index][flip?i:j],color);}}
}
function plane(b,kind){
 const fighter=kind==='fighter',heavy=kind==='nuke_plane';
 const wing=fighter?[[-18,-4],[-28,-27],[-17,-25],[17,-4]]:[[-14,-3],[-25,-42],[-14,-40],[12,-5]];
 const wingColor=heavy?'#9baba5':fighter?'#779395':'#829c9a';
 for(const sign of [-1,1]){
  const shape=wing.map(([x,y])=>[x,y*sign]);b.prism(shape,1.3,2.7,wingColor,.4);
  b.prism([[-22,sign*(fighter?24:37)],[-18,sign*(fighter?24:37)],[-11,sign*10],[-15,sign*10]],2.72,2.94,'#9bafa3',.1);
  b.tube([-18,sign*10,3],[-22,sign*(fighter?24:37),3],.22,'#d0d5bd',8);
  b.tube([-20,sign*(fighter?20:32),3.05],[-12,sign*(fighter?19:31),3.05],.22,'#355361',8);
  b.prism([[-27,sign*2],[-39,sign*17],[-45,sign*16],[-40,0]],1.8,3.1,'#58747b',.35);
 }
 loft(b,'x',[[-40,.65,.7,4],[-23,4,3.7,5.1],[17,5.7,4.7,5.6],[29,4.8,4.1,5.3],[37,2.4,2.5,4.7],[43,0,0,4]],heavy?'#b8c2b2':'#b8c5b6',24);
 b.prism([[-37,0],[-34,-.6],[-24,-.6],[-29,0]],4.8,11.8,'#748e87',.2);
 // The glass canopy is raised above the fuselage, with metal frame ribs.
 b.ellipsoid(27,0,9,8,3.8,2.8,'#21485a',8,20);
 for(const x of [23,29,33])b.tube([x,-3.1,10],[x,3.1,10],.24,'#c7cebb',8);
 b.tube([21,0,11.7],[34,0,10.5],.24,'#a2bbb4',8);
 for(const x of [-22,-10,2,13])b.tube([x,-3.7,8.4],[x,3.7,8.4],.18,'#536e75',8);
 if(!fighter){
  for(const y of [-28,-13,13,28]){
   b.ellipsoid(-2,y,4.3,10,2.65,2.55,'#8ea59c',9,20);
   b.tube([6.7,y,4.3],[9.2,y,4.3],1.6,'#344e5b',16);
   b.cone([9.1,y,4.3],[11.3,y,4.3],1.65,.45,'#ced4bc',16);
   b.tube([-8,y-2,5.9],[-8,y+2,5.9],.19,'#516e73',8);
  }
 }else{
  for(const y of [-3,3]){
   b.tube([-29,y,4.6],[-22,y,4.6],1.5,'#405c68',16);
   b.tube([-30,y,4.6],[-29,y,4.6],1.15,'#152e3b',16);
  }
 }
 b.ellipsoid(-18,-(fighter?25:40),3.2,1.1,1.1,.8,'#b45640',6,10);
 b.ellipsoid(-18,fighter?25:40,3.2,1.1,1.1,.8,'#7fa88c',6,10);
 return {width:118,height:112,anchorX:58,anchorY:56};
}
function bomb(b,nuclear){
 if(nuclear){
  loft(b,'y',[[-11,3.1,2.5,5],[-7,3.8,3.3,5],[4,4.5,3.8,5],[9,3.2,2.8,5],[13,0,0,5]],'#a5b39f',24);
  b.prism([[-3,-9],[-7,-14],[-7,-9],[-3,-5]],4.1,5.9,'#91a39a',.2);
  b.prism([[3,-9],[7,-14],[7,-9],[3,-5]],4.1,5.9,'#91a39a',.2);
  b.prism(rect(-.65,-13,1.3,8),5,11,'#a8b7a5',.2);
  b.tube([-3.9,2,7.2],[3.9,2,7.2],.6,'#344b51',12);
  b.tube([-6,-12,5.8],[6,-12,5.8],.35,'#d4d7bf',10);
  b.tube([-2.8,-7,7.5],[-2.8,4,7.5],.25,'#dddac0',8);
  return {width:26,height:40,anchorX:12,anchorY:22};
 }
 loft(b,'y',[[-6,1.8,1.6,3],[-4,2.3,2.1,3],[3,2.5,2.2,3],[7,0,0,3]],'#b2bba3',20);
 b.prism([[-1.8,-5],[-4,-7],[-4,-4],[-1.8,-2]],2.6,3.5,'#c9ceb8',.15);
 b.prism([[1.8,-5],[4,-7],[4,-4],[1.8,-2]],2.6,3.5,'#c9ceb8',.15);
 b.prism(rect(-.35,-7,.7,5),3,6.1,'#94a795',.1);
 b.tube([-2,-3,4.5],[2,-3,4.5],.3,'#42575a',10);
 return {width:16,height:23,anchorX:7,anchorY:12};
}
function torpedo(b){
 loft(b,'x',[[-9,.7,.7,2.7],[-7,2.2,2.1,2.7],[5,2.2,2.1,2.7],[9,0,0,2.7]],'#a2b9ae',20);
 b.prism([[-9,-3.8],[-5,-1.7],[-5,1.7],[-9,3.8]],2.1,3.1,'#6d8b8d',.2);
 b.prism(rect(-9,-.35,4,.7),2.7,6,'#8ca49c',.15);
 b.tube([-11,0,2.7],[-8,0,2.7],.6,'#c2cbb5',12);
 b.tube([5,-1.5,3.8],[5,1.5,3.8],.22,'#526e72',10);
 return {width:30,height:17,anchorX:15,anchorY:9};
}
function mine(b){
 b.ellipsoid(0,0,6.2,6.2,6.2,6.2,'#52676b',12,24);
 for(let i=0;i<6;i++){
  const a=i*TAU/6,ca=Math.cos(a),sa=Math.sin(a),z=5.8+(i%2)*1.8;
  b.cone([ca*4.8,sa*4.8,z],[ca*9,sa*9,z+.4],1.05,.65,'#a4b3a5',12);
  b.ellipsoid(ca*9,sa*9,z+.4,.95,.95,.85,'#b1b9a6',5,10);
 }
 b.tube([0,0,11],[0,0,13.2],.9,'#8fa897',12);
 b.ellipsoid(0,0,13.3,1.3,1.3,.7,'#c1c5a5',6,12);
 return {width:30,height:35,anchorX:13,anchorY:19};
}
function aa(b){
 b.prism(rect(-7,-5,14,11),.5,2.8,'#536c70',.7);
 b.prism(rect(-5.4,-3.7,10.8,8.4),2.8,3.5,'#a4b6a8',.35);
 b.ellipsoid(0,0,4.7,4.3,4.3,2.4,'#879c93',10,20);
 for(const [sx,ex,ey] of [[-2,-5,-10],[2,-1,-11]]){
  b.tube([sx,0,5.6],[ex,ey,7.4],.9,'#b7c8b7',16);
  const dx=ex-sx,dy=ey,len=Math.hypot(dx,dy),mx=ex+dx/len*.5,my=ey+dy/len*.5;
  b.tube([ex,ey,7.4],[mx,my,7.5],.63,'#203d49',16);
 }
 b.prism(rect(-3,1.2,6,2.4),6.2,7.4,'#a6b8a7',.3);
 return {width:28,height:31,anchorX:13,anchorY:19};
}
window.NavalObjectModels3D=kind=>{
 if(cache.has(kind))return cache.get(kind);
 const b=new window.NavalMesh3D.Builder();let dimensions;
 if(['bomber','fighter','nuke_plane'].includes(kind))dimensions=plane(b,kind);
 else if(kind==='bomb'||kind==='nuke_bomb')dimensions=bomb(b,kind==='nuke_bomb');
 else if(kind==='torpedo')dimensions=torpedo(b);
 else if(kind==='mine')dimensions=mine(b);
 else if(kind==='aa')dimensions=aa(b);
 else return null;
 const result={mesh:b.finish(),...dimensions};cache.set(kind,result);return result;
};
})();
