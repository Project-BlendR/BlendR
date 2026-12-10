"""End-to-end fixed application + actual Chromium + process restart checks."""
import json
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

def http(url,body=None,headers=None):
    data=None if body is None else json.dumps(body).encode()
    h={} if headers is None else dict(headers)
    if data is not None: h["Content-Type"]="application/json"
    with urllib.request.urlopen(urllib.request.Request(url,data=data,headers=h),timeout=10) as r:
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
        def launch(pull):
            args=[sys.executable,"-m","blendr_core.room","--state",str(path),"--port",str(p)]
            if pull:args.append("--pull-images")
            return subprocess.Popen(args,stdout=log,stderr=log)
        def ready():
            if app.poll() is not None: raise RuntimeError("runtime exited")
            return http(base+"/api/state")
        def send(body,origin=base):return http(base+"/api/action",body,{"Origin":origin,"X-BlendR-Local":"1"})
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
            chrome=subprocess.Popen([driver,"--port="+str(dp),"--allowed-ips=127.0.0.1"],stdout=driverlog,stderr=driverlog)
            wait(lambda:http(wd+"/status")["value"]["ready"])
            s=http(wd+"/session",{"capabilities":{"alwaysMatch":{"browserName":"chrome","goog:chromeOptions":{"args":["--headless","--window-size=1280,900","--use-angle=swiftshader","--enable-unsafe-swiftshader","--disable-dev-shm-usage","--disable-background-networking","--no-first-run"]}}}})
            sid=s["value"]["sessionId"]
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
            before=http(base+"/api/state")
            stop(app);app=None
            app=launch(False);after=wait(ready,60)
            check(before==after and after["scene"]=="ocean","new runtime process restores all application and scene state")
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
