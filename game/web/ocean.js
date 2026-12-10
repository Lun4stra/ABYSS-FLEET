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
uniform vec2 origin;
uniform vec2 span;
uniform mat2 inverseView;
uniform float lens;
// Layer long undulations with short, wind-bent crests. Only their upper
// slopes catch the diffuse night sky; there is no point-light specular term.
float grain(vec2 p){
    vec2 i=floor(p),f=fract(p); f=f*f*(3.-2.*f);
    vec4 k=vec4(0.,1.,57.,58.)+dot(i,vec2(1.,57.));
    vec4 r=fract(sin(k)*4375.21);
    return mix(mix(r.x,r.y,f.x),mix(r.z,r.w,f.x),f.y);
}
vec3 sea(vec2 p,float detail){
    float t=mod(time,8192.);
    vec2 bend=vec2(sin(.53*p.y+.24*p.x+.16*t),sin(.38*p.x-.21*p.y-.14*t));
    float drift=grain(p*.47+vec2(.036*t,-.041*t));
    vec2 q=p+.68*bend+vec2(1.7,-1.3)*drift;
    float swell=sin(dot(q,vec2(.65,1.43))-.52*t);
    float crossed=sin(dot(q,vec2(-.83,1.12))-.37*t);
    float face=.5+.3*swell+.2*crossed;
    // A passing wave train carries a few short crest segments. The width is
    // measured in rendered pixels, so zooming does not turn them into bands.
    float phase=dot(q,vec2(1.38,4.12))+.84*swell+.4*crossed-.78*t;
    float ridge=sin(phase);
    float px=.04;
#ifdef WAVE_DERIVATIVES
    px=max(.012,fwidth(ridge));
#endif
    float line=1.-smoothstep(.38*px,1.8*px+.035,abs(ridge-.24));
    float packet=smoothstep(.35,.76,grain(q*vec2(.73,1.63)-vec2(.031,.085)*t));
    float exposed=smoothstep(-.32,.82,swell+.43*crossed);
    float crest=line*packet*exposed*detail*(1.-smoothstep(.48,1.2,px));
    float lee=smoothstep(-.8,-.25,ridge)*(1.-smoothstep(-.24,.0,ridge))*packet*detail;
    vec3 body=mix(vec3(.026,.058,.084),vec3(.049,.10,.135),face);
    return body+vec3(.072,.095,.105)*crest-vec3(.009,.014,.017)*lee;
}
void main() {
    vec2 uv=gl_FragCoord.xy/size;
    if(harbor<.5){
        vec2 screen=vec2(uv.x,1.-uv.y)*span;
        float ray=1.+(screen.y-span.y*.5)*lens;
        vec3 horizon=vec3(.096,.145,.20);
        if(ray<=0.){
            gl_FragColor=vec4(mix(horizon,vec3(.027,.051,.089),smoothstep(0.,1.4,-ray)),1.);return;
        }
        screen=span*.5+(screen-span*.5)/max(ray,.016);
        vec2 p=inverseView*(screen-origin)*.021;
        gl_FragColor=vec4(mix(horizon,sea(p,smoothstep(.04,.44,ray)),smoothstep(.015,.42,ray)),1.);
        return;
    }
    float gap=.72-uv.y;
    vec3 haze=vec3(.104,.166,.223),sky=vec3(.034,.064,.111);
    vec3 color=mix(haze,sky,smoothstep(0.,.32,-gap));
    vec2 moon=vec2((uv.x-.91)*size.x/size.y,uv.y-.847);
    float distanceToMoon=length(moon);
    if(gap<=0.){
        color+=vec3(.14,.17,.19)*exp(-distanceToMoon*30.);
        color=mix(color,vec3(.67,.75,.80),1.-smoothstep(.011,.013,distanceToMoon));
    }else{
        float d=1./max(gap,.014);
        vec2 p=vec2((uv.x-.5)*size.x/size.y,1.)*d*4.;
        float detail=1.-smoothstep(8.,32.,d);
        color=sea(p,detail);
        float lane=exp(-abs(uv.x-.91)*10.);
        color+=vec3(.028,.039,.049)*lane*detail;
        color=mix(color,haze,exp(-gap*16.));
    }
    gl_FragColor=vec4(color,1.);
}`;
    function init() {
        gl=surface.getContext('webgl',{alpha:false,antialias:false,depth:false,preserveDrawingBuffer:true,powerPreference:'low-power'});
        if(!gl)return;
        const derivatives=gl.getExtension('OES_standard_derivatives');
        const waterShader=(derivatives?'#extension GL_OES_standard_derivatives : enable\n#define WAVE_DERIVATIVES\n':'')+fragment;
        program=gl.createProgram();
        for(const [type,src] of [[gl.VERTEX_SHADER,'attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}'],[gl.FRAGMENT_SHADER,waterShader]]){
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
        locations=['size','time','harbor','origin','span','inverseView','lens'].map(key=>gl.getUniformLocation(program,key));
    }
    // Retain the ocean between animation ticks; the 2D surface is the fallback.
    const frame=document.createElement('canvas'), ctx=frame.getContext('2d');
    return { draw(c,w,h,t,harbor=false,camera=null,m=null,lens=0) {
        if(gl===undefined)init();
        const ratio=Math.min(window.devicePixelRatio||1,2560/w,1600/h);
        const width=Math.max(1,Math.round(w*ratio)),height=Math.max(1,Math.round(h*ratio));
        const gpu=gl && !gl.isContextLost(),output=gpu?surface:frame;
        if(output.width!==width||output.height!==height||Math.abs(t-last)>1/30||harbor!==lastHarbor||lens!==this.lens||camera && (camera.x!==this.x||camera.y!==this.y||camera.scale!==this.scale||m.a!==this.axis||m.d!==this.vertical)){
            this.x=camera?.x;this.y=camera?.y;this.scale=camera?.scale;this.axis=m?.a;this.vertical=m?.d;
            last=t;lastHarbor=harbor;this.lens=lens;
            if(output.width!==width||output.height!==height){output.width=width;output.height=height;}
            if(gpu){
                gl.viewport(0,0,width,height);gl.uniform1f(locations[6],lens);
                gl.uniform2f(locations[0],width,height);gl.uniform1f(locations[1],t);gl.uniform1f(locations[2],harbor?1:0);
                const det=m ? (m.a*m.d-m.b*m.c)*camera.scale : 1;
                gl.uniform2f(locations[3],camera?.x||0,camera?.y||0);gl.uniform2f(locations[4],w,h);
                gl.uniformMatrix2fv(locations[5],false,m ? [m.d/det,-m.b/det,-m.c/det,m.a/det] : [1,0,0,1]);
                gl.drawArrays(gl.TRIANGLES,0,3);
            }else{
                const horizon=harbor?height*.28:0, g=ctx.createLinearGradient(0,0,0,height);
                g.addColorStop(0,'#101f33');if(harbor)g.addColorStop(.28,'#203447');g.addColorStop(1,'#0b202e');
                ctx.fillStyle=g;ctx.fillRect(0,0,width,height);ctx.strokeStyle='rgba(92,132,153,.065)';
                if(harbor){
                    ctx.fillStyle='#8499aa';ctx.beginPath();ctx.arc(width*.91,height*.153,height*.012,0,Math.PI*2);ctx.fill();
                }
                for(let row=1;row<=22;row++){
                    const d=row/22,y=horizon+(harbor?d*d:d)*(height-horizon);
                    ctx.beginPath();
                    for(let x=0;x<=width+12;x+=12){const yy=y+d*(Math.sin(x*.024+row+t)*2+Math.cos(x*.054+t*.6+row));if(x===0)ctx.moveTo(x,yy);else ctx.lineTo(x,yy);}
                    ctx.stroke();
                }
            }
        }
        c.drawImage(output,0,0,w,h);
    }};
})();
