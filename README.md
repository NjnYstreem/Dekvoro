<div align="center">

<img src="assets/dekvoro-icon.png" alt="Dekvoro logo" width="112" height="112">

# Dekvoro

**Your PC. At your fingertips.**

Turn the phone you already own into a landscape-first control deck.

Performance monitoring · app launcher · media controls · macros

`Windows 10 / 11` &nbsp; `Android` &nbsp; `USB` &nbsp; `v1.2.0 Beta`

[Features](#features) · [Getting started](#getting-started) · [Using the deck](#using-the-deck) · [Troubleshooting](#troubleshooting)

</div>

---

## Overview

Dekvoro turns an Android phone into a dedicated, landscape-first companion for a Windows PC. Connect it over USB to monitor your hardware, launch applications, control music, adjust audio levels and run your own shortcuts.

It uses a lightweight Python companion on Windows and a touch-friendly web interface on the phone. The connection is local: once setup is complete, no Wi-Fi, cloud account, browser extension or public server is required. An optional Android wrapper provides a more immersive experience.

## Features

| | |
| :--- | :--- |
| **System monitoring** | CPU, GPU, RAM, temperatures, VRAM, clock speeds, network traffic, disk activity, uptime and supported fan sensors. |
| **App launcher** | Discover installed Windows apps, create shortcuts and use real application icons or custom images. |
| **Media controls** | Play/pause, previous/next track, playback progress and supported track metadata. |
| **Audio mixer** | Adjust master volume and active Windows audio sessions individually, including mute. |
| **Custom actions** | Configure keyboard shortcuts and resizable, reorderable tiles. |
| **Multi-action macros** | Launch apps, send shortcuts, adjust audio and insert timed delays in a single sequence. |
| **Profiles** | Keep independent gaming, editing, coding or personal layouts and switch automatically by the active app. |
| **Dashboard customization** | Add, hide, resize and reorder monitoring cards and tiles. |
| **Discord controls** | Optional keybinds and an experimental background accessibility mode for supported voice controls. |
| **Ambient mode** | A landscape clock, current track and PC statistics after inactivity. |
| **Backup & restore** | Keep local backups of profiles, layouts, preferences, icons and shortcuts. |

### Three pages. One deck.

| Overview | Media & audio | Custom deck |
| :--- | :--- | :--- |
| Live PC monitoring, app launcher and Discord shortcuts. | Now playing, playback controls and an audio mixer. | Personal shortcuts, app launch tiles and multi-action macros. |

Swipe left or right to navigate, or use the navigation bar. Long-press a tile to customize it.

## Getting started

### Requirements

- Windows 10 or 11 PC
- Android phone and a USB data cable
- Python 3.11 or newer with the Windows Python Launcher
- Internet access on the PC for first-time setup only

### 1. Install the Windows companion

Download the complete project from GitHub (Code → Download ZIP) or clone the repository. Extract it to a permanent folder.

Install [Python](https://www.python.org/downloads/windows/) if needed, then run:

```bat
Setup.bat
```

Setup creates a local Python environment, installs the required packages and downloads Google's official Android Platform Tools.

### 2. Pair your phone

1. Enable Developer options and USB debugging on your Android phone.
2. Connect the phone to your **trusted** PC with a data USB cable.
3. Unlock the phone and approve the USB debugging authorization.
4. Run `PairPhone.bat`, select your device and type `YES` to confirm.
5. Keep the Windows companion running. The deck should open on the phone automatically.

### 3. Start using the deck

After the initial pairing, simply run:

```bat
StartDeck.bat
```

Reconnect your phone by USB. If automatic opening is disabled or fails, run `OpenPhone.bat` while the companion is running.

The phone's address always remains the same:

```text
http://127.0.0.1:8767/
```

**Do not replace it with the PC's Wi-Fi or LAN address.** ADB reverse forwards the local connection through the USB cable. The pairing token is supplied automatically by the companion.

To start the companion automatically when you sign in to Windows, run `InstallStartup.bat`. Use `RemoveStartup.bat` to remove the startup shortcut.

## Using the deck

<details>
<summary><b>Profiles and dashboard layouts</b></summary>

Tap the profile name in the header to create, rename, switch or delete profiles. New profiles can copy the current layout or start with an empty launcher and custom page.

For automatic switching, assign executable names such as `blender.exe` or `code.exe` to a profile. Use **Use active app** to capture the name of the currently active Windows process, then enable automatic switching. Unmatched apps return to the manually selected profile.

Tap **Layout** on the Overview page to add, hide, reorder and resize monitoring cards. Select **Reset layout** to restore the original CPU/GPU/RAM arrangement. Tile widths and order can also be edited separately. The overview automatically packs and shrinks widgets to fit the landscape screen, temporarily using smaller cards if needed. Extra app-launcher tiles are available through the launcher’s previous/next buttons instead of scrolling.

</details>

<details>
<summary><b>Application launcher and custom icons</b></summary>

Long-press a tile or use Edit. Select **Launch PC app**, search installed apps, tap the desired app and save.

If the app is missing from the installed-app list, tap **Add custom location** in the tile editor. A file picker opens on Windows: choose an existing local `.exe`, or paste its complete location into the file name field and click **Open**. The app is registered and selected on the deck automatically; rename the tile if needed and tap **Save**. This also makes portable apps available to custom actions and macros. No application is launched until you tap its saved action.

The picker needs an interactive Windows desktop session and the standard Python Tk component. It times out after two minutes; cancel it on either device if you change your mind. Executable paths remain in the local PC configuration and are not returned to the phone. The API accepts only a request to open the local picker, not arbitrary executable paths or launch arguments.

For advanced configuration or if the file picker is unavailable, use `EditPCConfig.bat`. This opens the local configuration, normally located at:

```text
%LOCALAPPDATA%\Dekvoro\config.json
```

Existing installations upgraded from Ystreem Deck continue using their original local data folder if no new Dekvoro folder exists. The old folder is intentionally preserved.

For example, add the following entry to the existing `apps` object:

```json
{
  "notepad": {
    "name": "Notepad",
    "path": "notepad.exe"
  }
}
```

Use valid JSON and merge the entry into the existing object rather than replacing your whole configuration. Refresh the app list on the deck afterward.

The icon source can be automatic, built-in or custom. Upload an image in a compatible phone browser, or open the PC icon folder, copy a PNG into it and refresh the list. PNGs added manually must be at most 512 × 512 pixels and 180 KB. Unsupported Windows or URI-only app icons fall back to a built-in icon.

</details>

<details>
<summary><b>Keyboard shortcuts and multi-action macros</b></summary>

Choose **Keyboard shortcut** to send a combination such as `CTRL+SHIFT+S` or `WIN+SHIFT+S` to the active Windows session.

Choose **Multi-action** to combine up to eight app launch, shortcut, volume and delay steps. Delays can be between 100 and 3000 ms, with a maximum of eight seconds of total delay.

Macros run sequentially on the companion. The footer shows progress; tap it to request cancellation. A failed step stops the remaining sequence. Completed actions cannot be undone, and a running macro can continue if the phone disconnects. Add a suitable delay after launching an app, but remember that a delay cannot guarantee it has finished loading or gained focus.

</details>

<details>
<summary><b>Discord voice controls (experimental)</b></summary>

Use the Discord desktop application. In Discord, open User Settings → Keybinds and assign the matching combinations below, or choose your own unused combinations.

| Function | Default keybind |
| :--- | :--- |
| Toggle mute | `CTRL+ALT+SHIFT+F9` |
| Toggle deafen | `CTRL+ALT+SHIFT+F10` |
| Toggle screen sharing | `CTRL+ALT+SHIFT+F11` |
| Disconnect voice | `CTRL+ALT+SHIFT+F12` |

Tap the Discord logo on the deck to edit its shortcuts and choose an input method. To record a shortcut directly, select Record Keybind in Discord, then tap the matching deck button.

**Scan code**, **Virtual key** and **Legacy key** send Windows keyboard input; Discord may ignore synthetic input even if physical keybinds work. **Discord UI (no focus)** instead uses a bounded Windows UI Automation worker. It recognizes voice-button labels including keyboard hints, prefers the user's paired Mute/Deafen controls, and supports Invoke, Toggle and legacy accessibility patterns. It keeps the accessibility worker warm and reuses validated control references to avoid rebuilding the entire tree on every tap. The larger Discord buttons show red crossed-out microphone/headphone icons when Discord reports mute/deafen, and reflect manual changes through live status queries. An unavailable state is neutral, not a guessed toggle. Live state requires Discord UI mode; keyboard input cannot verify state. The first scan or a changed Discord view can still take longer. It does not issue a foreground switch or read Discord account tokens. Discord itself may open a normal dialog, such as the screen-sharing picker.

To test voice actions, join a voice channel and keep the Discord desktop window open, not minimized. Screen sharing and disconnect depend on an active voice connection. If the accessibility method fails, tap **Check controls** in the Discord settings or run `DiagnoseDiscord.bat` on Windows. The diagnostic is read-only and reports recognized button counts, provider availability and matching reasons; no chat titles, messages, account tokens or commands are collected.

If Discord exposes no accessibility tree, fully quit the app using its system-tray icon (this leaves any active call) and manually run `EnableDiscordAccessibility.bat`. Confirm the prompt to launch the existing installation with Chromium's session-only accessibility flag. Join voice again, leave the Discord window open but behind your active app, and check the controls again. The helper does not edit Discord, install plugins, terminate processes or change app focus during deck commands. This flag is a compatibility attempt, not a guarantee; the integration remains experimental. If a button is ambiguous or a call times out, no automatic retry is sent.

</details>

<details>
<summary><b>Media and monitoring compatibility</b></summary>

Automatic playback control uses Windows media sessions and verifies supported Play/Pause state changes. It can use a discrete Windows app command when needed, without focusing the media window. No browser extension is required. Seek and metadata depend on the player exposing those capabilities. Other media-control modes are available under Media control settings.

The audio mixer lists currently active Windows audio sessions. Start playback from an app to make its session appear.

CPU frequency is OS-reported. Network rates represent aggregate adapter traffic, and disk activity represents aggregate disk read/write rates. NVIDIA GPU monitoring uses driver utilities; other GPUs may expose Windows performance counters. Optional LibreHardwareMonitor sensors can provide additional temperature, VRAM and fan readings. Unsupported readings display a dash, not simulated values.

</details>

<details>
<summary><b>Ambient mode and backups</b></summary>

Open Settings to enable Ambient mode after 30 seconds, one minute, two minutes or five minutes of inactivity, or open it manually. Tap the display to return to the deck. Keep-awake is a separate setting and depends on the browser or native wrapper.

In Settings → Backup & restore, save a versioned JSON file to:

```text
%LOCALAPPDATA%\Dekvoro\backups\
```

Open the PC folder to keep a copy. Restore from a listed backup to replace the current profiles, layouts, preferences, saved shortcuts and custom icon assets after confirmation. Pairing tokens and local executable paths are excluded; app selections may need to be reconfigured on another PC. Keep backups private because they may contain personal profile names, images and shortcuts.

</details>

## Optional Android app

Download the optional debug APK from the [v1.2.0-beta release](https://github.com/NjnYstreem/Dekvoro/releases/tag/v1.2.0-beta), or build it yourself as described below. The Windows companion is still required. An APK is not required for browser mode.

The web deck works without an APK. The Android wrapper in [`android/`](android/) adds immersive fullscreen, native haptics, a keep-awake flag, landscape orientation and a disconnected/retry screen.

To build it yourself:

1. Open the `android` folder in Android Studio.
2. Use JDK 17, Android SDK Platform 35, Android Gradle Plugin 8.7.3 and a compatible Gradle version (8.9).
3. Build a debug APK and connect your authorized Android device.
4. Run `InstallAndroid.bat` or install the generated APK using Android Studio.
5. Start the Windows companion and run `OpenPhone.bat`.

The companion detects the installed wrapper and opens it instead of the browser. The optional **Android debug build** workflow can also be run manually from Actions. The APK attached to the release is CI-built and debug-signed, not a production-signed release; it may not share the signing key of your existing installation. The Android application ID is preserved. In-place upgrades require the original signing key. Back up your profiles before changes that might erase app data. The source ZIP does not include a precompiled APK, Gradle wrapper or Windows runtime.

## How it works

```mermaid
flowchart LR
    A["Android phone<br/>Landscape web deck or native wrapper"]
    B["USB connection<br/>ADB reverse tunnel"]
    C["Windows companion<br/>127.0.0.1:8767"]
    D["Windows APIs<br/>Hardware · media · audio · input"]
    A <-->|"Paired requests and live state"| B
    B <--> C
    C <--> D
```

The Python companion serves the same interface to the phone's browser or native wrapper. Authenticated local endpoints handle monitoring and control actions. Profiles and interface settings are stored on the phone, while PC configuration, custom icons and explicitly saved backups remain on the Windows PC.

## Project structure

```text
Dekvoro/
├── assets/              # Dekvoro brand mark
├── android/             # Optional Android Studio wrapper
├── web/
│   └── index.html       # Landscape deck interface
├── windows/
│   ├── deck.py          # USB pairing, server and Windows actions
│   ├── deck_extras.py   # Extended metrics, icons and backup validation
│   ├── discord_controls.py # Background accessibility controls
│   ├── app_picker.py    # Locally approved custom executable picker
│   ├── app_icons.ps1    # Installed app icon extraction
│   ├── media_bridge.ps1 # Windows media-session compatibility
│   ├── config.example.json
│   └── requirements.txt
├── tests/               # Python and JavaScript regression tests
├── .github/workflows/   # GitHub Actions CI
├── Setup.bat
├── PairPhone.bat
├── StartDeck.bat
├── SECURITY.md
└── README.md
```

**Tech stack:** Python · JavaScript · HTML/CSS · Android Java · PowerShell · Windows Core Audio · Windows media sessions · ADB

## Troubleshooting

| Problem | What to check |
| :--- | :--- |
| Phone not detected | Use a USB data cable, unlock your phone, confirm the RSA prompt, and run `platform-tools\adb.exe devices -l`. |
| Deck does not open | Keep StartDeck running, reconnect USB, then run OpenPhone. |
| Already paired but disconnected | Stop any duplicate companion instance. Reconnect before pairing again. |
| Port 8767 already in use | Stop the previous companion or application using that port. |
| App does not launch | Refresh the PC app catalog, use Add custom location to select the real executable, or configure it through EditPCConfig. |
| No media metadata / playback failure | Try a Windows media-capable app and run `RepairMedia.bat`; restart the companion. `DiagnoseMedia.bat` reports session capabilities without sending playback commands. |
| Audio mixer is empty | Start audio playback on the PC. |
| Discord error | Test with the desktop app open and an active voice connection; verify matching shortcut bindings. Unsupported accessibility controls or ignored injected input can prevent actions. |
| Temperature, GPU or fan readings missing | Check driver and optional sensor support. Missing readings are displayed as unavailable. |

### Updating an existing installation

Stop the old companion before starting Dekvoro. Extract the complete release to a permanent folder; either merge its contents into your existing installation or run Setup in the new folder. Refresh the existing phone view. The server keeps port 8767, existing browser storage keys, and the Android package ID unchanged. If the old local data directory exists and no new directory has been created, Dekvoro reuses the old config, pairing and backups in place. Old backup files are accepted. Re-run InstallStartup if you previously enabled automatic startup; this also removes the old startup shortcut. Browser-mode updates do not require re-pairing or rebuilding the APK. An in-place Android APK upgrade must be signed with the same signing key as the prior APK.

## Security and privacy

- The companion listens on loopback only and does not need a public server.
- A paired phone and its generated token are required for control requests.
- App launches are restricted to the locally configured/discovered catalog; the phone cannot submit arbitrary executable paths or shell commands.
- Backups omit pairing secrets and local executable paths.
- Run as your normal Windows user, not Administrator.
- Only authorize USB debugging on a computer you trust. Disable debugging or revoke authorization when it is no longer needed.
- Do not expose port 8767 to a LAN or the internet.

See [SECURITY.md](SECURITY.md) for additional guidance. To revoke pairing, stop the companion and run `UnpairPhone.bat`.

## Development and validation

A GitHub Actions workflow runs the cross-platform regression tests on pushes and pull requests. Developers can run the same checks locally from the project root:

```sh
python -m pip install "psutil>=5.9,<8"
python -m unittest discover -s tests -v
node tests/test_web_ui.cjs
```

The v1.2.0 beta release passed 64 Python tests and simulated-DOM JavaScript checks covering API authentication, action validation, macros, backups, icons, profile switching, Discord button identification, cached voice-state reads, status icon ordering, overview packing, launcher pagination, custom executable registration, cancellation, allowlisted launching and media handlers. The beta release workflow also builds the Android wrapper and verifies its signature and manifest before publishing its APK. Device-level Windows UI Automation, native Windows file picker and Android rendering remain unverified without physical testing.

**Beta status:** Windows hardware and driver capabilities, Discord accessibility and native Android rendering require physical device testing. A passing automated test suite is not a guarantee that every third-party app or sensor is supported.

## Contributing

Issues, feedback and feature suggestions are welcome. Before publishing changes, review the staged files and avoid committing private configuration, pairing tokens, Android signing keys, generated builds or personal backups. The included `.gitignore` covers the common local files; review any additional files before pushing.

Dekvoro is distributed under the [MIT License](LICENSE).

See [CHANGELOG.md](CHANGELOG.md) for release history.

---

<div align="center">

**Dekvoro**

Built for the setup you already have.

</div>
