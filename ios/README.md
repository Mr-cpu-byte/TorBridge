# iOS client roadmap

The current 0.1 Python/Tkinter application is desktop-only and cannot run as an iOS app.

The iOS client must be a separate native SwiftUI application. The intended architecture is:
- SwiftUI screens for connection state, permissions and provider setup.
- A shared, platform-neutral tool contract matching the local MCP tools.
- A separately evaluated Rust/Tor integration (Arti is a candidate, not yet validated for this target).
- iOS networking through APIs and entitlements Apple permits; no system-wide routing assumptions.

Before claiming iOS support, the project must be built and tested with Xcode on a Mac, validate Tor client bootstrap and lifecycle behavior on-device, and review Apple's Network Extension requirements for any VPN-like behavior.

No iOS binary is included in 0.1.
