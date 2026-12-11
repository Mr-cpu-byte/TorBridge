import unittest
from torbridge.safety import validate_target_url, extract_readable_text

class SafetyTests(unittest.TestCase):
    def test_accepts_public_https_url(self):
        self.assertEqual(validate_target_url("https://docs.python.org/").hostname, "docs.python.org")
    def test_rejects_non_http_schemes(self):
        with self.assertRaises(ValueError):
            validate_target_url("file:///etc/passwd")
    def test_rejects_credentials(self):
        with self.assertRaises(ValueError):
            validate_target_url("https://user:pass@docs.python.org/")
    def test_rejects_local_and_private_destinations(self):
        for url in ("http://localhost/", "http://127.0.0.1/", "http://192.168.1.10/", "http://router.local/"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_target_url(url)
    def test_rejects_onion_addresses(self):
        with self.assertRaises(ValueError):
            validate_target_url("http://exampleexampleexample.onion/")
    def test_rejects_unusual_ports(self):
        with self.assertRaises(ValueError):
            validate_target_url("https://docs.python.org:8443/")
    def test_extracts_text_without_scripts_or_styles(self):
        result = extract_readable_text("<h1>Hello</h1><script>alert(1)</script><p>World</p><style>.x{}</style>")
        self.assertIn("Hello", result)
        self.assertIn("World", result)
        self.assertNotIn("alert", result)
        self.assertNotIn(".x", result)
