import unittest

from torbridge.tor.status import (
    BootstrapState,
    BootstrapStatus,
    ProcessState,
    RpcState,
    SocksState,
    TorStatus,
)


class BootstrapStatusTests(unittest.TestCase):
    def test_maps_ready_rpc_payload(self):
        status = BootstrapStatus.from_rpc_payload(
            {"ready": True, "fraction": 1.0, "blocked": None}
        )
        self.assertEqual(status.state, BootstrapState.READY)
        self.assertEqual(status.fraction, 1.0)
        self.assertIsNone(status.blocked_reason)

    def test_maps_bootstrapping_rpc_payload(self):
        status = BootstrapStatus.from_rpc_payload(
            {"ready": False, "fraction": 0.42, "blocked": None}
        )
        self.assertEqual(status.state, BootstrapState.BOOTSTRAPPING)
        self.assertEqual(status.fraction, 0.42)

    def test_maps_blocked_rpc_payload(self):
        status = BootstrapStatus.from_rpc_payload(
            {"ready": False, "fraction": 0.0, "blocked": "directory unavailable"}
        )
        self.assertEqual(status.state, BootstrapState.BLOCKED)
        self.assertEqual(status.blocked_reason, "directory unavailable")

    def test_rejects_malformed_rpc_payloads(self):
        invalid_payloads = (
            {},
            {"ready": "yes", "fraction": 0.5, "blocked": None},
            {"ready": False, "fraction": True, "blocked": None},
            {"ready": False, "fraction": 1.2, "blocked": None},
            {"ready": False, "fraction": 0.5, "blocked": 17},
        )
        for payload in invalid_payloads:
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                BootstrapStatus.from_rpc_payload(payload)


class TorStatusTests(unittest.TestCase):
    def test_socks_handshake_alone_never_means_tor_is_ready(self):
        status = TorStatus(
            process_state=ProcessState.STOPPED,
            rpc_state=RpcState.UNAVAILABLE,
            bootstrap=BootstrapStatus(BootstrapState.UNKNOWN),
            socks_state=SocksState.READY,
        )
        self.assertFalse(status.is_ready)

    def test_ready_requires_all_four_layers(self):
        ready = TorStatus(
            process_state=ProcessState.RUNNING,
            rpc_state=RpcState.READY,
            bootstrap=BootstrapStatus(BootstrapState.READY, fraction=1.0),
            socks_state=SocksState.READY,
        )
        self.assertTrue(ready.is_ready)

        incomplete = (
            TorStatus(ProcessState.STOPPED, RpcState.READY,
                      BootstrapStatus(BootstrapState.READY, 1.0), SocksState.READY),
            TorStatus(ProcessState.RUNNING, RpcState.UNAVAILABLE,
                      BootstrapStatus(BootstrapState.READY, 1.0), SocksState.READY),
            TorStatus(ProcessState.RUNNING, RpcState.READY,
                      BootstrapStatus(BootstrapState.BOOTSTRAPPING, 0.5), SocksState.READY),
            TorStatus(ProcessState.RUNNING, RpcState.READY,
                      BootstrapStatus(BootstrapState.READY, 1.0), SocksState.UNAVAILABLE),
        )
        for status in incomplete:
            with self.subTest(status=status):
                self.assertFalse(status.is_ready)


if __name__ == "__main__":
    unittest.main()
