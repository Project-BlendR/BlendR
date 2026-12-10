"""First Room: operator-launched fixed Docker runtime, loopback default, optional authenticated TLS LAN."""
import argparse
import base64
import binascii
import hmac
import ipaddress
import ssl
import stat
import math
import hashlib
import html
from urllib.parse import parse_qs
import json
import os
if os.name == 'nt': import msvcrt
else: import fcntl
from pathlib import Path
import re
import secrets
import subprocess
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from blendr_core.capsule import BUSYBOX, PYTHON, compile_demo, flags

ROOT=Path(__file__).resolve().parents[1]
SCENES={"orbital","forest","ocean","laboratory"}
ROLES={
    "terminal":(BUSYBOX,["sleep","86400"]),
    "python":(PYTHON,["python3","-B","-c","import time; time.sleep(86400)"]),
    "web":(BUSYBOX,["httpd","-f","-p","127.0.0.1:8080","-h","/tmp"])}
ASSETS={"/":"room.html","/room.js":"room.js","/room.css":"room.css"}
MAX_BODY=4096
PROTOCOL="blendr.access/1"

class StateConflict(ValueError): pass

def state_tag(snapshot):
    return hashlib.sha256(json.dumps(snapshot,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()).hexdigest()

def envelope(snapshot):
    return {"protocol":PROTOCOL,"revision":state_tag(snapshot),"state":snapshot}

DEFAULT_LAYOUT={role:{"x":(i-1)*1.8,"y":0.0,"scale":1.0} for i,role in enumerate(("terminal","python","web"))}

def layout_item(value):
    if not isinstance(value,dict) or set(value)!={"x","y","scale"}:
        raise ValueError("invalid panel layout")
    for k,lo,hi in (("x",-3,3),("y",-1,1.5),("scale",.65,1.4)):
        v=value[k]
        if type(v) not in (int,float) or not lo<=v<=hi or not math.isfinite(v): raise ValueError("panel out of bounds")
    return dict(value)

def lock_room(file):
    if os.name=="nt":
        file.seek(0,2)
        if file.tell()==0: file.write(" ");file.flush()
        file.seek(0);msvcrt.locking(file.fileno(),msvcrt.LK_NBLCK,1)
    else: fcntl.flock(file,fcntl.LOCK_EX|fcntl.LOCK_NB)

def docker(*args,timeout=30):
    r=subprocess.run(["docker",*args],text=True,capture_output=True,check=True,timeout=timeout)
    return r.stdout.strip()

def scene_from_intent(text):
    if not isinstance(text,str) or not 1<=len(text.strip())<=400:
        raise ValueError("Describe a scene in 1–400 characters.")
    text=text.lower()
    matches=[name for name,words in {
        "orbital":r"\b(orbit\w*|space|saturn|planet\w*|star\w*)\b",
        "forest":r"\b(forest|woodland|tree\w*|garden)\b",
        "ocean":r"\b(ocean|underwater|marine|sea)\b",
        "laboratory":r"\b(lab\w*|research|workshop)\b"}.items() if re.search(words,text)]
    # Scene words take precedence over the generic research/lab motif.
    specific=[x for x in matches if x!="laboratory"]
    if len(specific)>1: raise ValueError("Choose one of orbital, forest, ocean or laboratory.")
    if specific: return specific[0]
    if matches: return matches[0]
    raise ValueError("This release supports orbital, forest, ocean and laboratory scenes.")

def validate_action(body):
    if not isinstance(body,dict) or "action" not in body or not isinstance(body["action"],str):
        raise ValueError("invalid action")
    action=body["action"]
    if action=="terminal" and set(body)=={"action"}: return action,None
    if action=="python" and set(body)=={"action","n"} and type(body["n"]) is int and 0<=body["n"]<=10000:
        return action,body["n"]
    if action=="web" and set(body)=={"action","note"} and isinstance(body["note"],str):
        note=body["note"]
        if 1<=len(note)<=160 and len(note.encode("utf-8"))<=512 and all(c.isprintable() for c in note):
            return action,note
    if action=="intent" and set(body)=={"action","text"}: return action,scene_from_intent(body["text"])
    if action=="layout" and set(body)=={"action","role","layout"} and isinstance(body["role"],str) and body["role"] in DEFAULT_LAYOUT:
        return action,(body["role"],layout_item(body["layout"]))
    if action=="reset-layout" and set(body)=={"action"}: return action,None
    raise ValueError("unsupported action or arguments")

class Room:
    def __init__(self,state_dir,pull=False):
        self.path=Path(state_dir)
        self.path.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.lockfile=(self.path/"room.lock").open("a+")
        self.ids={}
        self.mutex=threading.RLock()
        self.cached=None;self.cached_at=0
        self.form_token=secrets.token_urlsafe(32)
        try:
            lock_room(self.lockfile)
            meta=self.path/"room.json"
            if meta.exists():
                self.meta=json.loads(meta.read_text(encoding="utf-8"))
            else:
                self.meta={"namespace":str(secrets.randbelow(10**18)+10**18),"scene":"orbital","layout":{k:dict(v) for k,v in DEFAULT_LAYOUT.items()}}
                self.save_meta()
            if isinstance(self.meta,dict) and set(self.meta)=={"namespace","scene"}:
                self.meta["layout"]={k:dict(v) for k,v in DEFAULT_LAYOUT.items()}
            if (not isinstance(self.meta,dict) or set(self.meta)!={"namespace","scene","layout"}
                or not re.fullmatch(r"[0-9]{19}",self.meta["namespace"]) or self.meta["scene"] not in SCENES):
                raise ValueError("invalid saved room metadata")
            if not isinstance(self.meta["layout"],dict) or set(self.meta["layout"])!=set(DEFAULT_LAYOUT): raise ValueError("invalid saved panel roles")
            self.meta["layout"]={k:layout_item(v) for k,v in self.meta["layout"].items()}
            self.save_meta()
            world=json.loads((ROOT/"examples/headless-demo.json").read_text())
            self.plan=compile_demo(world)
            if pull:
                for image in (BUSYBOX,PYTHON): docker("pull",image,timeout=120)
            else:
                for image in (BUSYBOX,PYTHON): docker("image","inspect",image)
            for op in self.plan["operations"]:
                role=op["id"];volume=self.name(role)
                docker("volume","create","--label","blendr.room="+self.meta["namespace"],volume)
                owner=docker("volume","inspect","--format",'{{index .Labels "blendr.room"}}',volume)
                if owner!=self.meta["namespace"]: raise RuntimeError("volume ownership mismatch")
                image,command=ROLES[role]
                # All three containers remain running; no ports or host mounts exposed.
                cid=docker("run","-d","--name",volume+"-live",*flags(op,volume),image,*command)
                self.ids[role]=cid
            self.exec("terminal","sh","-ec","test -f /tmp/count || printf 0 >/tmp/count")
            self.exec("python","python3","-B","-c",
                "from pathlib import Path; p=Path('/tmp/result'); p.exists() or p.write_text('0')")
            self.exec("web","sh","-ec","test -f /tmp/note.txt || printf 'First contact' >/tmp/note.txt")
            # A bounded readiness observation, not a workload redispatch.
            deadline=time.monotonic()+3
            while True:
                try: self.read_web();break
                except subprocess.CalledProcessError:
                    if time.monotonic()>=deadline: raise
                    time.sleep(.1)
        except BaseException:
            self.close()
            raise
    def name(self,role):
        return "blendr-"+self.meta["namespace"]+"-"+role
    def save_meta(self):
        tmp=self.path/"room.json.tmp"
        tmp.write_text(json.dumps(self.meta),encoding="utf-8")
        os.chmod(tmp,0o600);tmp.replace(self.path/"room.json")
    def exec(self,role,*args):
        return docker("exec",self.ids[role],*args)
    def read_web(self):
        return self.exec("web","wget","-qO-","http://127.0.0.1:8080/note.txt")
    def snapshot(self):
        with self.mutex:
            running={}
            for role,cid in self.ids.items():
                running[role]=docker("inspect","--format","{{.State.Running}}",cid)=="true"
            if not all(running.values()): raise RuntimeError("application stopped; inspect before restarting")
            return {"scene":self.meta["scene"],"terminal":self.exec("terminal","cat","/tmp/count"),
                "python":self.exec("python","cat","/tmp/result"),"web":self.read_web(),
                "running":running,"plan":self.plan["inputsSha256"],"layout":{k:dict(v) for k,v in self.meta["layout"].items()}}
    def observe(self):
        """Coalesce concurrent read-only client observations, never retry mutations."""
        with self.mutex:
            if self.cached is None or time.monotonic()-self.cached_at>=1:
                self.cached=self.snapshot();self.cached_at=time.monotonic()
            return envelope(self.cached)
    def action(self,body,expected=None):
        action,value=validate_action(body)
        with self.mutex:
            if expected is not None and expected!=state_tag(self.snapshot()): raise StateConflict("world state changed; review and explicitly resubmit")
            self.cached=None
            if action=="terminal":
                self.exec("terminal","sh","-ec",'n=$(cat /tmp/count); test "$n" -lt 1000000; printf "%s" "$((n+1))" >/tmp/count')
            elif action=="python":
                self.exec("python","python3","-B","-c",
                    "import sys; from pathlib import Path; n=int(sys.argv[1]); Path('/tmp/result').write_text(str(sum(range(n))))",str(value))
            elif action=="web":
                self.exec("web","sh","-ec",'printf "%s" "$1" >/tmp/note.txt',"note",value)
            elif action=="intent":
                self.meta["scene"]=value;self.save_meta()
            elif action=="layout":
                role,item=value;self.meta["layout"][role]=item;self.save_meta()
            elif action=="reset-layout":
                self.meta["layout"]={k:dict(v) for k,v in DEFAULT_LAYOUT.items()};self.save_meta()
            result=self.snapshot();self.cached=result;self.cached_at=time.monotonic()
            return result
    def close(self):
        for cid in reversed(list(self.ids.values())):
            try: docker("rm","-f",cid)
            except (subprocess.SubprocessError,OSError): pass
        self.ids.clear()
        self.lockfile.close()

def lite_page(observation,csrf):
    s=observation["state"];rev=observation["revision"]
    esc=lambda v:html.escape(str(v),quote=True)
    def form(action,fields,button):
        return ('<form method="post" action="/lite/action"><input type="hidden" name="csrf" value="'+esc(csrf)+
                '"><input type="hidden" name="revision" value="'+esc(rev)+'"><input type="hidden" name="action" value="'+esc(action)+'">'+
                fields+'<button type="submit">'+esc(button)+'</button></form>')
    content='''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>BlendR / Lite</title><link rel="stylesheet" href="/room.css"><body><header><strong>BlendR / Lite</strong><a href="/">Adaptive 3D client</a></header><main class="controls"><h1>World state</h1><p>Text and form interface. No scripts, GPU or headset required.</p>'''
    content+='<p>Scene: <strong>'+esc(s["scene"])+'</strong> · <a href="/lite">Refresh state</a></p>'
    content+='<div class="cards"><article><h2>Terminal</h2><output>'+esc(s["terminal"])+'</output>'+form("terminal","","Increment")+'</article>'
    content+='<article><h2>Python</h2><output>'+esc(s["python"])+'</output>'+form("python",'<label for="n">Sum integers below</label><input id="n" name="n" type="number" min="0" max="10000" value="100" required>',"Compute")+'</article>'
    content+='<article><h2>Local web</h2><output>'+esc(s["web"])+'</output>'+form("web",'<label for="note">Note</label><input id="note" name="note" maxlength="160" required>',"Publish")+'</article></div>'
    content+=form("intent",'<label for="scene">Scene description</label><input id="scene" name="text" maxlength="400" required>',"Change scene")
    content+=form("reset-layout","","Reset shared layout")+'<p>Changes affect the same running world as all other clients. Stale forms are rejected. Camera position is device-local.</p></main></body></html>'
    return content.encode("utf-8")

def lite_action(raw,csrf):
    fields=parse_qs(raw.decode("utf-8"),strict_parsing=True,keep_blank_values=True,max_num_fields=6)
    if any(len(v)!=1 for v in fields.values()): raise ValueError("duplicate form field")
    values={k:v[0] for k,v in fields.items()}
    if not hmac.compare_digest(values.pop("csrf","").encode("utf-8"),csrf.encode("ascii")): raise PermissionError("form token rejected")
    revision=values.pop("revision","")
    if not re.fullmatch(r"[0-9a-f]{64}",revision): raise ValueError("invalid revision")
    if values.get("action")=="python": values["n"]=int(values.get("n",""))
    validate_action(values)
    return values,revision

def handler(room, secure_origin=None, token=None):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def valid_host(self):
            if secure_origin is not None: return self.headers.get("Host")==secure_origin.removeprefix("https://")
            return self.headers.get("Host") in {f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}"}
        def authenticated(self):
            if token is None: return True
            raw=self.headers.get("Authorization","")
            if not raw.startswith("Basic ") or len(raw)>1024: return False
            try: decoded=base64.b64decode(raw[6:],validate=True)
            except (ValueError,binascii.Error): return False
            return hmac.compare_digest(decoded,("blendr:"+token).encode("ascii"))
        def permitted(self):
            if not self.valid_host(): self.send(403,{"error":"configured host required"});return False
            if not self.authenticated(): self.send(401,{"error":"authentication required"},challenge=True);return False
            return True
        def send(self,status,body,content_type="application/json; charset=utf-8",challenge=False):
            if not isinstance(body,bytes): body=json.dumps(body,ensure_ascii=False).encode()
            self.send_response(status);self.send_header("Content-Type",content_type)
            self.send_header("Content-Length",str(len(body)))
            self.send_header("Cache-Control","no-store")
            if challenge: self.send_header("WWW-Authenticate",'Basic realm="BlendR First Room", charset="UTF-8"')
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            self.end_headers();self.wfile.write(body)
        def do_GET(self):
            if not self.permitted(): return
            if self.path in ("/api/session","/lite"):
                try:
                    observed=room.observe()
                    if self.path=="/lite": return self.send(200,lite_page(observed,room.form_token),"text/html; charset=utf-8")
                    return self.send(200,observed)
                except (RuntimeError,subprocess.SubprocessError,OSError): return self.send(503,{"error":"runtime unavailable; inspect the local operator logs"})
            if self.path=="/api/state":
                try: return self.send(200,room.snapshot())
                except (RuntimeError,subprocess.SubprocessError,OSError): return self.send(503,{"error":"runtime unavailable; inspect the local operator logs"})
            if self.path in ASSETS:
                file=ROOT/"room"/ASSETS[self.path]
                types={".html":"text/html; charset=utf-8",".js":"text/javascript; charset=utf-8",".css":"text/css; charset=utf-8"}
                return self.send(200,file.read_bytes(),types[file.suffix])
            return self.send(404,{"error":"not found"})
        def do_POST(self):
            if not self.permitted(): return
            origin=secure_origin or "http://"+str(self.headers.get("Host"))
            if self.path=="/lite/action":
                if self.headers.get("Origin") not in (None,origin) or self.headers.get("Sec-Fetch-Site") not in (None,"same-origin"):
                    return self.send(403,{"error":"same-origin local forms only"})
                if self.headers.get("Content-Type")!="application/x-www-form-urlencoded": return self.send(415,{"error":"form required"})
                try:
                    n=int(self.headers.get("Content-Length","-1"))
                    if not 0<n<=MAX_BODY: return self.send(413,{"error":"invalid body size"})
                    self.connection.settimeout(5)
                    body,revision=lite_action(self.rfile.read(n),room.form_token)
                    room.action(body,revision)
                    self.send_response(303);self.send_header("Location","/lite");self.send_header("Content-Length","0");self.send_header("Cache-Control","no-store");self.end_headers();return
                except StateConflict: return self.send(409,b'<p>World changed. <a href="/lite">Review current state</a> and explicitly submit again.</p>',"text/html; charset=utf-8")
                except PermissionError: return self.send(403,{"error":"form token rejected"})
                except (ValueError,UnicodeError,TimeoutError): return self.send(400,{"error":"invalid form"})
                except (RuntimeError,subprocess.SubprocessError,OSError): return self.send(503,{"error":"runtime unavailable; no automatic retry"})
            if (self.headers.get("Origin")!=origin
                or self.headers.get("X-BlendR-Local")!="1" or self.headers.get("Sec-Fetch-Site") not in (None,"same-origin")):
                return self.send(403,{"error":"same-origin local requests only"})
            if self.path!="/api/action": return self.send(404,{"error":"not found"})
            if self.headers.get("Content-Type")!="application/json": return self.send(415,{"error":"JSON required"})
            try:
                n=int(self.headers.get("Content-Length","-1"))
                if not 0<n<=MAX_BODY: return self.send(413,{"error":"invalid body size"})
                self.connection.settimeout(5)
                body=json.loads(self.rfile.read(n))
                revision=self.headers.get("X-BlendR-Revision")
                if revision is None: return self.send(428,{"error":"observe /api/session and supply X-BlendR-Revision"})
                if not re.fullmatch(r"[0-9a-f]{64}",revision): return self.send(400,{"error":"invalid revision"})
                result=room.action(body,revision)
                self.send(200,envelope(result))
            except StateConflict: self.send(409,{"error":"world changed; refresh and explicitly resubmit"})
            except (ValueError,UnicodeError,TimeoutError): self.send(400,{"error":"invalid or unsupported request"})
            except (RuntimeError,subprocess.SubprocessError,OSError): self.send(503,{"error":"runtime unavailable; no automatic retry"})
    return Handler

def gateway_config(args):
    fields=(args.tls_cert,args.tls_key,args.hostname,args.token_file)
    if not any(fields):
        if args.bind!='127.0.0.1': raise ValueError('non-loopback binding requires complete TLS configuration')
        return None,None,None
    if not all(fields): raise ValueError('TLS certificate, key, hostname and token file are all required')
    addr=ipaddress.IPv4Address(args.bind)
    networks=[ipaddress.IPv4Network(x) for x in ('127.0.0.0/8','10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')]
    if getattr(args,'allow_overlay',False): networks.append(ipaddress.IPv4Network('100.64.0.0/10'))
    if not any(addr in n for n in networks): raise ValueError('bind must be a specific loopback or RFC1918 IPv4 address (or explicitly enabled private overlay)')
    if not re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?',args.hostname) or '..' in args.hostname:
        raise ValueError('hostname must be a lowercase DNS name or IPv4 address')
    if os.name=="nt": raise ValueError("private TLS gateway currently requires Linux or WSL")
    if not stat.S_ISREG(args.token_file.stat().st_mode) or args.token_file.stat().st_mode & 0o077:
        raise ValueError('token file must be regular and inaccessible to group/other')
    token=args.token_file.read_text(encoding='ascii').strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{43,128}',token): raise ValueError('use a high-entropy URL-safe token (43–128 characters)')
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(args.tls_cert,args.tls_key)
    origin='https://'+args.hostname+('' if args.port==443 else ':'+str(args.port))
    return ctx,origin,token

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--state",type=Path,required=True)
    p.add_argument("--port",type=int,default=8766)
    p.add_argument("--open-browser",action="store_true",help="open the local desktop after startup")
    p.add_argument("--pull-images",action="store_true",help="explicitly fetch the two pinned public images")
    p.add_argument("--bind",default="127.0.0.1",help="specific IPv4 address; LAN requires TLS and token")
    p.add_argument("--allow-overlay",action="store_true",help="allow a specific 100.64/10 private VPN interface with TLS and token; no VPN configuration")
    p.add_argument("--tls-cert",type=Path);p.add_argument("--tls-key",type=Path)
    p.add_argument("--hostname",help="trusted certificate hostname used by browser")
    p.add_argument("--token-file",type=Path,help="private local high-entropy token file")
    args=p.parse_args()
    if not 1<=args.port<=65535: p.error("port must be 1–65535")
    try: ctx,origin,token=gateway_config(args)
    except (ValueError,OSError) as e: p.error(str(e))
    room=Room(args.state,args.pull_images)
    try:
        with ThreadingHTTPServer((args.bind,args.port),handler(room,origin,token)) as server:
            if ctx is not None: server.socket=ctx.wrap_socket(server.socket,server_side=True)
            url=origin or f"http://127.0.0.1:{server.server_port}"
            print("FIRST_ROOM_READY "+url,flush=True)
            if args.open_browser: threading.Thread(target=webbrowser.open,args=(url,),daemon=True).start()
            server.serve_forever()
    except KeyboardInterrupt: pass
    finally: room.close()
if __name__=="__main__": main()
