<div align="center">

# 🚘 TS18 Launcher

### A lightweight dashboard for Android car head units

A free, open-source Android launcher designed for driving, with integrated navigation, music, radio and customisable app shortcuts.

[![Latest Release](https://img.shields.io/github/v/release/cbkii/ts-theme?label=Latest%20Release&color=blue)](https://github.com/cbkii/ts-theme/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/cbkii/ts-theme/total?color=brightgreen)](https://github.com/cbkii/ts-theme/releases)
![Android](https://img.shields.io/badge/Android-10+-3DDC84?logo=android&logoColor=white)
![Device](https://img.shields.io/badge/Topway-TS18-blue)
[![Licence](https://img.shields.io/badge/Licence-Apache%202.0-orange)](LICENSE)

### [⬇️ Download latest APK](https://github.com/cbkii/ts-theme/releases/latest)

[📖 Documentation](docs/README.md) · [📦 All releases](https://github.com/cbkii/ts-theme/releases) · [🐛 Report an issue](https://github.com/cbkii/ts-theme/issues)

</div>

---

## 🚗 About

TS18 Launcher brings your most frequently used driving apps and controls together on one screen.

View your map, control music, change radio stations and open your favourite apps from a simple, customisable dashboard.

Designed primarily for **Topway TS18 Android head units**, with a focus on responsiveness, offline functionality and ease of use.

Originally developed as a custom DoFun theme, the project has evolved into an independent Android launcher that can be installed alongside your original Home screen.

## ✨ Features

### 🚘 Dashboard

- Clean landscape interface with large touchscreen controls.
- Dedicated navigation area and media controls.
- Adjustable sidebar position for left-hand and right-hand drive vehicles.
- Separate music and radio controls.
- Current song or station information and date.
- Quick access to installed apps and settings.

### 🗺️ Navigation

- Display a compatible navigation app directly on the dashboard.
- Open navigation in full-screen mode.
- Automatically prepare navigation when the launcher starts.
- Return to the dashboard while keeping navigation active.
- Retry or open navigation in full screen if the dashboard map is unavailable.
- Dedicated integration with Organic Maps In-Car.

### 🎵 Music and radio

- Play, pause and skip tracks from the dashboard.
- Change radio stations using dedicated controls.
- Display available song, artist and station information.
- Open your selected music or radio app directly.
- Prepare compatible music apps in the background.
- Switch between music and radio without unnecessary interruptions.

The launcher controls your existing media apps. Your selected music and radio apps manage playback.

### 📱 Apps and shortcuts

- Five-column app drawer with installed application icons.
- Search apps using text or voice.
- Choose between three and six Home screen shortcuts.
- Hide Home screen shortcuts entirely if preferred.
- Configure five additional app drawer shortcuts.
- Choose shortcut apps and icons independently.

### 🎨 Appearance

- Day and night themes.
- Automatic switching at your preferred times.
- Ten selectable accent colours.
- Adjustable sidebar position.
- Interchangeable music and radio control positions.
- Original application icons or alternative dashboard icons.

### ⚡ Performance and privacy

- Lightweight installation with minimal dependencies.
- Offline operation without an account.
- No advertising, tracking or remote analytics.
- Settings stored locally on your device.
- Optional local diagnostics.
- Settings backup and restoration.

---

## 📥 Installation

| Requirement | Details |
|---|---|
| Operating system | Android 10 or newer |
| Primary device | Topway TS18 |
| Target display | 1280 × 720 landscape |
| Package name | `com.cbkii.ts18launcher` |
| Root access | Optional for basic use |
| Internet connection | Not required by the launcher |
| Companion apps | Optional |

### Getting started

1. Download the [latest APK](https://github.com/cbkii/ts-theme/releases/latest).
2. Install the APK and open TS18 Launcher.
3. Follow the optional setup guide.
4. Select your navigation, music and radio apps.
5. Test the dashboard and configure your shortcuts.
6. Select TS18 Launcher as your default Home app when ready.

You can skip setup and return to it later from Settings.

> [!TIP]
> You only need the APK for a normal installation. Additional installation tools are intended for advanced users.

> [!IMPORTANT]
> Keep your original launcher installed and enabled. This allows you to return to your previous Home screen if needed.

### ⚙️ Recommended setup

| Setting | Recommended starting value |
|---|---|
| Navigation app | Organic Maps In-Car |
| Music app | Auxio-TS |
| Radio app | NavRadio+ |
| Navigation display | Fullscreen only, or Native window on compatible rooted devices |
| Sidebar position | Driver side |
| Home shortcuts | 4 |
| Media control priority | Follow active media |
| Appearance | Scheduled |
| Day starts | 07:00 |
| Night starts | 19:00 |

---

## 🗺️ Navigation modes

Choose your preferred mode under **Settings → Home screen → Navigation display**.

| Mode | Description |
|---|---|
| **Native navigation window** | Displays a compatible navigation app inside the dashboard alongside launcher controls. |
| **Fullscreen only** | Opens your navigation app in its normal full-screen view. |

The dashboard navigation window is an experimental feature designed for compatible rooted TS18 devices.

**Organic Maps In-Car** is the recommended navigation app. Other navigation apps may work, although compatibility varies.

Use **Fullscreen only** if your device does not support dashboard navigation or if root access is unavailable.

## 🔗 Companion apps

TS18 Launcher works independently or alongside these projects.

| App | Features |
|---|---|
| [🗺️ Organic Maps In-Car](https://github.com/cbkii/organicmaps) | Offline maps, driving navigation, dashboard map integration and voice guidance. |
| [🎵 Auxio-TS](https://github.com/cbkii/Auxio-TS) | Local music playback, dashboard controls and automatic music volume adjustment during navigation. |
| 📻 NavRadio+ | Compatible radio controls and available station information. |

Other Android navigation and media apps can also be selected. Available controls depend on the individual app and device firmware.

### 🔊 Navigation and music

When using Organic Maps In-Car and Auxio-TS together, music automatically lowers during spoken directions and returns to its previous volume afterwards.

- Adjust voice guidance volume in **Organic Maps In-Car**.
- Adjust music volume during directions in **Auxio-TS**.

The launcher does not change your device's main audio settings.

---

## 🔐 Permissions and root access

Most launcher features work without root.

Some optional features require additional permissions.

| Permission | Purpose |
|---|---|
| Default Home app | Open TS18 Launcher when Android starts or the Home button is pressed. |
| Notification access | Read playback information and control media apps that require this permission. |
| Display over other apps | Hide supported radio apps while they prepare for playback. |
| Location | Help identify local radio stations using offline reference data. |
| Root access | Enable advanced navigation window management and optional system integration. |

Permissions can be managed through Android Settings.

## 💾 Backup and recovery

### Back up your settings

Open **Settings → Advanced → Backup & reset**.

- **Export settings** saves your configuration to a file.
- **Import settings** restores a previously saved configuration.
- **Reset settings** restores the default launcher configuration.

Backups include app selections, shortcuts, layout, appearance and supported media preferences.

Android permissions and your default Home app selection are managed separately.

### Return to your original launcher

1. Open **Settings → Advanced → Home & recovery**.
2. Select **Default Home app**.
3. Choose your original launcher in Android Settings.

You can also select **Disable launcher as Home** to keep TS18 Launcher installed without using it as your default Home screen.

---

## ℹ️ Compatibility

Development focuses on the Topway TS18 running Android 10 with a 1280 × 720 landscape display.

Other Android head units may work, but compatibility has not been confirmed.

Some features depend on the manufacturer firmware and installed applications.

- Dashboard navigation requires compatible window management.
- Music and radio controls depend on the selected apps.
- Voice search requires an installed speech recognition service.
- Startup and ignition sleep behaviour may vary between devices.
- Original vehicle functions remain managed by the head unit.

The original DoFun theme has been retired. Current releases contain the standalone launcher.

## 🔧 Troubleshooting

| Problem | Suggested solution |
|---|---|
| Map does not appear | Check the selected navigation app and try Fullscreen only. |
| Music controls do not respond | Check the selected music app and notification access. |
| Radio controls do not respond | Confirm that your radio app supports external controls. |
| Voice search is unavailable | Check that a speech recognition service is installed. |
| Incorrect app opens | Review the assigned app in Home screen settings. |
| Launcher does not open automatically | Check your default Home app in Android Settings. |
| Settings need restoring | Import a backup or reset the launcher settings. |

Additional troubleshooting information is available under **Settings → Advanced → Diagnostics & system**.

## 🐛 Support and feedback

Found a problem? [Open an issue](https://github.com/cbkii/ts-theme/issues/new).

Please include:

- Head unit model and Android version.
- Screen resolution.
- TS18 Launcher version.
- Selected navigation, music and radio apps.
- Steps to reproduce the problem.
- Relevant screenshots or diagnostic information.

## 🛠️ Developer documentation

- [Documentation index](docs/README.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Standalone launcher](docs/STANDALONE_LAUNCHER.md)
- [Navigation integration](docs/NAVIGATION.md)
- [Media integration](docs/MEDIA.md)
- [Physical device testing](docs/CONSOLIDATED_TESTING_PLAYBOOK.md)
- [Release workflow](docs/RELEASING.md)

---

## ❤️ Credits and licence

TS18 Launcher is an independent open-source project developed for Topway Android head units.

This project is not affiliated with or endorsed by Topway, DoFun or the developers of the supported third-party applications.

Special thanks to the open-source projects and contributors supporting this project.

- [Organic Maps](https://organicmaps.app/)
- [Auxio](https://github.com/OxygenCobalt/Auxio)
- [Google Material Symbols](https://github.com/google/material-design-icons)

Source code is licensed under the [Apache License 2.0](LICENSE), subject to applicable third-party licences and data attribution requirements.

[Copyright notices](NOTICE.md) · [Icon sources](docs/ICON_SOURCES.md) · [Radio data attribution](launcher/src/main/assets/radio/NOTICE.txt)
