'use strict';
/* The horizon and wave normals share a perspective water plane. Render at a
   bounded resolution; tactical cells and the ship silhouettes stay full size. */
window.FleetOcean = (() => {
    const surface = document.createElement('canvas');
    let gl, program, locations, last = -Infinity, lastHarbor;
    const fragment = `precision highp float;
uniform vec2 size;
uniform float time;
uniform float harbor;
float wave(vec2 p, vec2 k, float speed) {
    return cos(dot(p,k)+speed*time);
}
void main() {
    vec2 uv=gl_FragCoord.xy/size;
    float horizon=mix(1.16,.72,harbor), gap=horizon-uv.y;
    vec3 haze=vec3(.39,.52,.56), sky=vec3(.12,.22,.30);
    vec3 color=mix(haze,sky,smoothstep(0.,.32,-gap));
    if(gap>0.) {
        float depth=1./max(gap,.009);
        vec2 p=vec2((uv.x-.5)*size.x/size.y,1.)*depth*2.7;
        p+=.26*vec2(sin(p.y*1.7+p.x*.6+time*.21),sin(p.x*.9-time*.17));
        vec2 slope=vec2(.17,.11)*wave(p,vec2(2.1,1.3),.73)
                  +vec2(-.12,.19)*wave(p,vec2(-2.8,4.5),-.93);
        float fine=1.-smoothstep(8.,27.,depth);
        slope+=fine*(vec2(.08,.095)*wave(p,vec2(13.,8.5),1.6)
                   +vec2(.05,-.08)*wave(p,vec2(22.,-18.),-2.2));
        vec3 n=normalize(vec3(-slope.x,1.,-slope.y));
        float crest=smoothstep(.04,.44,slope.y+.38*slope.x);
        vec3 water=mix(vec3(.027,.104,.137),vec3(.095,.24,.28),crest);
        vec3 eye=normalize(vec3(-p.x,1.,-depth)),light=normalize(vec3(.35,.34,.82));
        float glint=pow(max(0.,dot(n,normalize(eye+light))),90.);
        color=mix(water+vec3(.34,.32,.25)*glint,haze,exp(-gap*10.));
    }
    gl_FragColor=vec4(color*mix(.55,1.,harbor),1.);
}`;
    function init() {
        gl=surface.getContext('webgl',{alpha:false,antialias:false,depth:false});
        if(!gl)return;
        program=gl.createProgram();
        for(const [type,src] of [[gl.VERTEX_SHADER,'attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}'],[gl.FRAGMENT_SHADER,fragment]]){
            const shader=gl.createShader(type);
            gl.shaderSource(shader,src);gl.compileShader(shader);
            gl.attachShader(program,shader);
        }
        gl.linkProgram(program);
        if(!gl.getProgramParameter(program,gl.LINK_STATUS)){gl=null;return;}
        gl.useProgram(program);
        const buffer=gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
        gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);
        const attr=gl.getAttribLocation(program,'p');
        gl.enableVertexAttribArray(attr);gl.vertexAttribPointer(attr,2,gl.FLOAT,false,0,0);
        locations=['size','time','harbor'].map(key=>gl.getUniformLocation(program,key));
    }
    // A retained 2D copy also survives browsers discarding the GL drawing buffer.
    const frame=document.createElement('canvas'), ctx=frame.getContext('2d');
    return { draw(c,w,h,t,harbor=false) {
        if(gl===undefined)init();
        const width=Math.max(1,Math.min(880,Math.round(w*.65))),height=Math.max(1,Math.round(width*h/w));
        if(frame.width!==width||frame.height!==height||Math.abs(t-last)>.055||harbor!==lastHarbor){
            last=t;lastHarbor=harbor;
            if(frame.width!==width||frame.height!==height){frame.width=surface.width=width;frame.height=surface.height=height;}
            if(gl&&!gl.isContextLost()){
                gl.viewport(0,0,width,height);
                gl.uniform2f(locations[0],width,height);gl.uniform1f(locations[1],t);gl.uniform1f(locations[2],harbor?1:0);
                gl.drawArrays(gl.TRIANGLES,0,3);ctx.drawImage(surface,0,0);
            }else{
                const horizon=harbor?height*.28:0, g=ctx.createLinearGradient(0,0,0,height);
                g.addColorStop(0,'#27414e');if(harbor)g.addColorStop(.28,'#617e89');g.addColorStop(1,'#0a2733');
                ctx.fillStyle=g;ctx.fillRect(0,0,width,height);ctx.strokeStyle='rgba(153,196,198,.19)';
                for(let row=1;row<=46;row++){
                    const d=row/46,y=horizon+d*d*(height-horizon);
                    ctx.beginPath();
                    for(let x=0;x<=width+12;x+=12){const yy=y+d*(Math.sin(x*.024+row+t)*2+Math.cos(x*.054+t*.6+row));if(x===0)ctx.moveTo(x,yy);else ctx.lineTo(x,yy);}
                    ctx.stroke();
                }
            }
        }
        c.drawImage(frame,0,0,w,h);
    }};
})();
