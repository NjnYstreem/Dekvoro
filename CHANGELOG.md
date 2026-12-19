# Changelog

## v1.2.0-beta — first public Dekvoro release

- New Dekvoro identity, original logo, browser favicon and Android adaptive launcher icon.
- Removed the dashboard's bottom-right version label.
- Landscape overview fits its available space; extra launcher apps use pagination.
- Portable and missing apps can be registered through a locally approved Windows executable picker.
- Persistent, no-focus Discord accessibility worker, live mute/deafen indicators and larger controls.
- Profiles, macros, backup/restore, Windows media controls and per-app audio mixer.
- Existing pairings, phone layouts, the Android package ID and old backups remain compatible.

### Validation and limitations

The cross-platform regression suite exercises the HTTP API and simulated UI logic. Physical Windows/Android testing is still needed for third-party accessibility providers, media sessions, native pickers, APK rendering and hardware sensors. The public source does not include a prebuilt APK, private signing keys, Python environment or ADB binaries.
