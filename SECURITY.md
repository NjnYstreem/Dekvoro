# Security

Dekvoro is designed for a trusted Windows PC and one paired Android phone connected over USB. It binds only to loopback and uses the ADB reverse tunnel and a per-device token. Do not expose port 8767 to the internet or forward it to a LAN. Do not run as Administrator.

Keep your Windows configuration, pairing file, Android signing keys and backups out of public repositories. Backups omit the pairing token and executable paths, but may contain personal profile names, keyboard shortcuts and custom images. Custom app registration requires choosing an existing executable on the Windows desktop; the phone cannot submit a path or command line for registration. The host keeps executable paths in the local configuration and exposes only registered app IDs and display names. The picker never launches a program during registration. A macro deliberately performs keyboard, app and audio actions on your PC; only create and restore sequences you trust. Macro cancellation is between steps, not an undo operation.

If pairing data is accidentally published, remove it from public history and run UnpairPhone.bat then PairPhone.bat to generate a new token. Report security issues privately to the repository maintainer before public disclosure when possible.

This is beta software. Windows media and accessibility support depend on the app, driver and user session; unsupported sensors display unavailable values rather than invented measurements.
