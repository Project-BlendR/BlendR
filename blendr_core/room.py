"""First Room: operator-launched fixed Docker runtime, loopback default, optional authenticated TLS LAN."""
import argparse
import base64
import binascii
import hmac
import ipaddress
import ssl
import stat
import math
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
    def action(self,body):
        action,value=validate_action(body)
        with self.mutex:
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
            return self.snapshot()
    def close(self):
        for cid in reversed(list(self.ids.values())):
            try: docker("rm","-f",cid)
            except (subprocess.SubprocessError,OSError): pass
        self.ids.clear()
        self.lockfile.close()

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
            self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers();self.wfile.write(body)
        def do_GET(self):
            if not self.permitted(): return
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
                self.send(200,room.action(body))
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
    if not any(addr in n for n in networks): raise ValueError('bind must be a specific loopback or RFC1918 IPv4 address')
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
