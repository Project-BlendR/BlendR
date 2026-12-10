import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from blendr_core import launch
from blendr_core.room import lock_room

class LaunchTests(unittest.TestCase):
    @patch.dict(os.environ,{},clear=True)
    @patch("blendr_core.launch.run")
    def test_local_linux_engine(self,run):
        run.side_effect=["unix:///var/run/docker.sock","linux/x86_64"]
        launch.check_local_engine()
    @patch.dict(os.environ,{"DOCKER_HOST":"npipe:////./pipe/docker_engine"},clear=True)
    @patch("blendr_core.launch.run")
    def test_local_windows_pipe(self,run):
        run.return_value="linux/amd64"
        launch.check_local_engine()
    @patch.dict(os.environ,{"DOCKER_HOST":"ssh://remote"},clear=True)
    def test_remote_denied(self):
        with self.assertRaisesRegex(ValueError,"local"):launch.check_local_engine()
    @patch.dict(os.environ,{"DOCKER_HOST":"unix:///var/run/docker.sock"},clear=True)
    @patch("blendr_core.launch.run",return_value="windows/amd64")
    def test_wrong_container_mode_denied(self,run):
        with self.assertRaisesRegex(ValueError,"Linux-container"):launch.check_local_engine()
    def test_lock_excludes_other_process_and_releases(self):
        with tempfile.TemporaryDirectory() as tmp:
            name=str(Path(tmp)/"room.lock")
            script="from blendr_core.room import lock_room; import sys; f=open(sys.argv[1],'a+'); lock_room(f); f.close()"
            with open(name,"a+") as f:
                lock_room(f)
                blocked=subprocess.run([sys.executable,"-c",script,name],capture_output=True,timeout=10)
                self.assertNotEqual(blocked.returncode,0)
            allowed=subprocess.run([sys.executable,"-c",script,name],capture_output=True,timeout=10)
            self.assertEqual(allowed.returncode,0,allowed.stderr.decode(errors="replace"))

    @patch.dict(os.environ,{"DOCKER_CONTEXT":"remote","DOCKER_HOST":"unix:///var/run/docker.sock"},clear=True)
    @patch("blendr_core.launch.run",return_value="ssh://remote")
    def test_context_precedes_host(self,run):
        with self.assertRaisesRegex(ValueError,"local"):launch.check_local_engine()
        self.assertEqual(run.call_args.args[-1],"remote")
