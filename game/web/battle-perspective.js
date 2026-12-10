'use strict';
// A single perspective and depth buffer for the board surfaces and all hull meshes.
window.BattlePerspective = class BattlePerspective {
    constructor() {
        this.canvas=document.createElement('canvas');
        const gl=this.gl=this.canvas.getContext('webgl',{alpha:true,antialias:true,premultipliedAlpha:true});
        if(!gl)throw new Error('WebGL unavailable');
        this.meshes=new WeakMap();this.boards=new Map();
        const vertex=`
            attribute vec3 position, normal, color;
            uniform vec2 viewport, offset, origin, heading, extent;
            uniform vec4 axes;
            uniform vec3 flash;
            uniform float zoom, focal, pitch, roll, heave;
            uniform mediump float layer,opacity;
            varying mediump vec2 uv;
            varying mediump vec3 tint;
            void main(){
                vec3 p=position;
                uv=p.xy;
                if(layer>.5){
                    p=vec3(origin+uv*extent,0.);
                }else{
                    mat2 turn=mat2(heading.x,heading.y,-heading.y,heading.x);
                    float cs=cos(roll),sn=sin(roll);
                    p.xz=mat2(cs,sn,-sn,cs)*p.xz;
                    p=vec3(origin+turn*p.xy,p.z*1.35+heave);
                    vec3 n=normalize(vec3(turn*normal.xy,normal.z/1.35));
                    float moon=max(dot(n,normalize(vec3(-.6,-.45,.95))),0.);
                    float rim=max(dot(n,normalize(vec3(.8,.4,.32))),0.);
                    tint=color*(.47+.61*moon+.19*rim)+vec3(.024,.043,.058)*rim+vec3(.6,.25,.07)*flash.z*max(0.,1.-distance(p.xy,flash.xy)/78.);
                }
                vec2 plane=(vec2(dot(axes.xy,p.xy),dot(axes.zw,p.xy))*zoom+offset)-viewport*.5;
                float depth=focal-plane.y*cos(pitch)/sin(pitch)-p.z*zoom*sin(pitch);
                plane.y-=p.z*zoom*cos(pitch);
                gl_Position=vec4(plane*vec2(2.,-2.)*focal/viewport,depth-2.,depth);
            }`;
        const fragment=`precision mediump float;
            uniform sampler2D surface;
            uniform float layer,opacity;
            varying mediump vec2 uv;
            varying mediump vec3 tint;
            void main(){gl_FragColor=layer>.5?texture2D(surface,uv):vec4(tint,1.)*opacity;}`;
        const program=this.program=gl.createProgram();
        for(const [type,src] of [[gl.VERTEX_SHADER,vertex],[gl.FRAGMENT_SHADER,fragment]]){
            const shader=gl.createShader(type);gl.shaderSource(shader,src);gl.compileShader(shader);
            if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(shader));
            gl.attachShader(program,shader);gl.deleteShader(shader);
        }
        gl.linkProgram(program);
        if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
        this.u={};this.a={};
        for(const name of ['viewport','offset','origin','heading','extent','axes','zoom','focal','pitch','layer','roll','heave','opacity','flash'])this.u[name]=gl.getUniformLocation(program,name);
        for(const name of ['position','normal','color'])this.a[name]=gl.getAttribLocation(program,name);
        this.quad=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,this.quad);
        gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([0,0,1,0,0,1,1,1]),gl.STATIC_DRAW);
        this.texture=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,this.texture);
        for(const key of [gl.TEXTURE_WRAP_S,gl.TEXTURE_WRAP_T])gl.texParameteri(gl.TEXTURE_2D,key,gl.CLAMP_TO_EDGE);
        for(const key of [gl.TEXTURE_MIN_FILTER,gl.TEXTURE_MAG_FILTER])gl.texParameteri(gl.TEXTURE_2D,key,gl.LINEAR);
        gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL,true);
        this.tile=document.createElement('canvas').getContext('2d');
        this.overlay=document.createElement('canvas').getContext('2d');
    }
    begin(s){
        const gl=this.gl,u=this.u,{width:w,height:h}=s.viewport;
        if(this.canvas.width!==s.canvas.width || this.canvas.height!==s.canvas.height){
            this.canvas.width=s.canvas.width;this.canvas.height=s.canvas.height;
        }
        gl.viewport(0,0,this.canvas.width,this.canvas.height);gl.clearColor(0,0,0,0);
        gl.depthMask(true);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);gl.useProgram(this.program);
        gl.enable(gl.BLEND);gl.blendFunc(gl.ONE,gl.ONE_MINUS_SRC_ALPHA);
        gl.uniform2f(u.viewport,w,h);gl.uniform2f(u.offset,s.camera.x,s.camera.y);
        const burst=s.blasts.findLast(b=>b.hit && b.age<230);
        gl.uniform3f(u.flash,burst?.x || 0,burst?.y || 0,burst?1-burst.age/230:0);
        const m=s.viewMatrix();gl.uniform4f(u.axes,m.a,m.c,m.b,m.d);
        gl.uniform1f(u.zoom,s.camera.scale);gl.uniform1f(u.pitch,s.orbitPitch);gl.uniform1f(u.focal,s.focal());
    }
    boardSurface(canvas,b,pad,span,stamp){
        const gl=this.gl;
        let item=this.boards.get(b.id);
        if(!item){
            item={texture:gl.createTexture(),stamp:null};this.boards.set(b.id,item);
            gl.bindTexture(gl.TEXTURE_2D,item.texture);
            for(const wrap of [gl.TEXTURE_WRAP_S,gl.TEXTURE_WRAP_T])gl.texParameteri(gl.TEXTURE_2D,wrap,gl.CLAMP_TO_EDGE);
        }
        this.surface(canvas,b.x-pad,b.y-pad,span,span,true,item.texture,item.stamp!==stamp);
        item.stamp=stamp;
    }
    surface(canvas,x,y,w,h,mipmap=false,texture=this.texture,upload=true){
        const gl=this.gl,u=this.u,a=this.a;
        gl.disable(gl.DEPTH_TEST);gl.disableVertexAttribArray(a.normal);gl.disableVertexAttribArray(a.color);
        gl.bindBuffer(gl.ARRAY_BUFFER,this.quad);gl.enableVertexAttribArray(a.position);
        gl.vertexAttribPointer(a.position,2,gl.FLOAT,false,0,0);
        gl.bindTexture(gl.TEXTURE_2D,texture);
        if(upload){
        gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,canvas);
        gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,mipmap?gl.LINEAR_MIPMAP_LINEAR:gl.LINEAR);
        if(mipmap)gl.generateMipmap(gl.TEXTURE_2D);
        }
        gl.uniform2f(u.origin,x,y);gl.uniform2f(u.extent,w,h);gl.uniform1f(u.layer,1);
        gl.drawArrays(gl.TRIANGLE_STRIP,0,4);
    }
    ship(mesh,x,y,horizontal,motion,alpha){
        const gl=this.gl,u=this.u;
        let buffer=this.meshes.get(mesh);
        if(!buffer){
            buffer=gl.createBuffer();this.meshes.set(mesh,buffer);
            gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,mesh.vertices,gl.STATIC_DRAW);
        }else gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
        for(const [i,name] of ['position','normal','color'].entries()){
            const a=this.a[name];gl.enableVertexAttribArray(a);gl.vertexAttribPointer(a,3,gl.FLOAT,false,36,i*12);
        }
        gl.enable(gl.DEPTH_TEST);gl.uniform1f(u.layer,0);gl.uniform1f(u.opacity,alpha);
        gl.uniform2f(u.origin,x+motion.sway,y);gl.uniform2f(u.heading,horizontal?0:1,horizontal?-1:0);
        gl.uniform1f(u.roll,motion.roll);gl.uniform1f(u.heave,motion.heave*.6);
        gl.drawArrays(gl.TRIANGLES,0,mesh.vertices.length/9);
    }
    dispose(){this.gl.getExtension('WEBGL_lose_context')?.loseContext();}
};
