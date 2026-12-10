import unittest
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
