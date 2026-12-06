"""Guard: no doc may route mounting Kit to another agent (Brendon 2026-10-25)."""
import pathlib, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]

class MountNeverHandoff(unittest.TestCase):
    def test_load_kit_plain_mount(self):
        t = (ROOT / "LOAD_KIT.md").read_text()
        self.assertIn("Never hand mounting to another agent", t)
        self.assertIn("If a step truly cannot run", t)
        self.assertNotIn("Repository development still follows", t)

    def test_routing_docs_exempt_mounting(self):
        b = (ROOT / "CONTRIBUTING.md").read_text()
        step0 = b.split("## Load deeper context only when relevant", 1)[0]
        self.assertIn("Mounting Kit is exempt", step0)
        a = (ROOT / "coordination/AGENTS_AND_TOOLS.md").read_text()
        self.assertIn("[LOAD_KIT.md](../LOAD_KIT.md) directly", a)
        self.assertIn("not a mounting prerequisite", a)
        self.assertIn("[COORDINATION.md](../COORDINATION.md)", a)

    def test_gpt_instructions_forbid_handoff(self):
        t = (ROOT / "docs/CUSTOM_GPT_SETUP.md").read_text()
        self.assertIn("never hand mounting to another agent", t)
        self.assertNotIn("resolve the missing build", t)

if __name__ == "__main__":
    unittest.main()
