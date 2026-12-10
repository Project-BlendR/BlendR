import unittest
from unittest.mock import patch
from types import SimpleNamespace
from pathlib import Path
import tempfile
import os
from blendr_core.room import state_tag,envelope,lite_page,lite_action,gateway_config
from blendr_core.access import Client,origin_of
from urllib.parse import urlencode

class AccessTests(unittest.TestCase):
    def test_revision_stable_and_content_sensitive(self):
        self.assertEqual(state_tag({"a":1,"b":2}),state_tag({"b":2,"a":1}))
        self.assertNotEqual(state_tag({"a":1}),state_tag({"a":2}))
    def test_envelope(self):
        e=envelope({"scene":"forest"})
        self.assertEqual(e["protocol"],"blendr.access/1")
        self.assertEqual(e["revision"],state_tag(e["state"]))
    def test_lite_escaping(self):
        s={"scene":"forest","terminal":"1","python":"45","web":"<script>bad</script>"}
        page=lite_page(envelope(s),"secret").decode()
        self.assertIn("&lt;script&gt;bad&lt;/script&gt;",page)
        self.assertNotIn("<script",page)
    def test_lite_action(self):
        rev="a"*64
        raw=urlencode({"csrf":"secret","revision":rev,"action":"python","n":"123"}).encode()
        self.assertEqual(lite_action(raw,"secret"),({"action":"python","n":123},rev))
        with self.assertRaises(PermissionError):lite_action(raw,"other")
        with self.assertRaises(ValueError):lite_action(raw+b"&n=456","secret")
    def test_origins(self):
        self.assertEqual(origin_of("http://127.0.0.1:8766/"),"http://127.0.0.1:8766")
        self.assertEqual(origin_of("https://room.example.org"),"https://room.example.org")
        for url in ("http://192.168.1.2:8766","https://user:pass@room.example.org","https://host/path","file:///etc/passwd"):
            with self.assertRaises(ValueError):origin_of(url)
        with self.assertRaises(ValueError):Client("http://localhost:8766","secret")
    def test_overlay_requires_explicit_permission(self):
        args=SimpleNamespace(bind="100.64.1.2",tls_cert="cert",tls_key="key",hostname="room.example.org",
                             token_file="token",port=8766,allow_overlay=False)
        with self.assertRaisesRegex(ValueError,"RFC1918"):gateway_config(args)
        args.allow_overlay=True
        if os.name=="nt":
            with self.assertRaisesRegex(ValueError,"Linux"):gateway_config(args)
        else:
            with tempfile.TemporaryDirectory() as tmp:
                args.token_file=Path(tmp)/"token";args.token_file.write_text("x"*43);args.token_file.chmod(0o600)
                with patch("blendr_core.room.ssl.SSLContext") as ctx:
                    result=gateway_config(args)
                    self.assertEqual(result[1],"https://room.example.org:8766")
                    ctx.return_value.load_cert_chain.assert_called_once()
