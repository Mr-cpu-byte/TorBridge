import unittest

from torbridge.gui import TorBridgeWindow


class _FakeStore:
    def get_control_request(self, request_id):
        return {"request_id": request_id, "status": "pending"}


class _FakeStatus:
    def __init__(self):
        self.value = None

    def set(self, value):
        self.value = value


class _FakeRoot:
    def __init__(self):
        self.scheduled = []

    def after(self, delay, callback):
        self.scheduled.append((delay, callback))


class GuiControlPollingTests(unittest.TestCase):
    def test_control_polling_stops_after_bounded_wait(self):
        window = object.__new__(TorBridgeWindow)
        window.store = _FakeStore()
        window.root = _FakeRoot()
        window.activity_status = _FakeStatus()
        window._pending_controls = {"request-1"}

        window._poll_control_request("request-1", "pause", attempts=200)

        self.assertIn("Keine Rückmeldung", window.activity_status.value)
        self.assertEqual(window.root.scheduled, [])
        self.assertNotIn("request-1", window._pending_controls)


if __name__ == "__main__":
    unittest.main()
