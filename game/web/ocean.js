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
    float shortWave=sin(dot(q,vec2(1.33,4.7))+.8*swell-.87*t);
    float ripple=sin(dot(q,vec2(-3.2,12.6))+.8*crossed-1.42*t);
    float crest=smoothstep(.70,1.0,shortWave)*smoothstep(-.4,.85,swell+.27*crossed);
    float gust=grain(vec2(q.x*1.6,q.y*3.1)+vec2(.12*t,-.19*t));
    float flecks=smoothstep(.46,1.,ripple)*smoothstep(.42,.88,gust)*detail;
    crest*=.22+.78*gust;
    vec3 deep=vec3(.025,.069,.104), face=vec3(.072,.162,.204);
    return mix(deep,face,clamp(.43+.25*swell+.17*crossed,0.,1.))
           +vec3(.031,.054,.064)*crest*detail+vec3(.036,.054,.070)*flecks;
}
void main() {
    vec2 uv=gl_FragCoord.xy/size;
    if(harbor<.5){
        vec2 screen=vec2(uv.x,1.-uv.y)*span;
        vec2 p=inverseView*(screen-origin)*.053;
        gl_FragColor=vec4(sea(p,1.),1.);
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
        vec2 p=vec2((uv.x-.5)*size.x/size.y,1.)*d*7.;
        float detail=1.-smoothstep(8.,32.,d);
        color=sea(p,detail);
        float lane=exp(-abs(uv.x-.91)*10.);
        color+=vec3(.028,.039,.049)*lane*detail;
        color=mix(color,haze,exp(-gap*16.));
    }
    gl_FragColor=vec4(color,1.);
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
        locations=['size','time','harbor','origin','span','inverseView'].map(key=>gl.getUniformLocation(program,key));
    }
    // A retained 2D copy also survives browsers discarding the GL drawing buffer.
    const frame=document.createElement('canvas'), ctx=frame.getContext('2d');
    return { draw(c,w,h,t,harbor=false,camera=null,m=null) {
        if(gl===undefined)init();
        const width=Math.max(1,Math.min(880,Math.round(w*.65))),height=Math.max(1,Math.round(width*h/w));
        if(frame.width!==width||frame.height!==height||Math.abs(t-last)>.055||harbor!==lastHarbor||camera && (camera.x!==this.x||camera.y!==this.y||camera.scale!==this.scale||m.a!==this.axis||m.d!==this.vertical)){
            this.x=camera?.x;this.y=camera?.y;this.scale=camera?.scale;this.axis=m?.a;this.vertical=m?.d;
            last=t;lastHarbor=harbor;
            if(frame.width!==width||frame.height!==height){frame.width=surface.width=width;frame.height=surface.height=height;}
            if(gl&&!gl.isContextLost()){
                gl.viewport(0,0,width,height);
                gl.uniform2f(locations[0],width,height);gl.uniform1f(locations[1],t);gl.uniform1f(locations[2],harbor?1:0);
                const det=m ? (m.a*m.d-m.b*m.c)*camera.scale : 1;
                gl.uniform2f(locations[3],camera?.x||0,camera?.y||0);gl.uniform2f(locations[4],w,h);
                gl.uniformMatrix2fv(locations[5],false,m ? [m.d/det,-m.b/det,-m.c/det,m.a/det] : [1,0,0,1]);
                gl.drawArrays(gl.TRIANGLES,0,3);ctx.drawImage(surface,0,0);
            }else{
                const horizon=harbor?height*.28:0, g=ctx.createLinearGradient(0,0,0,height);
                g.addColorStop(0,'#101f33');if(harbor)g.addColorStop(.28,'#203447');g.addColorStop(1,'#0b202e');
                ctx.fillStyle=g;ctx.fillRect(0,0,width,height);ctx.strokeStyle='rgba(121,167,186,.14)';
                if(harbor){
                    ctx.fillStyle='#8499aa';ctx.beginPath();ctx.arc(width*.91,height*.153,height*.012,0,Math.PI*2);ctx.fill();
                }
                for(let row=1;row<=46;row++){
                    const d=row/46,y=horizon+(harbor?d*d:d)*(height-horizon);
                    ctx.beginPath();
                    for(let x=0;x<=width+12;x+=12){const yy=y+d*(Math.sin(x*.024+row+t)*2+Math.cos(x*.054+t*.6+row));if(x===0)ctx.moveTo(x,yy);else ctx.lineTo(x,yy);}
                    ctx.stroke();
                }
            }
        }
        c.drawImage(frame,0,0,w,h);
    }};
})();
