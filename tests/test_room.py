import unittest
from types import SimpleNamespace
from blendr_core.room import gateway_config
from blendr_core.room import scene_from_intent, validate_action
class RoomInputTests(unittest.TestCase):
    def test_scene(self):
        self.assertEqual(scene_from_intent("An orbital research station around Saturn"),"orbital")
        self.assertEqual(scene_from_intent("An underwater lab"),"ocean")
        self.assertEqual(scene_from_intent("A forest"),"forest")
    def test_unknown_or_ambiguous(self):
        for x in ("", "a city", "a forest on Saturn"):
            with self.assertRaises(ValueError): scene_from_intent(x)
    def test_allowed(self):
        self.assertEqual(validate_action({"action":"python","n":100}),("python",100))
        self.assertEqual(validate_action({"action":"web","note":"Hello $(uname)"}),("web","Hello $(uname)"))
    def test_denied(self):
        for x in ({"action":"shell","command":"id"},{"action":"python","n":True},
                  {"action":"python","n":10001},{"action":"web","note":"a\nb"},
                  {"action":"terminal","extra":1},{"action":"web","note":"x"*161},[]):
            with self.assertRaises(ValueError): validate_action(x)

class GatewayTests(unittest.TestCase):
    def args(self,**changes):
        values={"bind":"127.0.0.1","tls_cert":None,"tls_key":None,"hostname":None,"token_file":None,"port":8766}
        values.update(changes);return SimpleNamespace(**values)
    def test_default_loopback(self):
        self.assertEqual(gateway_config(self.args()),(None,None,None))
    def test_plain_lan_denied(self):
        with self.assertRaisesRegex(ValueError,"non-loopback"):gateway_config(self.args(bind="192.168.1.2"))
    def test_partial_tls_denied(self):
        with self.assertRaisesRegex(ValueError,"all required"):gateway_config(self.args(tls_cert="cert"))
    def test_wildcard_public_denied(self):
        for addr in ("0.0.0.0","8.8.8.8"):
            with self.assertRaisesRegex(ValueError,"RFC1918"):gateway_config(self.args(bind=addr,tls_cert="cert",tls_key="key",hostname="host",token_file="token"))

class DesktopLayoutTests(unittest.TestCase):
    def test_valid_layout(self):
        self.assertEqual(validate_action({"action":"layout","role":"python","layout":{"x":1,"y":.5,"scale":1.2}}),
                         ("layout",("python",{"x":1,"y":.5,"scale":1.2})))
        self.assertEqual(validate_action({"action":"reset-layout"}),("reset-layout",None))
    def test_invalid_layout(self):
        for x in (True,float("nan"),float("inf"),4,10**400):
            with self.assertRaises(ValueError):
                validate_action({"action":"layout","role":"python","layout":{"x":x,"y":0,"scale":1}})
        with self.assertRaises(ValueError):
            validate_action({"action":"layout","role":"host","layout":{"x":0,"y":0,"scale":1}})
