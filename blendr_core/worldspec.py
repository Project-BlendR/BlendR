"""First Light WorldSpec v0.1, standard-library port of the original planner."""
import argparse
import hashlib
import json
import re
from pathlib import Path

def demand(ok, message):
    if not ok:
        raise ValueError(message)

def keys(value, expected):
    demand(isinstance(value, dict) and set(value)==set(expected), "invalid object fields")

def ident(value):
    return isinstance(value,str) and re.fullmatch(r"[a-z][a-z0-9-]{0,62}",value) is not None

def integer(value, minimum):
    return type(value) is int and value>=minimum

def strings(values, valid):
    return isinstance(values,list) and all(valid(v) for v in values) and len(values)==len(set(values))

def validate(world):
    keys(world, ("apiVersion","kind","metadata","environment","components"))
    demand(world["apiVersion"]=="blendr.dev/v0.1" and world["kind"]=="World","unsupported version/kind")
    m,e=world["metadata"],world["environment"]
    keys(m,("id","revision")); keys(e,("mode","description"))
    demand(ident(m["id"]) and integer(m["revision"],1),"invalid metadata")
    demand(e["mode"] in ("headless","spatial") and isinstance(e["description"],str) and len(e["description"])<=4096,"invalid environment")
    items=world["components"]
    demand(isinstance(items,list) and 1<=len(items)<=64,"invalid component count")
    for i in items:
        keys(i,("id","capability","dependsOn","interface","state","permissions","resources"))
        demand(ident(i["id"]) and ident(i["capability"]),"invalid component identifier")
        demand(strings(i["dependsOn"],ident),"invalid dependencies")
        demand(i["interface"] in ("surface","terminal","api","spatial"),"invalid interface")
        demand(i["state"] in ("ephemeral","persistent"),"invalid state")
        demand(strings(i["permissions"],lambda x:x=="network.egress"),"invalid permissions")
        keys(i["resources"],("cpuMillis","memoryMiB"))
        demand(integer(i["resources"]["cpuMillis"],1) and integer(i["resources"]["memoryMiB"],16),"invalid resources")

def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()

def plan(world, registry, policy):
    """Registry and policy are trusted operator inputs; world is untrusted intent."""
    validate(world)
    items=world["components"]
    nodes={i["id"]:i for i in items}
    demand(len(nodes)==len(items),"Duplicate component ID")
    totals={k:sum(i["resources"][k] for i in items) for k in ("cpuMillis","memoryMiB")}
    for k,v in totals.items():
        demand(integer(policy[k],1) and v<=policy[k],"World exceeds "+k+" budget")
    for k,i in nodes.items():
        cap=registry.get(i["capability"])
        demand(bool(cap),k+": unknown capability")
        demand(i["interface"] in cap["interfaces"],k+": incompatible interface")
        demand(i["state"]!="persistent" or cap["persistent"] is True,k+": persistence unsupported")
        demand(set(i["permissions"]) <= set(cap["permissions"]) & set(policy["allowedPermissions"]),k+": permission denied")
        demand(set(i["dependsOn"])<=nodes.keys(),k+": missing dependency")
    order,remaining=[],set(nodes)
    while remaining:
        ready=sorted(k for k in remaining if set(nodes[k]["dependsOn"])<=set(order))
        demand(bool(ready),"Dependency cycle")
        order.extend(ready);remaining.difference_update(ready)
    operations=[]
    for k in order:
        i=nodes[k]
        operations.append({"op":"ensure_component","id":k,"adapter":registry[i["capability"]]["adapter"],
            "capability":i["capability"],"dependsOn":i["dependsOn"],"interface":i["interface"],
            "permissions":i["permissions"],"resources":i["resources"],
            "volumeKey":world["metadata"]["id"]+"/"+k if i["state"]=="persistent" else None})
    return {"status":"planned-not-executed","world":world["metadata"],
        "inputsSha256":hashlib.sha256(canonical([world,registry,policy])).hexdigest(),
        "resources":totals,"operations":operations}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("world",type=Path);p.add_argument("--registry",type=Path,required=True);p.add_argument("--policy",type=Path,required=True)
    a=p.parse_args()
    try:
        print(json.dumps(plan(*(json.loads(x.read_text()) for x in (a.world,a.registry,a.policy))),indent=2))
    except (ValueError,KeyError,TypeError) as e:
        p.exit(1,"Planning rejected: "+str(e)+"\n")
if __name__=="__main__":
    main()
