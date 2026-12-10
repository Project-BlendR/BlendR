"""Launch First Room on an existing, authorized local Docker installation."""
import argparse
import os
import subprocess
import sys
from pathlib import Path
from blendr_core import room

def run(*args):
    return subprocess.check_output(args,text=True,stderr=subprocess.PIPE,timeout=15).strip()

def check_local_engine():
    context=os.environ.get("DOCKER_CONTEXT")
    host=os.environ.get("DOCKER_HOST") if not context else None
    if not host:
        args=["docker","context","inspect","--format","{{.Endpoints.docker.Host}}"]
        if context: args.append(context)
        host=run(*args)
    if not (host.startswith("unix:///") or host.startswith("npipe:////./pipe/")):
        raise ValueError("Use a local Unix-socket or Windows named-pipe Docker context.")
    platform=run("docker","info","--format","{{.OSType}}/{{.Architecture}}")
    if platform not in ("linux/x86_64","linux/amd64"):
        raise ValueError("This release requires an x86-64 Linux-container Docker engine; got "+platform)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--state",type=Path,default=Path.home()/".blendr"/"first-room")
    p.add_argument("--port",type=int,default=8766)
    p.add_argument("--offline",action="store_true",help="require locally cached pinned images")
    p.add_argument("--no-browser",action="store_true")
    a=p.parse_args()
    try:check_local_engine()
    except (OSError,ValueError,subprocess.SubprocessError) as e:
        p.exit(1,"Docker preflight failed: "+str(e)+"\nInstall/start an authorized local Linux-container engine yourself; no changes made.\n")
    missing=False
    for image in (room.BUSYBOX,room.PYTHON):
        try:run("docker","image","inspect",image)
        except subprocess.CalledProcessError:missing=True
        except (OSError,subprocess.SubprocessError) as e:p.exit(1,"Image inspection failed: "+str(e)+"\n")
    if missing and a.offline:p.exit(1,"Required pinned images are not cached. Run without --offline to fetch them.\n")
    if missing:print("Fetching two pinned public container images; no account or paid API required.",flush=True)
    sys.argv=[sys.argv[0],"--state",str(a.state),"--port",str(a.port)]
    if missing:sys.argv.append("--pull-images")
    if not a.no_browser:sys.argv.append("--open-browser")
    room.main()
if __name__=="__main__":main()
