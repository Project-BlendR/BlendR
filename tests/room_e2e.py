"""End-to-end fixed application + actual Chromium + process restart checks."""
import json
import base64
import secrets
import ssl
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from urllib.parse import urlencode
from html.parser import HTMLParser

class LiteFields(HTMLParser):
    def __init__(self): super().__init__(); self.fields={}
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='input' and a.get('name') in ('csrf','revision'): self.fields[a['name']]=a.get('value')

def http(url,body=None,headers=None,context=None):
    data=None if body is None else json.dumps(body).encode()
    h={} if headers is None else dict(headers)
    if data is not None: h["Content-Type"]="application/json"
    with urllib.request.urlopen(urllib.request.Request(url,data=data,headers=h),timeout=10,context=context) as r:
        return json.load(r)
def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1",0));return s.getsockname()[1]
def wait(fn,limit=25):
    deadline=time.monotonic()+limit
    last=None
    while time.monotonic()<deadline:
        try:
            v=fn()
            if v: return v
        except (urllib.error.URLError,ConnectionError,TimeoutError) as e: last=e
        time.sleep(.2)
    raise RuntimeError("readiness/observation deadline: "+str(last))
def stop(p):
    if p and p.poll() is None:
        p.send_signal(signal.SIGINT)
        try:p.wait(timeout=20)
        except subprocess.TimeoutExpired:p.kill();p.wait()
def check(ok,name):
    if not ok: raise AssertionError(name)
    print("ROOM_CHECK",name,flush=True)
def main():
    if os.environ.get("GITHUB_REPOSITORY")!="Project-BlendR/BlendR" or os.environ.get("GITHUB_RUN_ATTEMPT")!="1":
        raise RuntimeError("integration test restricted to initial project hosted run")
    driver=shutil.which("chromedriver")
    if not driver and os.environ.get("CHROMEWEBDRIVER"):
        driver=str(Path(os.environ["CHROMEWEBDRIVER"])/"chromedriver")
    if not driver: raise RuntimeError("ChromeDriver unavailable")
    p=port();dp=port();base=f"http://127.0.0.1:{p}";wd=f"http://127.0.0.1:{dp}"
    with tempfile.TemporaryDirectory(prefix="blendr-room-") as tmp:
        path=Path(tmp)/"state"; app=None; chrome=None; sid=None
        log=(Path(tmp)/"runtime.log").open("w+"); driverlog=(Path(tmp)/"driver.log").open("w+")
        def launch(pull,extra=()):
            entry="blendr_core.launch" if not pull and not extra else "blendr_core.room"
            args=[sys.executable,"-m",entry,"--state",str(path),"--port",str(p)]
            if entry=="blendr_core.launch":args.extend(["--offline","--no-browser"])
            if pull:args.append("--pull-images")
            args.extend(extra)
            return subprocess.Popen(args,stdout=log,stderr=log)
        def ready():
            if app.poll() is not None: raise RuntimeError("runtime exited")
            return http(base+"/api/state")
        def send(body,origin=base):return http(base+"/api/action",body,{"Origin":origin,"X-BlendR-Local":"1","X-BlendR-Revision":http(base+"/api/session")["revision"]})
        def execute(script):
            return http(wd+"/session/"+sid+"/execute/sync",{"script":script,"args":[]})["value"]
        try:
            app=launch(True);start=wait(ready,90)
            check(all(start["running"].values()) and len(start["running"])==3,"concurrent three containers")
            check(start["terminal"]=="0" and start["python"]=="0" and start["web"]=="First contact","initial application state")
            try:send({"action":"terminal"},"https://example.invalid")
            except urllib.error.HTTPError as e:check(e.code==403,"cross-origin denied")
            else:raise AssertionError("cross origin accepted")
            try:send({"action":"shell","command":"id"})
            except urllib.error.HTTPError as e:check(e.code==400,"arbitrary shell denied")
            else:raise AssertionError("arbitrary shell accepted")
            try:http(base+"/api/action",{"action":"terminal"},{"Origin":base,"X-BlendR-Local":"1"})
            except urllib.error.HTTPError as e:check(e.code==428,"unversioned mutation rejected")
            else:raise AssertionError("unversioned mutation accepted")
            chrome=subprocess.Popen([driver,"--port="+str(dp),"--allowed-ips=127.0.0.1"],stdout=driverlog,stderr=driverlog)
            wait(lambda:http(wd+"/status")["value"]["ready"])
            s=http(wd+"/session",{"capabilities":{"alwaysMatch":{"browserName":"chrome","goog:chromeOptions":{"args":["--headless","--window-size=1280,900","--use-angle=swiftshader","--enable-unsafe-swiftshader","--disable-dev-shm-usage","--disable-background-networking","--no-first-run"]}}}})
            sid=s["value"]["sessionId"]
            # Application-boundary simulation only: the real browser renders WebGL,
            # while the injected test double supplies XR frames and controller rays.
            # This is NOT a physical headset or native WebXR runtime test.
            mock_source=r"""
(() => {
 const I=()=>new Float32Array([1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1]);
 const projection=new Float32Array([.85,0,0,0,0,1,0,0,0,0,-1.004,-1,0,0,-.2,0]);
 const counters={frames:0,eyes:0,selects:0};window.__blendrXRTest=counters;
 let current;
 class TestSession extends EventTarget {
   constructor(){super();this.ended=false;}
   updateRenderState(s){this.layer=s.baseLayer;}
   async requestReferenceSpace(){return {};}
   requestAnimationFrame(cb){return window.requestAnimationFrame(t=>{
     if(this.ended)return;counters.frames++;
     cb(t,{getViewerPose:()=>({views:[0,1].map(i=>({eye:i,projectionMatrix:projection,transform:{inverse:{matrix:I()}}}))})});
   });}
   select(){const e=new Event("select");Object.defineProperties(e,{inputSource:{value:{targetRaySpace:{}}},frame:{value:{getPose:()=>({transform:{matrix:I()}})}}});counters.selects++;this.dispatchEvent(e);}
   async end(){this.ended=true;this.dispatchEvent(new Event("end"));}
 }
 Object.defineProperty(navigator,"xr",{configurable:true,value:{isSessionSupported:async m=>m==="immersive-vr",requestSession:async()=>{current=new TestSession();return current;}}});
 window.XRWebGLLayer=class{
   constructor(s,gl){this.gl=gl;this.framebuffer=null;}
   getViewport(v){counters.eyes++;const w=Math.floor(this.gl.drawingBufferWidth/2);return {x:v.eye*w,y:0,width:w,height:this.gl.drawingBufferHeight};}
 };
 WebGLRenderingContext.prototype.makeXRCompatible=async function(){};
 window.__blendrXRSelect=()=>current.select();
})();
"""
            http(wd+"/session/"+sid+"/goog/cdp/execute",
                {"cmd":"Page.addScriptToEvaluateOnNewDocument","params":{"source":mock_source}})
            http(wd+"/session/"+sid+"/url",{"url":base})
            check(wait(lambda:execute("return document.querySelector('#world').dataset.rendered==='true' && document.querySelector('#status').textContent.includes('3 / 3')")),"actual WebGL frame and runtime state")
            execute("document.querySelector('#terminal').click()")
            check(wait(lambda:execute("return document.querySelector('#terminal-value').textContent==='1'")),"terminal UI invokes live shell")
            execute("document.querySelector('#n').value='123';document.querySelector('#python').requestSubmit()")
            check(wait(lambda:execute("return document.querySelector('#python-value').textContent==='7503'")),"Python UI computes real result")
            execute("document.querySelector('#n').value='200';const c=document.querySelector('#world'),r=c.getBoundingClientRect();c.dispatchEvent(new MouseEvent('click',{clientX:r.left+r.width/2,clientY:r.top+r.height/2}))")
            check(wait(lambda:execute("return document.querySelector('#python-value').textContent==='19900'")),"spatial panel selection invokes live computation")
            execute("document.querySelector('#note').value='Persistent from browser';document.querySelector('#web').requestSubmit()")
            check(wait(lambda:execute("return document.querySelector('#web-value').textContent==='Persistent from browser'")),"HTTP UI writes and reads service")
            execute("document.querySelector('#prompt').value='An underwater laboratory';document.querySelector('#intent').requestSubmit()")
            check(wait(lambda:execute("return document.querySelector('#scene').textContent==='OCEAN'")),"natural-language scene switch")
            check(execute("return document.querySelector('#world').getContext('webgl').getError()===0"),"WebGL no reported error")
            check(wait(lambda:execute("return !document.querySelector('#xr').disabled")),"simulated XR availability")
            execute("document.querySelector('#xr').click()")
            check(wait(lambda:execute("return document.querySelector('#xr').textContent==='Exit VR' && window.__blendrXRTest.eyes>=2")),"simulated XR session renders both views")
            execute("document.querySelector('#n').value='321';window.__blendrXRSelect()")
            check(wait(lambda:execute("return document.querySelector('#python-value').textContent==='51360'")),"simulated controller ray invokes real Python workload")
            execute("document.querySelector('#xr').click()")
            check(wait(lambda:execute("return document.querySelector('#xr').textContent==='Enter VR'")),"simulated XR exits to desktop")
            # The device API is simulated; rendering and workload execution are real.
            execute("window.__testPad={index:0,connected:true,mapping:'standard',axes:[0,0,0,0],buttons:[{pressed:false},{pressed:false}]};Object.defineProperty(navigator,'getGamepads',{configurable:true,value:()=>[window.__testPad]});document.querySelector('#gamepad').disabled=false;document.querySelector('#gamepad').click();document.querySelector('#reset-view').click()")
            execute("window.__testPad.axes[1]=-1")
            check(wait(lambda:execute("return JSON.parse(document.querySelector('#world').dataset.pose).pos[2]<-.15")),"simulated gamepad axes move real camera")
            execute("window.__testPad.axes[1]=0;document.querySelector('#reset-view').click();document.querySelector('#n').value='65'")
            wait(lambda:execute("return !!gamepadPrevious && !busy"))
            execute("window.__testPad.buttons[0].pressed=true")
            check(wait(lambda:execute("return document.querySelector('#python-value').textContent==='2080'")),"simulated gamepad selects live application")
            execute("window.__testPad.buttons[0].pressed=false;document.querySelector('#gamepad').click();document.querySelector('#reset-view').click()")
            # First-class desktop input uses the real browser and runtime.
            execute("document.querySelector('#desktop').click();document.querySelector('#world').dispatchEvent(new KeyboardEvent('keydown',{key:'w'}))")
            check(wait(lambda:execute("return document.body.classList.contains('desktop-mode') && JSON.parse(document.querySelector('#world').dataset.pose).pos[2]<-.15")),"desktop continuous keyboard locomotion")
            execute("window.dispatchEvent(new KeyboardEvent('keyup',{key:'w'}));document.querySelector('#reset-view').click()")
            check(wait(lambda:execute("return JSON.parse(document.querySelector('#world').dataset.pose).pos.every(x=>x===0)")),"desktop reset view")
            def mouse(kind,x,y,button="none",buttons=0):
                http(wd+"/session/"+sid+"/goog/cdp/execute",{"cmd":"Input.dispatchMouseEvent","params":
                    {"type":kind,"x":x,"y":y,"button":button,"buttons":buttons,"clickCount":1}})
            center=execute("const r=document.querySelector('#world').getBoundingClientRect();return [r.left+r.width/2,r.top+r.height/2]")
            x,y=center
            mouse("mousePressed",x,y,"right",2)
            mouse("mouseMoved",x+85,y+20,"right",2)
            mouse("mouseReleased",x+85,y+20,"right")
            check(wait(lambda:execute("return Math.abs(JSON.parse(document.querySelector('#world').dataset.pose).yaw)>.05")),"desktop mouse-look drag")
            def click_button(selector):
                bx,by=execute("const r=document.querySelector("+json.dumps(selector)+").getBoundingClientRect();return [r.left+r.width/2,r.top+r.height/2]")
                mouse("mousePressed",bx,by,"left",1);mouse("mouseReleased",bx,by,"left")
            click_button("#capture")
            check(wait(lambda:execute("return document.pointerLockElement===document.querySelector('#world') && document.body.classList.contains('captured') || document.querySelector('#feedback').textContent.includes('Mouse capture unavailable')")),"desktop pointer capture or explicit unsupported fallback")
            if execute("return !!document.pointerLockElement"):
                execute("document.exitPointerLock()")
                check(wait(lambda:execute("return !document.pointerLockElement && !document.body.classList.contains('captured')")),"desktop pointer release")
            else: print("ROOM_LIMIT pointer capture unavailable in hosted browser",flush=True)
            click_button("#fullscreen")
            check(wait(lambda:execute("return !!document.fullscreenElement || document.querySelector('#feedback').textContent.includes('Fullscreen unavailable')")),"desktop fullscreen or explicit unsupported fallback")
            if execute("return !!document.fullscreenElement"):
                execute("document.exitFullscreen()")
                check(wait(lambda:execute("return !document.fullscreenElement")),"desktop fullscreen exit")
            else: print("ROOM_LIMIT fullscreen unavailable in hosted browser",flush=True)
            x,y=execute("const r=document.querySelector('#world').getBoundingClientRect();return [r.left+r.width/2,r.top+r.height/2]")
            execute("document.querySelector('#reset-view').click();document.querySelector('#n').value='50';document.querySelector('#world').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter'}))")
            check(wait(lambda:execute("return document.querySelector('#python-value').textContent==='1225'")),"desktop centered keyboard selection invokes computation")
            execute("document.querySelector('#edit-layout').click()")
            mouse("mousePressed",x,y,"left",1)
            mouse("mouseMoved",x+65,y-25,"left",1)
            mouse("mouseReleased",x+65,y-25,"left")
            check(wait(lambda:abs(http(base+"/api/state")["layout"]["python"]["x"])>.2),"desktop drag persists panel position")
            wait(lambda:execute("return !busy"))
            execute("const c=document.querySelector('#world'),r=c.getBoundingClientRect();c.dispatchEvent(new WheelEvent('wheel',{clientX:r.left+r.width/2+65,clientY:r.top+r.height/2-25,deltaY:-100,cancelable:true}))")
            check(wait(lambda:http(base+"/api/state")["layout"]["python"]["scale"]>1),"desktop resize persists panel scale")
            wait(lambda:execute("return !busy"))
            execute("document.querySelector('#edit-layout').click();document.querySelector('#desktop').click()")
            # A separate process is a second semantic client of the same runtime.
            old=http(base+"/api/session")
            cli=json.loads(subprocess.check_output([sys.executable,"-m","blendr_core.access","--url",base,"state"],text=True))
            check(cli==old,"independent CLI observes the same world revision")
            changed=json.loads(subprocess.check_output([sys.executable,"-m","blendr_core.access","--url",base,
                "--revision",old["revision"],"compute","77"],text=True))
            check(changed["state"]["python"]=="2926","semantic CLI invokes real isolated Python")
            check(wait(lambda:execute("return document.querySelector('#python-value').textContent==='2926'")),"browser synchronizes independent client mutation")
            try:http(base+"/api/action",{"action":"python","n":1},{"Origin":base,"X-BlendR-Local":"1","X-BlendR-Revision":old["revision"]})
            except urllib.error.HTTPError as e:check(e.code==409,"stale client action rejected")
            else:raise AssertionError("stale action applied")
            check(http(base+"/api/session")==changed,"conflict leaves current world unchanged")
            with urllib.request.urlopen(base+"/lite",timeout=10) as response: lite=response.read().decode()
            fields=LiteFields();fields.feed(lite)
            check("<script" not in lite and "2926" in lite and set(fields.fields)=={"csrf","revision"},"no-JavaScript text interface reflects real world")
            def form(values):
                return urllib.request.urlopen(urllib.request.Request(base+"/lite/action",data=urlencode(values).encode(),
                    headers={"Content-Type":"application/x-www-form-urlencoded","Origin":base}),timeout=10)
            try:form({**fields.fields,"csrf":"bad","action":"web","note":"denied"})
            except urllib.error.HTTPError as e:check(e.code==403,"text form CSRF rejected")
            else:raise AssertionError("invalid form accepted")
            with form({**fields.fields,"action":"web","note":"<script>not code</script>"}) as response: lite=response.read().decode()
            check("&lt;script&gt;not code&lt;/script&gt;" in lite and "<script>" not in lite,"text form executes and escapes user content")
            check(wait(lambda:execute("return document.querySelector('#web-value').textContent==='<script>not code</script>'")),"browser synchronizes text-only client")
            # Mobile viewport + native Chrome touch dispatch, not physical phone hardware.
            def cdp(cmd,params):return http(wd+"/session/"+sid+"/goog/cdp/execute",{"cmd":cmd,"params":params})
            cdp("Emulation.setDeviceMetricsOverride",{"width":390,"height":844,"deviceScaleFactor":1,"mobile":True})
            cdp("Emulation.setTouchEmulationEnabled",{"enabled":True,"maxTouchPoints":1})
            http(wd+"/session/"+sid+"/url",{"url":base})
            check(wait(lambda:execute("return document.querySelector('#world').dataset.rendered==='true' && document.querySelector('#sync').textContent==='Synchronized'")),"mobile viewport renders live world")
            check(execute("return getComputedStyle(document.querySelector('#touch-controls')).display!=='none'"),"mobile touch controls exposed")
            execute("document.querySelector('#reset-view').click();window.scrollTo(0,0)")
            tx,ty=execute("const r=document.querySelector('#world').getBoundingClientRect();return [r.left+r.width*.5,r.top+r.height*.5]")
            cdp("Input.dispatchTouchEvent",{"type":"touchStart","touchPoints":[{"x":tx,"y":ty}]})
            cdp("Input.dispatchTouchEvent",{"type":"touchMove","touchPoints":[{"x":tx+60,"y":ty+20}]})
            cdp("Input.dispatchTouchEvent",{"type":"touchEnd","touchPoints":[]})
            check(wait(lambda:execute("return Math.abs(JSON.parse(document.querySelector('#world').dataset.pose).yaw)>.05")),"mobile touch drag changes view")
            execute("document.querySelector('#mode').click()")
            check(execute("return document.body.classList.contains('flat-mode') && getComputedStyle(document.querySelector('.viewport')).display==='none'"),"low-power mode removes 3D viewport")
            execute("document.querySelector('#n').value='88';document.querySelector('#python').requestSubmit()")
            check(wait(lambda:execute("return document.querySelector('#python-value').textContent==='3828'")),"2D mode invokes real Python workload")
            # Force absence of WebGL at the browser API boundary.
            cdp("Page.addScriptToEvaluateOnNewDocument",{"source":"const oldGet=HTMLCanvasElement.prototype.getContext;HTMLCanvasElement.prototype.getContext=function(t,...a){return t==='webgl'?null:oldGet.call(this,t,...a)}"})
            http(wd+"/session/"+sid+"/url",{"url":base})
            check(wait(lambda:execute("return document.body.classList.contains('flat-mode') && document.querySelector('#python-value').textContent==='3828'")),"automatic non-WebGL fallback keeps application state")
            execute("document.querySelector('#prompt').value='ocean';document.querySelector('#intent').requestSubmit()")
            check(wait(lambda:execute("return document.querySelector('#sync').textContent==='Synchronized' && document.querySelector('#feedback').textContent==='Verified runtime response.'")),"non-WebGL client can mutate scene")
            before=http(base+"/api/state")
            stop(app);app=None
            app=launch(False);after=wait(ready,60)
            check(before==after and after["scene"]=="ocean","new runtime process restores all application and scene state")
            check(after["layout"]["python"]["x"]>.2 and after["layout"]["python"]["scale"]>1,"desktop panel arrangement survives runtime restart")
            stop(app);app=None
            # The certificate is generated solely for this test and trusted explicitly
            # by this test client. Production clients must trust their own certificate.
            cert,key,tokenfile=(Path(tmp)/name for name in ("cert.pem","key.pem","token"))
            token=secrets.token_urlsafe(32)
            tokenfile.write_text(token);tokenfile.chmod(0o600)
            subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes",
                "-keyout",str(key),"-out",str(cert),"-days","1","-subj","/CN=127.0.0.1",
                "-addext","subjectAltName=IP:127.0.0.1"],check=True,capture_output=True)
            app=launch(False,["--tls-cert",str(cert),"--tls-key",str(key),
                             "--hostname","127.0.0.1","--token-file",str(tokenfile)])
            secure=f"https://127.0.0.1:{p}"
            ctx=ssl.create_default_context(cafile=str(cert))
            auth={"Authorization":"Basic "+base64.b64encode(("blendr:"+token).encode()).decode()}
            check(wait(lambda:http(secure+"/api/state",headers=auth,context=ctx))==after,
                  "authenticated TLS restores room")
            for headers,expected,label in [({},401,"TLS missing credentials denied"),
                ({"Authorization":"Basic Ymx lbmRyOmJhZA==".replace(" ","")},401,"TLS wrong credentials denied"),
                ({**auth,"Host":"untrusted.invalid"},403,"TLS incorrect host denied")]:
                try:http(secure+"/api/state",headers=headers,context=ctx)
                except urllib.error.HTTPError as e:check(e.code==expected,label)
                else:raise AssertionError(label)
            try:http(secure+"/api/action",{"action":"terminal"},
                {**auth,"Origin":"https://untrusted.invalid","X-BlendR-Local":"1"},ctx)
            except urllib.error.HTTPError as e:check(e.code==403,"TLS cross-origin mutation denied")
            else:raise AssertionError("TLS cross-origin mutation accepted")
            observed=http(secure+"/api/session",headers=auth,context=ctx)
            actual=http(secure+"/api/action",{"action":"terminal"},
                {**auth,"Origin":secure,"X-BlendR-Local":"1","X-BlendR-Revision":observed["revision"]},ctx)["state"]
            check(actual["terminal"]=="2","authenticated TLS mutation invokes workload")
            # Verified TLS is mandatory for remote semantic access.
            sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
            from blendr_core.access import Client
            remote=Client(secure,token,str(cert));seen=remote.observe()
            check(seen["state"]==actual,"authenticated semantic client observes same TLS world")
            check(remote.act({"action":"python","n":10},seen["revision"])["state"]["python"]=="45","authenticated semantic client mutates real workload")
            # Distinct network namespace, private internal Docker bridge, no Internet listener.
            stop(app);app=None
            net="blendr-access-test-"+secrets.token_hex(5)
            subprocess.run(["docker","network","create","--internal",net],check=True,capture_output=True,timeout=20)
            try:
                network=json.loads(subprocess.check_output(["docker","network","inspect",net],text=True))[0]
                gateway=network["IPAM"]["Config"][0]["Gateway"]
                lan_cert,lan_key=Path(tmp)/"lan-cert.pem",Path(tmp)/"lan-key.pem"
                subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes",
                    "-keyout",str(lan_key),"-out",str(lan_cert),"-days","1","-subj","/CN="+gateway,
                    "-addext","subjectAltName=IP:"+gateway],check=True,capture_output=True)
                app=launch(False,["--bind",gateway,"--tls-cert",str(lan_cert),"--tls-key",str(lan_key),
                                  "--hostname",gateway,"--token-file",str(tokenfile)])
                lan=f"https://{gateway}:{p}"
                lan_client=Client(lan,token,str(lan_cert))
                initial=wait(lan_client.observe,60)
                check(initial["state"]["python"]=="45","private-interface TLS serves the same world")
                from blendr_core.capsule import PYTHON
                code=r"""
import json,ssl,sys,base64,urllib.request
p=json.load(sys.stdin)
ctx=ssl.create_default_context(cadata=p['ca'])
auth={'Authorization':'Basic '+base64.b64encode(('blendr:'+p['token']).encode()).decode()}
def req(path,body=None,revision=None):
    h=dict(auth)
    if body is not None:h.update({'Origin':p['origin'],'X-BlendR-Local':'1','X-BlendR-Revision':revision,'Content-Type':'application/json'})
    data=None if body is None else json.dumps(body).encode()
    with urllib.request.urlopen(urllib.request.Request(p['origin']+path,data=data,headers=h),context=ctx,timeout=10) as r:return json.load(r)
before=req('/api/session')
after=req('/api/action',{'action':'python','n':20},before['revision'])
print(json.dumps({'before':before,'after':after}))
"""
                result=subprocess.run(["docker","run","--rm","-i","--network",net,"--user","65534:65534","--read-only",
                    "--cap-drop","ALL","--security-opt","no-new-privileges:true","--memory","64m","--pids-limit","32",
                    "--pull","never",PYTHON,"python3","-B","-c",code],input=json.dumps({"ca":lan_cert.read_text(),"token":token,"origin":lan}),
                    text=True,capture_output=True,check=True,timeout=35)
                received=json.loads(result.stdout)
                check(received["before"]==initial and received["after"]["state"]["python"]=="190",
                      "separate private network client executes real workload through TLS")
                check(lan_client.observe()==received["after"],"host and remote network client share current revision")
            finally:
                stop(app);app=None
                subprocess.run(["docker","network","rm",net],capture_output=True,timeout=20)
            print("FIRST_ROOM_E2E_PASS",flush=True)
        finally:
            if sid:
                try:urllib.request.urlopen(urllib.request.Request(wd+"/session/"+sid,method="DELETE"),timeout=10).close()
                except Exception:pass
            stop(chrome);stop(app)
            log.flush();log.seek(0);print(log.read()[-5000:]);log.close();driverlog.close()
            meta=path/"room.json"
            if meta.exists():
                namespace=json.loads(meta.read_text())["namespace"]
                for role in ("terminal","python","web"):
                    subprocess.run(["docker","volume","rm","blendr-"+namespace+"-"+role],capture_output=True)
if __name__=="__main__":main()
