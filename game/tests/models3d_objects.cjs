/* Structural geometry check: real depth and finite triangles for every body. */
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const root=path.resolve(__dirname,'..'),context={window:{},Float32Array,Map,Math,performance};
vm.createContext(context);
for(const name of ['models3d.js','models3d-objects.js'])vm.runInContext(fs.readFileSync(path.join(root,'web',name),'utf8'),context,{filename:name});
const models=[];
for(const kind of ['bomber','fighter','nuke_plane','bomb','nuke_bomb','torpedo','mine','aa']){
 const model=context.window.NavalObjectModels3D(kind),data=model.mesh.vertices;
 assert(data.length===model.mesh.triangleCount*27&&model.mesh.triangleCount>100,kind+' triangle buffer');
 assert(Array.from(data).every(Number.isFinite),kind+' finite geometry and normals');
 const lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
 for(let i=0;i<data.length;i+=9){
  for(let k=0;k<3;k++){lo[k]=Math.min(lo[k],data[i+k]);hi[k]=Math.max(hi[k],data[i+k]);}
  const x=data[i]+.16*data[i+2]+model.anchorX,y=data[i+1]-.42*data[i+2]+model.anchorY;
  assert(x>=0&&x<=model.width&&y>=0&&y<=model.height,kind+' projected body fits its declared canvas');
 }
 assert(hi[0]-lo[0]>2&&hi[1]-lo[1]>2&&hi[2]-lo[2]>2,kind+' has actual three-dimensional volume');
 assert(context.window.NavalObjectModels3D(kind)===model,kind+' reuses immutable mesh geometry');
 models.push({kind,triangles:model.mesh.triangleCount,bounds:{min:lo,max:hi},logicalSize:[model.width,model.height]});
 console.log('PASS',kind,model.mesh.triangleCount,'triangles, real XYZ depth, bounded projection');
}
assert(context.window.NavalObjectModels3D('unknown')===null);
const out=path.join(root,'artifacts/models3d-objects-v041.json');
fs.writeFileSync(out,JSON.stringify({version:'0.4.1',status:'passed',models},null,2)+'\n');
console.log('PASS eight mesh variants and unknown-kind handling');
