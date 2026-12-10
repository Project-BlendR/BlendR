"""Device-neutral text/API client. No local Docker or GPU required."""
import argparse
import base64
import getpass
import json
import ssl
from urllib.parse import urlsplit
from urllib.request import Request,build_opener,HTTPSHandler,HTTPRedirectHandler
from urllib.error import HTTPError

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def origin_of(url):
    p=urlsplit(url)
    if (p.scheme not in ("http","https") or not p.hostname or p.username or p.password
        or p.path not in ("","/") or p.query or p.fragment): raise ValueError("provide a base HTTP(S) origin")
    if p.scheme=="http" and p.hostname not in ("127.0.0.1","localhost","::1"):
        raise ValueError("non-loopback access requires trusted HTTPS")
    if p.port is not None and not 1<=p.port<=65535: raise ValueError("invalid port")
    return p.scheme+"://"+p.netloc

class Client:
    def __init__(self,origin,token=None,ca=None):
        self.origin=origin_of(origin)
        if token and not self.origin.startswith("https://"): raise ValueError("credentials require HTTPS")
        self.headers={}
        if token:self.headers["Authorization"]="Basic "+base64.b64encode(("blendr:"+token).encode()).decode()
        self.opener=build_opener(NoRedirect(),HTTPSHandler(context=ssl.create_default_context(cafile=ca)))
    def fetch(self,path,body=None,revision=None):
        headers=dict(self.headers);data=None
        if body is not None:
            if not revision: raise ValueError("an observed revision is required")
            headers.update({"Origin":self.origin,"X-BlendR-Local":"1","X-BlendR-Revision":revision,"Content-Type":"application/json"})
            data=json.dumps(body,allow_nan=False).encode()
        with self.opener.open(Request(self.origin+path,data=data,headers=headers),timeout=15) as r:
            value=json.load(r)
        if value.get("protocol")!="blendr.access/1" or "state" not in value or "revision" not in value:
            raise ValueError("unsupported access protocol")
        return value
    def observe(self): return self.fetch("/api/session")
    def act(self,body,revision): return self.fetch("/api/action",body,revision)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url",default="http://127.0.0.1:8766")
    p.add_argument("--auth",action="store_true",help="prompt privately for the operator's token")
    p.add_argument("--ca",help="optional path to trusted CA certificate; verification stays enabled")
    p.add_argument("--revision",help="required for mutation; use the revision returned by state")
    sub=p.add_subparsers(dest="command",required=True)
    sub.add_parser("state");sub.add_parser("increment");sub.add_parser("reset-layout")
    sub.add_parser("compute").add_argument("n",type=int)
    sub.add_parser("note").add_argument("text")
    sub.add_parser("scene").add_argument("text")
    a=p.parse_args()
    try:
        origin_of(a.url)
        if a.command!="state" and not a.revision: p.error("mutations require --revision from a previous state observation")
        c=Client(a.url,getpass.getpass("BlendR access token: ") if a.auth else None,a.ca)
        actions={"increment":{"action":"terminal"},"reset-layout":{"action":"reset-layout"}}
        if a.command=="compute":body={"action":"python","n":a.n}
        elif a.command=="note":body={"action":"web","note":a.text}
        elif a.command=="scene":body={"action":"intent","text":a.text}
        else:body=actions.get(a.command)
        result=c.observe() if body is None else c.act(body,a.revision)
        print(json.dumps(result,indent=2,ensure_ascii=False))
    except (OSError,ValueError) as e:
        p.exit(1,"Access failed: "+str(e)+"; inspect/refresh explicitly before another mutation.\n")
if __name__=="__main__":main()
