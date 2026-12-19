# Dekvoro v1.2.0-beta

**Your PC. At your fingertips.**

The first public beta of Dekvoro, a USB-connected Android control deck for Windows. The project is distributed under the MIT license.

## What's included
- Landscape-first live PC monitoring, app launcher, media controls and per-app audio mixer.
- No-focus Discord accessibility controls with mute/deafen indicators.
- Custom shortcuts, macros, profiles, app icons and backup/restore.
- Local picker for missing or portable applications.
- Original Dekvoro branding, launcher icon and clean dashboard.

## Downloads
- `Dekvoro_v1.2.0_Beta_Full_Source.zip` — full Windows companion and Android source, with setup scripts.
- `Dekvoro_v1.2.0-beta_debug.apk` — optional Android wrapper. It is a CI-built, debug-signed APK, not a production-signed or Play Store build.
- `SHA256SUMS.txt` — integrity hashes for both downloads. On Windows, verify with `Get-FileHash -Algorithm SHA256 <file>` and compare with the listed value.

## Getting started
Extract the source ZIP on the PC, read the README, and run Setup.bat followed by PairPhone.bat. Only enable USB debugging on a device and PC you trust. Run StartDeck.bat for subsequent sessions. The Android APK is optional; the existing browser deck works without it.

The APK keeps the earlier Android package ID. An in-place upgrade requires the same signing key; the CI debug signature may differ. Back up deck profiles before making any change that could erase Android app data. If an upgrade is rejected, use the existing installation or rebuild with the same signing key rather than uninstalling blindly.

## Verification and known limitations
The release workflow runs the automated Python and JavaScript tests, builds the APK, checks the debug signature and manifest, and verifies asset checksums before publishing. Actual Windows and Android device testing remains outstanding. Hardware monitoring, Discord accessibility and media compatibility vary with drivers and application versions. This is a pre-release, not a guarantee of stable operation on every device.

Private PC configuration, pair tokens, signing keys, personal backups, third-party binaries and virtual environments are not included in the source ZIP.
