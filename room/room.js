"use strict";
const $=id=>document.getElementById(id), canvas=$("world");
let state=null,busy=false,session=null,ref=null;
const roles=["terminal","python","web"], titles=["TERMINAL","PYTHON","LOCAL WEB"], subtitles=["SELECT TO INCREMENT","SELECT TO COMPUTE","SELECT TO PUBLISH"];
function show(s){state=s;for(const k of roles)$(k+"-value").textContent=s[k];$("scene").textContent=s.scene.toUpperCase();$("status").textContent=Object.values(s.running).every(Boolean)?"3 / 3 APPLICATIONS RUNNING":"RUNTIME DEGRADED";if(renderer)renderer.update();}
async function request(body){
 if(busy)return;busy=true;$("feedback").textContent="Working…";
 try{const response=await fetch("/api/action",{method:"POST",headers:{"Content-Type":"application/json","X-BlendR-Local":"1"},body:JSON.stringify(body)});const data=await response.json();if(!response.ok)throw Error(data.error);show(data);$("feedback").textContent="Verified runtime response.";}
 catch(e){$("feedback").textContent=e.message+" — no automatic retry.";}
 finally{busy=false;}
}
function trigger(role){if(role==="terminal")request({action:"terminal"});if(role==="python")request({action:"python",n:Number($("n").value)});if(role==="web")request({action:"web",note:$("note").value});}
$("terminal").onclick=()=>trigger("terminal");
for(const k of ["python","web"])$(k).onsubmit=e=>{e.preventDefault();trigger(k)};
$("intent").onsubmit=e=>{e.preventDefault();request({action:"intent",text:$("prompt").value})};
const mul=(a,b)=>{const o=new Float32Array(16);for(let c=0;c<4;c++)for(let r=0;r<4;r++)for(let i=0;i<4;i++)o[c*4+r]+=a[i*4+r]*b[c*4+i];return o};
function perspective(f,aspect,near,far){const t=1/Math.tan(f/2);return new Float32Array([t/aspect,0,0,0,0,t,0,0,0,0,(far+near)/(near-far),-1,0,0,2*far*near/(near-far),0])}
const dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0);
const add=(a,b)=>a.map((x,i)=>x+b[i]), scale=(a,s)=>a.map(x=>x*s);
let pos=[0,0,0],yaw=0,pitch=0;
function axes(){return {r:[Math.cos(yaw),0,-Math.sin(yaw)],u:[Math.sin(yaw)*Math.sin(pitch),Math.cos(pitch),Math.cos(yaw)*Math.sin(pitch)],f:[-Math.sin(yaw)*Math.cos(pitch),Math.sin(pitch),-Math.cos(yaw)*Math.cos(pitch)]}}
function view(){const {r,u,f}=axes(),b=scale(f,-1);return new Float32Array([r[0],u[0],b[0],0,r[1],u[1],b[1],0,r[2],u[2],b[2],0,-dot(r,pos),-dot(u,pos),-dot(b,pos),1])}
const panels=roles.map((role,i)=>({role,x:(i-1)*1.8,y:0,z:-3,w:1.65,h:.93}));
function hit(origin,dir){if(Math.abs(dir[2])<.00001)return null;const t=(-3-origin[2])/dir[2];if(t<=0)return null;const p=add(origin,scale(dir,t));return panels.find(q=>Math.abs(p[0]-q.x)<=q.w/2&&Math.abs(p[1]-q.y)<=q.h/2)?.role||null}
function createRenderer(){
 const gl=canvas.getContext("webgl",{antialias:true,xrCompatible:true});if(!gl)throw Error("WebGL unavailable");
 const shader=(type,source)=>{const s=gl.createShader(type);gl.shaderSource(s,source);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));return s};
 const program=gl.createProgram();gl.attachShader(program,shader(gl.VERTEX_SHADER,"attribute vec3 a; attribute vec2 uv; uniform mat4 m; varying vec2 v; void main(){v=uv;gl_Position=m*vec4(a,1.0);}"));gl.attachShader(program,shader(gl.FRAGMENT_SHADER,"precision mediump float; varying vec2 v; uniform sampler2D tex; uniform vec4 tint; void main(){gl_FragColor=texture2D(tex,v)*tint;}"));gl.linkProgram(program);if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));gl.useProgram(program);
 const a=gl.getAttribLocation(program,"a"),uv=gl.getAttribLocation(program,"uv"),m=gl.getUniformLocation(program,"m"),tint=gl.getUniformLocation(program,"tint"),buffer=gl.createBuffer();
 gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.enableVertexAttribArray(a);gl.enableVertexAttribArray(uv);gl.vertexAttribPointer(a,3,gl.FLOAT,false,20,0);gl.vertexAttribPointer(uv,2,gl.FLOAT,false,20,12);gl.enable(gl.DEPTH_TEST);
 function texture(){const t=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,t);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);return t}
 const white=texture();gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,1,1,0,gl.RGBA,gl.UNSIGNED_BYTE,new Uint8Array([255,255,255,255]));
 const textures=panels.map(()=>texture()),surface=document.createElement("canvas");surface.width=512;surface.height=256;const ctx=surface.getContext("2d");
 function update(){for(let i=0;i<panels.length;i++){ctx.fillStyle="#10242c";ctx.fillRect(0,0,512,256);ctx.strokeStyle="#83f4d5";ctx.lineWidth=4;ctx.strokeRect(2,2,508,252);ctx.fillStyle="#83f4d5";ctx.font="bold 28px monospace";ctx.fillText(titles[i],24,42);ctx.fillStyle="#edf5f5";ctx.font="32px monospace";const value=String(state?.[roles[i]]??"CONNECTING");for(let j=0;j<Math.min(value.length,88);j+=22)ctx.fillText(value.slice(j,j+22),24,91+Math.floor(j/22)*34);ctx.font="18px monospace";ctx.fillStyle="#ffc779";ctx.fillText(subtitles[i],24,235);gl.bindTexture(gl.TEXTURE_2D,textures[i]);gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,true);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,surface)}}
 function quad(p0,p1,p2,p3,color,tex=white){const vs=[...p0,0,0,...p1,1,0,...p2,1,1,...p0,0,0,...p2,1,1,...p3,0,1];gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(vs),gl.STREAM_DRAW);gl.bindTexture(gl.TEXTURE_2D,tex);gl.uniform4fv(tint,color);gl.drawArrays(gl.TRIANGLES,0,6)}
 function rect(x,y,z,w,h,color,tex){quad([x-w/2,y-h/2,z],[x+w/2,y-h/2,z],[x+w/2,y+h/2,z],[x-w/2,y+h/2,z],color,tex)}
 const palettes={orbital:[[.025,.05,.09,1],[.08,.13,.19,1],[.18,.38,.43,1]],forest:[[.025,.09,.07,1],[.07,.16,.12,1],[.2,.44,.28,1]],ocean:[[.015,.08,.16,1],[.04,.13,.2,1],[.12,.4,.55,1]],laboratory:[[.06,.07,.1,1],[.13,.16,.2,1],[.3,.4,.48,1]]};
 function draw(proj,viewMatrix){
   const theme=state?.scene||"orbital",p=palettes[theme]||palettes.orbital;gl.clearColor(...p[0]);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);gl.uniformMatrix4fv(m,false,mul(proj,viewMatrix));
   quad([-12,-1.55,5],[12,-1.55,5],[12,-1.55,-18],[-12,-1.55,-18],p[1]);
   for(let i=-12;i<=12;i++)quad([i-.012,-1.54,5],[i+.012,-1.54,5],[i+.012,-1.54,-18],[i-.012,-1.54,-18],p[2]);
   for(let i=-18;i<=5;i++)quad([-12,-1.53,i-.012],[12,-1.53,i-.012],[12,-1.53,i+.012],[-12,-1.53,i+.012],p[2]);
   for(let i=0;i<48;i++){const x=((i*73)%191-95)/8,y=((i*37)%83)/13-.8,z=-10-(i%4);const size=.025+(i%5)*.013;rect(x,y,z,size,theme==="forest"?1.5:size,p[2]);if(theme==="forest")rect(x,y+.7,z,.55,.65,p[1]);}
   rect(0,1.65,-8,11,.06,p[2]);rect(0,-.9,-4,6,.09,p[2]);
   panels.forEach((q,i)=>{rect(q.x,q.y,q.z+.001,q.w,q.h,[1,1,1,1],textures[i]);rect(q.x,-.85,q.z-.02,.08,.7,p[2])});
 }
 update();
 function desktop(){if(session)return;const w=Math.max(1,Math.floor(canvas.clientWidth*Math.min(devicePixelRatio,2))),h=Math.max(1,Math.floor(canvas.clientHeight*Math.min(devicePixelRatio,2)));if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h}gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.viewport(0,0,w,h);draw(perspective(Math.PI/2,w/h,.05,50),view());canvas.dataset.rendered="true";requestAnimationFrame(desktop)}
 requestAnimationFrame(desktop);
 return {gl,update,draw,desktop};
}
let renderer=null;
try{renderer=createRenderer()}catch(e){$("feedback").textContent="3D rendering unavailable; application controls still work.";}
canvas.addEventListener("keydown",e=>{const {r,f}=axes();let moved=true;switch(e.key.toLowerCase()){case "w":pos=add(pos,scale(f,.15));break;case "s":pos=add(pos,scale(f,-.15));break;case "a":pos=add(pos,scale(r,-.15));break;case "d":pos=add(pos,scale(r,.15));break;case "arrowleft":yaw+=.09;break;case "arrowright":yaw-=.09;break;case "arrowup":pitch=Math.min(1.2,pitch+.09);break;case "arrowdown":pitch=Math.max(-1.2,pitch-.09);break;default:moved=false}if(moved){pos=pos.map((v,i)=>Math.max(i===1?-.4:-1.3,Math.min(i===2?1.6:i===1?.4:1.3,v)));e.preventDefault()}});
canvas.addEventListener("click",e=>{const box=canvas.getBoundingClientRect(),x=(2*(e.clientX-box.left)/box.width-1)*box.width/box.height,y=1-2*(e.clientY-box.top)/box.height;const {r,u,f}=axes();const role=hit(pos,add(f,add(scale(r,x),scale(u,y))));if(role)trigger(role)});
async function startXR(){
 if(!renderer||session)return;
 let active=null;
 try{
  active=await navigator.xr.requestSession("immersive-vr");
  session=active;await renderer.gl.makeXRCompatible();
  const layer=new XRWebGLLayer(session,renderer.gl);session.updateRenderState({baseLayer:layer});ref=await session.requestReferenceSpace("local");
  session.addEventListener("end",()=>{session=null;ref=null;$("xr").textContent="Enter VR";requestAnimationFrame(renderer.desktop)},{once:true});
  session.addEventListener("select",e=>{const pose=e.frame.getPose(e.inputSource.targetRaySpace,ref);if(pose){const m=pose.transform.matrix;const role=hit([m[12],m[13],m[14]],[-m[8],-m[9],-m[10]]);if(role)trigger(role)}});
  const frame=(time,f)=>{if(!session)return;session.requestAnimationFrame(frame);const pose=f.getViewerPose(ref);if(!pose)return;const gl=renderer.gl;gl.bindFramebuffer(gl.FRAMEBUFFER,layer.framebuffer);gl.enable(gl.SCISSOR_TEST);for(const v of pose.views){const vp=layer.getViewport(v);gl.viewport(vp.x,vp.y,vp.width,vp.height);gl.scissor(vp.x,vp.y,vp.width,vp.height);renderer.draw(v.projectionMatrix,v.transform.inverse.matrix)}gl.disable(gl.SCISSOR_TEST)};
  $("xr").textContent="Exit VR";session.requestAnimationFrame(frame);
 }catch(e){if(active){try{await active.end()}catch{}}session=null;ref=null;$("xr").textContent="Enter VR";$("feedback").textContent="VR unavailable: "+e.message;requestAnimationFrame(renderer.desktop)}
}
$("xr").onclick=()=>session?session.end():startXR();
if(navigator.xr&&renderer)navigator.xr.isSessionSupported("immersive-vr").then(ok=>{if(ok){$("xr").disabled=false;$("xr").textContent="Enter VR"}}).catch(()=>{});
fetch("/api/state",{cache:"no-store"}).then(async r=>{if(!r.ok)throw Error("Local runtime unavailable");show(await r.json())}).catch(e=>$("status").textContent=e.message);
