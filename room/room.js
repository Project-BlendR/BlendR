"use strict";
const $=id=>document.getElementById(id), canvas=$("world");
let state=null,revision=null,busy=false,session=null,ref=null,arranging=false,drag=null,looking=false,suppressClick=false,polling=false,syncFailed=false,flat=false,touch=null,gamepadEnabled=false,gamepadPrevious=null,mutationEpoch=0;
const roles=["terminal","python","web"], titles=["TERMINAL","PYTHON","LOCAL WEB"], subtitles=["SELECT TO INCREMENT","SELECT TO COMPUTE","SELECT TO PUBLISH"];
function show(s){state=s;applyLayout(s.layout);for(const k of roles)$(k+"-value").textContent=s[k];$("scene").textContent=s.scene.toUpperCase();$("status").textContent=Object.values(s.running).every(Boolean)?"3 / 3 APPLICATIONS RUNNING":"RUNTIME DEGRADED";if(renderer)renderer.update();}
function accept(observation){if(observation.protocol!=="blendr.access/1"||!observation.state||typeof observation.revision!=="string")throw Error("Unsupported access protocol");revision=observation.revision;show(observation.state);$("sync").textContent="Synchronized";syncFailed=false;}
async function refresh(){if(polling||busy||drag||arranging)return false;polling=true;const epoch=mutationEpoch;try{const r=await fetch("/api/session",{cache:"no-store",signal:AbortSignal.timeout?AbortSignal.timeout(10000):undefined});if(!r.ok)throw Error("Runtime unavailable");const v=await r.json();if(epoch===mutationEpoch&&!busy&&!drag&&!arranging){if(v.revision!==revision)accept(v);else{$("sync").textContent="Synchronized";syncFailed=false;}}return true}catch(e){if(epoch===mutationEpoch){syncFailed=true;$("sync").textContent="Disconnected · refresh manually"}return false}finally{polling=false}}
async function request(body){
 if(busy||!revision||syncFailed){$("feedback").textContent="Refresh or wait for the current observation; action not sent.";return false}busy=true;mutationEpoch++;$("feedback").textContent="Working…";
 try{const response=await fetch("/api/action",{method:"POST",headers:{"Content-Type":"application/json","X-BlendR-Local":"1","X-BlendR-Revision":revision},body:JSON.stringify(body)});const data=await response.json();if(!response.ok){if(response.status===409){syncFailed=true;$("sync").textContent="World changed · refresh before resubmitting"}throw Error(data.error)}accept(data);$("feedback").textContent="Verified runtime response.";return true;}
 catch(e){syncFailed=true;$("sync").textContent="Action outcome requires refresh";$("feedback").textContent=e.message+" — no automatic retry.";return false;}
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
let pos=[0,0,0],yaw=0,pitch=0,lastFrame=0;const keysDown=new Set();
function axes(){return {r:[Math.cos(yaw),0,-Math.sin(yaw)],u:[Math.sin(yaw)*Math.sin(pitch),Math.cos(pitch),Math.cos(yaw)*Math.sin(pitch)],f:[-Math.sin(yaw)*Math.cos(pitch),Math.sin(pitch),-Math.cos(yaw)*Math.cos(pitch)]}}
function view(){const {r,u,f}=axes(),b=scale(f,-1);return new Float32Array([r[0],u[0],b[0],0,r[1],u[1],b[1],0,r[2],u[2],b[2],0,-dot(r,pos),-dot(u,pos),-dot(b,pos),1])}
const panels=roles.map((role,i)=>({role,x:(i-1)*1.8,y:0,z:-3,w:1.65,h:.93,scale:1}));
function applyLayout(layout){if(!layout)return;for(const q of panels){const v=layout[q.role];if(v){q.x=v.x;q.y=v.y;q.scale=v.scale;q.w=1.65*v.scale;q.h=.93*v.scale}}}
function panelLayout(q){return {x:q.x,y:q.y,scale:q.scale}}
function clamp(v,a,b){return Math.max(a,Math.min(b,v))}
async function commitPanel(q){if(!await request({action:"layout",role:q.role,layout:panelLayout(q)}))applyLayout(state?.layout)}
function screenRay(e){const box=canvas.getBoundingClientRect(),x=(2*(e.clientX-box.left)/box.width-1)*box.width/box.height,y=1-2*(e.clientY-box.top)/box.height;const {r,u,f}=axes();return add(f,add(scale(r,x),scale(u,y)))}
function pointOnPanels(ray){if(Math.abs(ray[2])<.00001)return null;const t=(-3-pos[2])/ray[2];return t>0?add(pos,scale(ray,t)):null}
function centerRole(){return hit(pos,axes().f)}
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
 function desktop(now){if(session)return;if(flat||document.hidden){lastFrame=0;requestAnimationFrame(desktop);return}const dt=lastFrame?Math.min((now-lastFrame)/1000,.05):0;lastFrame=now;advanceDesktop(dt);const w=Math.max(1,Math.floor(canvas.clientWidth*Math.min(devicePixelRatio,2))),h=Math.max(1,Math.floor(canvas.clientHeight*Math.min(devicePixelRatio,2)));if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h}gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.viewport(0,0,w,h);draw(perspective(Math.PI/2,w/h,.05,50),view());canvas.dataset.rendered="true";requestAnimationFrame(desktop)}
 requestAnimationFrame(desktop);
 return {gl,update,draw,desktop};
}
let renderer=null;
try{renderer=createRenderer()}catch(e){$("feedback").textContent="3D rendering unavailable; application controls still work.";}
const moveKeys=new Set(["w","a","s","d","q","e","shift","arrowleft","arrowright","arrowup","arrowdown"]);
function resetView(){pos=[0,0,0];yaw=0;pitch=0;keysDown.clear()}
function rotate(dx,dy){yaw+=dx;pitch=clamp(pitch+dy,-1.2,1.2)}
function advanceDesktop(dt){
 if(!dt||session)return;
 const gp=readGamepad(dt);
 const {r,f}=axes(),speed=(keysDown.has("shift")?4:1.8)*dt;
 const forward=[f[0],0,f[2]],norm=Math.hypot(forward[0],forward[2])||1;
 let movement=[0,0,0];
 if(keysDown.has("w"))movement=add(movement,scale(forward,1/norm));
 if(keysDown.has("s"))movement=add(movement,scale(forward,-1/norm));
 if(keysDown.has("a"))movement=add(movement,scale(r,-1));
 if(keysDown.has("d"))movement=add(movement,r);
 if(keysDown.has("q"))movement[1]-=1;if(keysDown.has("e"))movement[1]+=1;
 if(gp){movement=add(movement,add(scale(r,gp[0]),scale(forward,-gp[1]/norm)))}
 const length=Math.hypot(...movement);if(length)pos=add(pos,scale(movement,speed/Math.max(1,length)));
 pos=[clamp(pos[0],-5,5),clamp(pos[1],-.7,1.2),clamp(pos[2],-2.1,3.5)];
 rotate((Number(keysDown.has("arrowleft"))-Number(keysDown.has("arrowright")))*dt*1.5,(Number(keysDown.has("arrowup"))-Number(keysDown.has("arrowdown")))*dt*1.5);
 canvas.dataset.pose=JSON.stringify({pos,yaw,pitch});
 canvas.dataset.target=centerRole()||"";
}
canvas.addEventListener("keydown",e=>{const k=e.key.toLowerCase();if(moveKeys.has(k)){keysDown.add(k);e.preventDefault()}else if(k==="enter"&&!e.repeat){const role=centerRole();if(role&&!arranging)trigger(role);e.preventDefault()}else if(k==="escape"){keysDown.clear();if(document.pointerLockElement===canvas)document.exitPointerLock();}});
window.addEventListener("keyup",e=>keysDown.delete(e.key.toLowerCase()));
window.addEventListener("blur",()=>{keysDown.clear();touch=null;gamepadPrevious=null;looking=false;drag=null;applyLayout(state?.layout)});
canvas.addEventListener("blur",()=>keysDown.clear());
document.addEventListener("pointerlockchange",()=>{const locked=document.pointerLockElement===canvas;document.body.classList.toggle("captured",locked);$("capture").textContent=locked?"Release mouse":"Mouse look";keysDown.clear()});
$("capture").onclick=async()=>{if(!renderer)return;if(document.pointerLockElement===canvas){document.exitPointerLock();return}try{if(arranging)setArrange(false);canvas.focus();await canvas.requestPointerLock()}catch(e){$("feedback").textContent="Mouse capture unavailable; right-drag and arrow keys still work."}};
document.addEventListener("pointerlockerror",()=>{$("feedback").textContent="Mouse capture unavailable; use right-drag or arrow keys."});
canvas.addEventListener("contextmenu",e=>e.preventDefault());
canvas.addEventListener("pointerdown",e=>{
 if(session)return;canvas.focus();suppressClick=false;
 if(e.pointerType==="touch"&&!arranging){touch={id:e.pointerId,x:e.clientX,y:e.clientY,moved:false};canvas.setPointerCapture(e.pointerId);return}
 if(e.button===2&&document.pointerLockElement!==canvas){looking=true;canvas.setPointerCapture(e.pointerId);e.preventDefault();return}
 if(e.button===0&&arranging&&!busy){const ray=screenRay(e),role=hit(pos,ray),point=pointOnPanels(ray),q=panels.find(p=>p.role===role);if(q&&point){drag={q,dx:q.x-point[0],dy:q.y-point[1]};canvas.setPointerCapture(e.pointerId);e.preventDefault()}}
});
canvas.addEventListener("pointermove",e=>{
 if(session)return;
 if(touch&&touch.id===e.pointerId){const dx=e.clientX-touch.x,dy=e.clientY-touch.y;if(Math.abs(dx)+Math.abs(dy)>2)touch.moved=true;rotate(-dx*.003,-dy*.003);touch.x=e.clientX;touch.y=e.clientY;return}
 if(document.pointerLockElement===canvas||looking){rotate(-e.movementX*.0025,-e.movementY*.0025);return}
 if(drag){const point=pointOnPanels(screenRay(e));if(point){drag.q.x=clamp(point[0]+drag.dx,-3,3);drag.q.y=clamp(point[1]+drag.dy,-1,1.5)}}
});
canvas.addEventListener("pointerup",e=>{if(touch&&touch.id===e.pointerId){if(!touch.moved){const role=hit(pos,screenRay(e));if(role)trigger(role)}touch=null;suppressClick=true}if(looking){looking=false;suppressClick=true}if(drag){const q=drag.q;drag=null;suppressClick=true;commitPanel(q)}if(canvas.hasPointerCapture(e.pointerId))canvas.releasePointerCapture(e.pointerId)});
canvas.addEventListener("pointercancel",()=>{touch=null;looking=false;drag=null;suppressClick=true;applyLayout(state?.layout)});
canvas.addEventListener("click",e=>{if(session||arranging||suppressClick){suppressClick=false;return}const role=document.pointerLockElement===canvas?centerRole():hit(pos,screenRay(e));if(role)trigger(role)});
canvas.addEventListener("wheel",e=>{if(!arranging||busy||drag)return;const role=hit(pos,screenRay(e)),q=panels.find(p=>p.role===role);if(!q)return;e.preventDefault();q.scale=clamp(q.scale+(e.deltaY<0?.1:-.1),.65,1.4);q.w=1.65*q.scale;q.h=.93*q.scale;commitPanel(q)},{passive:false});
function setArrange(on){arranging=on;document.body.classList.toggle("arranging",on);$("edit-layout").setAttribute("aria-pressed",String(on));$("hint").textContent=on?"Arrange mode · drag panels · scroll to resize · changes saved to room":"WASD · arrows · click a panel · right-drag to look · VR: point and select";if(on&&document.pointerLockElement===canvas)document.exitPointerLock()}
$("edit-layout").onclick=()=>setArrange(!arranging);
$("reset-layout").onclick=()=>{if(!busy)request({action:"reset-layout"})};
$("reset-view").onclick=()=>{resetView();canvas.focus()};
$("desktop").onclick=()=>{const on=document.body.classList.toggle("desktop-mode");$("desktop").textContent=on?"Exit desktop":"Enter desktop";if(on){window.scrollTo(0,0);canvas.focus()}else if(document.pointerLockElement===canvas)document.exitPointerLock()};
$("fullscreen").onclick=async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await canvas.closest(".viewport").requestFullscreen()}catch(e){$("feedback").textContent="Fullscreen unavailable; desktop mode remains usable."}};
document.addEventListener("fullscreenchange",()=>{$("fullscreen").textContent=document.fullscreenElement?"Exit fullscreen":"Fullscreen"});
$("workspace").onclick=async()=>{if(document.pointerLockElement===canvas)document.exitPointerLock();if(document.fullscreenElement)await document.exitFullscreen();$("controls").scrollIntoView({block:"start"});$("prompt").focus()};
async function startXR(){
 if(!renderer||session)return;
 if(document.pointerLockElement===canvas)document.exitPointerLock();setArrange(false);keysDown.clear();
 let active=null;
 try{
  active=await navigator.xr.requestSession("immersive-vr");
  session=active;await renderer.gl.makeXRCompatible();
  const layer=new XRWebGLLayer(session,renderer.gl);session.updateRenderState({baseLayer:layer});ref=await session.requestReferenceSpace("local");
  session.addEventListener("end",()=>{session=null;ref=null;lastFrame=0;$("xr").textContent="Enter VR";requestAnimationFrame(renderer.desktop)},{once:true});
  session.addEventListener("select",e=>{const pose=e.frame.getPose(e.inputSource.targetRaySpace,ref);if(pose){const m=pose.transform.matrix;const role=hit([m[12],m[13],m[14]],[-m[8],-m[9],-m[10]]);if(role)trigger(role)}});
  const frame=(time,f)=>{if(!session)return;session.requestAnimationFrame(frame);const pose=f.getViewerPose(ref);if(!pose)return;const gl=renderer.gl;gl.bindFramebuffer(gl.FRAMEBUFFER,layer.framebuffer);gl.enable(gl.SCISSOR_TEST);for(const v of pose.views){const vp=layer.getViewport(v);gl.viewport(vp.x,vp.y,vp.width,vp.height);gl.scissor(vp.x,vp.y,vp.width,vp.height);renderer.draw(v.projectionMatrix,v.transform.inverse.matrix)}gl.disable(gl.SCISSOR_TEST)};
  $("xr").textContent="Exit VR";session.requestAnimationFrame(frame);
 }catch(e){if(active){try{await active.end()}catch{}}session=null;ref=null;$("xr").textContent="Enter VR";$("feedback").textContent="VR unavailable: "+e.message;requestAnimationFrame(renderer.desktop)}
}
$("xr").onclick=()=>session?session.end():startXR();
if(navigator.xr&&renderer)navigator.xr.isSessionSupported("immersive-vr").then(ok=>{if(ok){$("xr").disabled=false;$("xr").textContent="Enter VR"}}).catch(()=>{});
function setFlat(on){flat=on||!renderer;document.body.classList.toggle("flat-mode",flat);$("mode").setAttribute("aria-pressed",String(flat));$("mode").textContent=flat?"3D mode":"2D mode";$("mode").disabled=!renderer;keysDown.clear();gamepadPrevious=null;if(flat&&document.pointerLockElement===canvas)document.exitPointerLock();}
$("mode").onclick=()=>setFlat(!flat);
setFlat(!renderer||matchMedia("(prefers-reduced-motion: reduce)").matches);
canvas.addEventListener("webglcontextlost",e=>{e.preventDefault();renderer=null;setFlat(true);$("feedback").textContent="Graphics context lost; 2D access remains available. Reload explicitly for 3D."});
for(const button of document.querySelectorAll("[data-move]")){
 const key=button.dataset.move;
 button.addEventListener("pointerdown",e=>{button.setPointerCapture(e.pointerId);keysDown.add(key);e.preventDefault()});
 for(const type of ["pointerup","pointercancel","lostpointercapture"])button.addEventListener(type,()=>keysDown.delete(key));
}
$("touch-select").onclick=()=>{const role=centerRole();if(role&&!arranging)trigger(role)};
function readGamepad(dt){
 if(!gamepadEnabled||flat||document.hidden||!document.hasFocus())return null;
 let gp;try{gp=Array.from(navigator.getGamepads?.()||[]).find(x=>x&&x.connected&&x.mapping==="standard")}catch{return null}
 if(!gp){gamepadPrevious=null;return null}
 const pressed=[Boolean(gp.buttons[0]?.pressed),Boolean(gp.buttons[1]?.pressed)];
 if(gamepadPrevious&&gamepadPrevious.index===gp.index){
  if(pressed[0]&&!gamepadPrevious.pressed[0]&&!arranging){const role=centerRole();if(role)trigger(role)}
  if(pressed[1]&&!gamepadPrevious.pressed[1])resetView()
 }
 gamepadPrevious={index:gp.index,pressed};
 const axis=i=>{const v=Number(gp.axes[i])||0;return Math.abs(v)<.18?0:clamp(v,-1,1)};
 rotate(-axis(2)*dt*1.8,-axis(3)*dt*1.8);
 return [axis(0),axis(1)]
}
$("gamepad").disabled=typeof navigator.getGamepads!=="function";
$("gamepad").onclick=()=>{gamepadEnabled=!gamepadEnabled;gamepadPrevious=null;$("gamepad").textContent=gamepadEnabled?"Gamepad on":"Gamepad off";$("gamepad").setAttribute("aria-pressed",String(gamepadEnabled));if(gamepadEnabled)canvas.focus()};
$("capabilities").textContent=[renderer?"WebGL":"2D only",matchMedia("(pointer: coarse)").matches?"touch":"pointer",navigator.xr?"XR API":"no XR API",typeof navigator.getGamepads==="function"?"gamepad API":"no gamepad API"].join(" · ");
$("refresh").onclick=()=>{if(arranging)setArrange(false);refresh()};
document.addEventListener("visibilitychange",()=>{keysDown.clear();touch=null;gamepadPrevious=null;if(!document.hidden&&!syncFailed)refresh()});
window.addEventListener("online",()=>{$("sync").textContent="Network returned · refresh manually";syncFailed=true});
window.addEventListener("offline",()=>{syncFailed=true;$("sync").textContent="Offline · changes not queued"});
refresh();
setInterval(()=>{if(!document.hidden&&!syncFailed&&!arranging&&!drag&&!busy)refresh()},5000);
