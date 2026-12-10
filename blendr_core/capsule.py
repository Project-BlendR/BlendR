"""Capsule v0.1: fixed, reviewed headless demonstration; not arbitrary execution."""
import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from blendr_core.worldspec import plan
from blendr_core.policy import authorize, lease

ROOT=Path(__file__).resolve().parents[1]
BUSYBOX="docker.io/library/busybox@sha256:66a6306db78bf2dbf3487f293aa8d6990d8e506fdffab9cc43fe422becf886e4"
PYTHON="docker.io/library/python@sha256:1284ed9f6807edb3fb05db99bce501971395b964ea445bc6d19d4eb5712ffeb6"
REGISTRY={
    "linux-terminal":{"adapter":"fixed.shell","interfaces":["terminal"],"permissions":[],"persistent":True},
    "python-runtime":{"adapter":"fixed.python","interfaces":["terminal"],"permissions":[],"persistent":True},
    "local-http":{"adapter":"fixed.http","interfaces":["api"],"permissions":[],"persistent":True}}
POLICY={"allowedPermissions":[],"cpuMillis":1000,"memoryMiB":256}
COMMANDS={
    "fixed.shell":(BUSYBOX, ["sh","-ec","printf 'terminal-state' > /tmp/state; cat /tmp/state"],["sh","-ec","test \"$(cat /tmp/state)\" = terminal-state; cat /tmp/state"],"terminal-state"),
    "fixed.python":(PYTHON,["python3","-B","-c","from pathlib import Path; v=str(sum(range(100))); Path('/tmp/state').write_text(v); print(v)"],["python3","-B","-c","from pathlib import Path; v=Path('/tmp/state').read_text(); assert v=='4950'; print(v)"],"4950"),
    "fixed.http":(BUSYBOX,["sh","-ec","printf 'web-state' >/tmp/index.html; httpd -p 127.0.0.1:8080 -h /tmp; wget -qO- http://127.0.0.1:8080/index.html"],["sh","-ec","test \"$(cat /tmp/index.html)\" = web-state; httpd -p 127.0.0.1:8080 -h /tmp; wget -qO- http://127.0.0.1:8080/index.html"],"web-state")}
EXPECTED={"terminal":"fixed.shell","python":"fixed.python","web":"fixed.http"}

def compile_demo(world):
    """Plan the reviewed three-role fixture; inputs cannot provide commands or images."""
    result=plan(world,REGISTRY,POLICY)
    if world["metadata"]["id"]!="headless-demo" or world["environment"]["mode"]!="headless":
        raise ValueError("unsupported world")
    ops=result["operations"]
    if {o["id"]:o["adapter"] for o in ops}!=EXPECTED:
        raise ValueError("only the reviewed three roles are supported")
    for o in ops:
        if o["permissions"] or o["volumeKey"]!="headless-demo/"+o["id"]:
            raise ValueError("demo requires persistent, network-denied roles")
    return result

def run(*args,timeout=100):
    result=subprocess.run(args,check=True,text=True,capture_output=True,timeout=timeout)
    return result.stdout.strip()

def flags(operation, volume):
    r=operation["resources"]
    if (not re.fullmatch(r"blendr-[0-9]+-(terminal|python|web)",volume)
        or not 1<=r["cpuMillis"]<=1000 or not 16<=r["memoryMiB"]<=256):
        raise ValueError("invalid runtime resource or volume")
    return ["--rm","--network","none","--user","65534:65534","--read-only","--cap-drop","ALL",
            "--security-opt","no-new-privileges:true","--memory",str(r["memoryMiB"])+"m",
            "--memory-swap",str(r["memoryMiB"])+"m","--cpus",str(r["cpuMillis"]/1000),
            "--pids-limit","32","--mount","type=volume,source="+volume+",target=/tmp","--pull","never"]

def main():
    if (os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("GITHUB_REPOSITORY")!="Project-BlendR/BlendR"
        or os.environ.get("GITHUB_REF")!="refs/heads/main" or os.environ.get("GITHUB_RUN_ATTEMPT")!="1"):
        raise RuntimeError("restricted to initial trusted main CI run")
    run_id=os.environ["GITHUB_RUN_ID"]
    if not run_id.isdigit(): raise ValueError("invalid run ID")
    revision=os.environ["GITHUB_SHA"]
    tasks=json.loads((ROOT/"registry/tasks.json").read_text())["tasks"]
    task=next(t for t in tasks if t["id"]=="task-capsule")
    provider=json.loads((ROOT/"registry/providers.json").read_text())["providers"][0]
    nodes={n["id"]:n["status"] for n in json.loads((ROOT/"docs/capability-graph.json").read_text())["nodes"]}
    d=authorize(task,provider,"fixed-headless-demo",revision,{k:nodes[k] for k in ("ci-python","ci","spec")})
    rec=lease(d,datetime.now(timezone.utc))
    print("CAPSULE_LEASE",rec["fingerprint"],flush=True)
    # Demonstrate rejection before any provisioning.
    fixture=json.loads((ROOT/"examples/headless-demo.json").read_text())
    bad=json.loads(json.dumps(fixture));bad["components"][0]["permissions"]=["network.egress"]
    try: compile_demo(bad)
    except ValueError: print("CHECK unauthorized_request_rejected",flush=True)
    else: raise AssertionError("unauthorized network request allowed")
    compiled=compile_demo(fixture)
    print("WORLD_PLAN",json.dumps(compiled),flush=True)
    for image in (BUSYBOX,PYTHON):
        print("PULL",image,run("docker","pull",image),flush=True)
    volumes=[]
    observations=[]
    try:
        for o in compiled["operations"]:
            volume="blendr-"+run_id+"-"+o["id"]
            run("docker","volume","create",volume);volumes.append(volume)
            image,start,restore,expected=COMMANDS[o["adapter"]]
            for phase,cmd in (("start",start),("restore",restore)):
                name=volume+"-"+phase
                out=run("docker","run","--name",name,*flags(o,volume),image,*cmd)
                if out!=expected: raise RuntimeError("unexpected application output: "+o["id"])
                observed={"component":o["id"],"phase":phase,"output":out,"image":image,"volume":volume}
                observations.append(observed);print("CAPSULE_OBSERVED",json.dumps(observed),flush=True)
        print("CAPSULE_RECEIPT",json.dumps({"task":task["id"],"revision":revision,
            "observations":observations,"checks":{k:True for k in task["acceptance"]}}),flush=True)
        print("CAPSULE_DEMO_OK",flush=True)
    finally:
        for v in reversed(volumes):
            run("docker","volume","rm",v)
if __name__=="__main__":
    main()
