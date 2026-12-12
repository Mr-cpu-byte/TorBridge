import importlib.util
import tempfile
import unittest

from torbridge.mcp import build_sdk_server, load_research_app_html


class ResearchAppTests(unittest.TestCase):
    def test_app_uses_mcp_apps_bridge_and_live_status_polling(self):
        html = load_research_app_html()
        self.assertIn("ui/initialize", html)
        self.assertIn("ui/notifications/initialized", html)
        self.assertIn("research_run_status", html)
        self.assertIn("tools/call", html)
        self.assertIn("setTimeout", html)

    def test_app_renders_untrusted_source_text_safely(self):
        html = load_research_app_html()
        self.assertIn("textContent", html)
        self.assertNotIn("innerHTML", html)
        self.assertNotIn("<script src=", html.lower())

    def test_app_has_pause_resume_cancel_controls_for_selected_run(self):
        html = load_research_app_html()
        self.assertIn("research_run_control", html)
        self.assertIn('controlRun("pause")', html)
        self.assertIn('controlRun("resume")', html)
        self.assertIn('controlRun("cancel")', html)
        self.assertIn("arguments: { run_id: runId, action }", html)

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "MCP Python SDK is installed by CI")
    def test_sdk_server_constructs_with_registered_apps_resource(self):
        with tempfile.TemporaryDirectory() as data_dir:
            server = build_sdk_server(data_dir=data_dir)
        self.assertIsNotNone(server)


if __name__ == "__main__":
    unittest.main()
