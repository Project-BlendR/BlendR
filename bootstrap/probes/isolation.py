"""Fixed benign isolation probe for the authorized disposable CI environment."""
import json
import os
from pathlib import Path
import subprocess
from datetime import datetime, timezone
from blendr_core.policy import authorize, lease

ROOT = Path(__file__).resolve().parents[2]
IMAGE = "docker.io/library/busybox@sha256:66a6306db78bf2dbf3487f293aa8d6990d8e506fdffab9cc43fe422becf886e4"
# Official image manifest: docker-library/repo-info, busybox:1.37.0-glibc linux/amd64
NAME = "blendr-isolation-probe"
def run(*args):
    print("PROBE:", args[0], args[1], flush=True)
    return subprocess.check_output(args, text=True, timeout=75).strip()

def main():
    if (os.environ.get("GITHUB_ACTIONS") != "true" or
        os.environ.get("GITHUB_REPOSITORY") != "Project-BlendR/BlendR" or
        os.environ.get("GITHUB_REF") != "refs/heads/main" or
        os.environ.get("GITHUB_RUN_ATTEMPT") != "1"):
        raise RuntimeError("probe restricted to initial authorized main CI run")
    task = json.loads((ROOT/"registry/tasks.json").read_text())["tasks"][0]
    provider = json.loads((ROOT/"registry/providers.json").read_text())["providers"][0]
    pre = {"ci-python":"validated"}
    revision = os.environ["GITHUB_SHA"]
    d = authorize(task, provider, "docker-preflight", revision, pre)
    if not d["allowed"]:
        raise RuntimeError(d["reasons"])
    print("PREFLIGHT", json.dumps(d), flush=True)
    print(run("docker", "version"))
    pre["docker-access"] = "observed"
    d = authorize(task, provider, "docker-isolation", revision, pre)
    record = lease(d, datetime.now(timezone.utc))
    print("LEASE", record["fingerprint"], record["expires"].isoformat(), flush=True)
    print(run("docker", "pull", IMAGE))
    print("IMAGE_ID", run("docker", "image", "inspect", "--format", "{{.Id}}", IMAGE))
    command = r'''
set -eu
test "$(id -u)" = 65534
echo CHECK nonroot
test "$(awk '/^CapEff:/ {print $2}' /proc/self/status)" = 0000000000000000
echo CHECK no_effective_capabilities
test "$(awk '/^NoNewPrivs:/ {print $2}' /proc/self/status)" = 1
echo CHECK no_new_privileges
test "$(ls /sys/class/net)" = lo
echo CHECK loopback_only
awk '$2=="/" {n=split($4,a,",");for(i=1;i<=n;i++)if(a[i]=="ro")ok=1} END{exit !ok}' /proc/mounts
echo CHECK readonly_root
test "$(cat /sys/fs/cgroup/memory.max)" = 67108864
test "$(cat /sys/fs/cgroup/pids.max)" = 32
test "$(cat /sys/fs/cgroup/cpu.max)" = "50000 100000"
echo CHECK cgroup_limits
echo BLENDR_ISOLATION_OK
'''
    created = False
    try:
        cid = run("docker", "create", "--name", NAME, "--network", "none",
                  "--user", "65534:65534", "--read-only", "--cap-drop", "ALL",
                  "--security-opt", "no-new-privileges:true", "--memory", "64m",
                  "--memory-swap", "64m", "--cpus", "0.5", "--pids-limit", "32",
                  "--pull", "never", IMAGE, "sh", "-c", command)
        created = True
        config = json.loads(run("docker", "inspect", cid))[0]
        host = config["HostConfig"]
        assert host["NetworkMode"] == "none" and host["ReadonlyRootfs"]
        assert host["Privileged"] is False and not config["Mounts"]
        assert host["Memory"] == 67108864 and host["NanoCpus"] == 500000000 and host["PidsLimit"] == 32
        print("OBSERVED_HOST_CONFIG", json.dumps({k:host[k] for k in
              ("NetworkMode","ReadonlyRootfs","Privileged","Memory","NanoCpus","PidsLimit","CapDrop","SecurityOpt")}), flush=True)
        result = run("docker", "start", "-a", cid)
        print(result, flush=True)
        assert "BLENDR_ISOLATION_OK" in result.splitlines()
        state = json.loads(run("docker", "inspect", cid))[0]["State"]
        assert state["ExitCode"] == 0
        print("RECEIPT", json.dumps({"task":"task-ci","revision":revision,"executor":"github-hosted-linux",
              "source":"github-actions-run-"+os.environ["GITHUB_RUN_ID"],
              "image":IMAGE,"checks":{k:True for k in task["acceptance"]}}), flush=True)
    finally:
        if created:
            print(run("docker", "rm", "-f", NAME))

if __name__ == "__main__":
    main()
