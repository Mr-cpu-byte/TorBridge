import unittest

from torbridge.mcp import load_research_app_html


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

    def test_app_has_user_control_to_cancel_only_the_run(self):
        html = load_research_app_html()
        self.assertIn("research_run_control", html)
        self.assertIn('action: "cancel"', html)


if __name__ == "__main__":
    unittest.main()
