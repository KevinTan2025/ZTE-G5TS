<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-en-dark.webp">
  <img src="docs/images/banner-en-light.webp" alt="ZTE G5TS Advanced Panel" width="100%">
</picture>

![Device](https://img.shields.io/badge/device-ZTE_G5TS-1f2028?style=flat-square)
![Backend](https://img.shields.io/badge/backend-Perl_+_busybox-127369?style=flat-square)
![Frontend](https://img.shields.io/badge/frontend-single_HTML_file-bd2c5d?style=flat-square)
![Dependencies](https://img.shields.io/badge/dependencies-none-176a8f?style=flat-square)
[![License](https://img.shields.io/badge/license-MIT-6b5b95?style=flat-square)](LICENSE)
[![CI](https://github.com/KevinTan2025/ZTE-G5TS/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/KevinTan2025/ZTE-G5TS/actions/workflows/ci.yml)

**A web panel for rooted ZTE G5TS routers**

English · [简体中文](README.zh-CN.md)

[Install](#-install) · [Check your device](#-check-your-device) · [Feature status](docs/FEATURES.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](#-security)

</div>

Hi, I'm **Kevin Tan**. I built this panel for my own ZTE G5TS. It shows signal and carrier details, locks bands and cells, and sends and receives SMS. It also has advanced tools: a root terminal, AT commands and scheduled tasks. The feature list was inspired by [UFI-TOOLS](https://github.com/kanoqwq/UFI-TOOLS), reimplemented on the G5TS's own `ubus` interfaces.

> [!IMPORTANT]
> **This has only been used on one G5TS (firmware `CDGI_MY_G5TSV1.0.0B05`), and some features have not been verified on real hardware.** See [feature status](docs/FEATURES.md) for each one. For your own device, go by the report from [`tools/verify.py`](tools/verify.py).

> [!NOTE]
> The panel and the command-line tools are in English and Chinese. The linked docs are currently in Chinese only.

## 🖼 Preview

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/home-en-dark.webp">
  <img src="docs/images/home-en-light.webp" alt="Status page">
</picture>

The picture on the status page follows the real state of the router. A stronger signal lights up more waves, a router with no network shows a single light, and dark mode turns the scene to night.

<details>
<summary><b>Band and cell locking</b></summary>

![Band and cell locking](docs/images/lock-en.webp)

</details>

<details>
<summary><b>On a phone</b></summary>

![The panel on a phone](docs/images/mobile-en.webp)

</details>

<sub>Screenshots show sample data from the test environment.</sub>

## ⚙️ Features

### 📶 Network and signal

| Feature | Details |
|---|---|
| Live status | 4G and 5G carriers, band, PCI, channel number, bandwidth, RSRP, RSRQ and SINR, with charts |
| QCI and speed limits | The QCI (5QI on 5G) and the downlink and uplink limits set by your operator, shown once mobile data is connected |
| Cell lock | Pick the current cell or a neighbor, or type one in. If the router can't connect within 2 minutes it unlocks by itself, even with the page closed |
| Band lock | Separate choices for 4G, 5G SA and 5G NSA |
| Network mode | Automatic, 4G + 5G, NSA, SA only, 4G only |
| Operator and APN | Search for operators and register on one. The search runs on the router, so it finishes even if you close the page. Add, switch and delete APNs that need no password |
| Mobile data | On/off, redial, dial mode and data roaming. Turning data on while roaming abroad asks for confirmation |

### 🔓 Advanced

These features use root access or modem commands directly. Know what a change does before you make it.

| Feature | Details |
|---|---|
| Root terminal | Runs one command at a time, remembers the current directory and stops commands that time out |
| AT commands | Buttons for common queries, or type your own |
| Fixed TTL | Sets IPv4 and IPv6 together and survives a router reboot |
| Scheduled tasks | Reboot, redial, switch network mode, turn WiFi on or off, or run a command, by weekday and time |
| Startup script | Runs once as root after each boot |
| Custom IMEI | Writes a 15-digit IMEI (Luhn-checked) to the modem and reapplies it at boot. **Changing an IMEI is illegal in many places. Only do this on a device you own or are authorized to work on** |

### 💬 SMS

Send, receive, mark as read and delete. Chinese text and long messages are supported.

### 🧰 System

| Feature | Details |
|---|---|
| Data usage | This month's usage, limit alerts, reset day and calibration |
| Devices and WiFi | Online and offline devices, renaming, and an on/off switch for each WiFi band |
| Memory and processes | Where memory goes, the largest processes and CPU temperature. The status page warns when free memory drops below 24 MB or writable storage is over 85% full |
| Languages | English and Chinese. Follows your browser at first, with a switch in the top right corner |
| Other | LAN speed test, night mode for the lights, logs, password change and a list of supported interfaces |

**Every change is read back.** If the router reports success but the setting did not change, the page tells you so. Buttons for interfaces your firmware lacks are grayed out or hidden.

For a feature-by-feature comparison with UFI-TOOLS, and the evidence and status of each item, see [docs/FEATURES.md](docs/FEATURES.md).

## 📦 Install

You need a computer with Python 3 connected to the router, and a `rootctl.py` that can get temporary root access. `rootctl.py` is not included in this repository.

Download and unpack the [latest release](https://github.com/KevinTan2025/ZTE-G5TS/releases/latest), then run the commands in that folder. The `main` branch may contain changes that are not released yet. The first lines of each release say whether you need to update.

**1. Install.** Use the same command to update. Your password, TTL, scheduled tasks and startup script are kept.

```bash
G5TS_PW='factory admin password' python3 tools/deploy.py install --poc '/folder/containing/rootctl.py'
```

**2. Open `http://192.168.0.1:2333/`.** The password on a first install is `admin`. You can change it on the System page.

**3. [Check your device](#-check-your-device)** to see which features your firmware supports.

Before installing, the tool backs up `/etc/adv`, `/etc/rc.local` and the factory settings in `/etc/config` to `~/G5TS-backups` on your computer and verifies every file. If the backup is incomplete, it does not install. If the new panel does not open, it puts the previous files back. Nothing is flashed and no firmware partition is changed.

| Command | What it does |
|---|---|
| `install` | Backs up, then installs or updates. The panel starts at boot |
| `backup` | Only backs up to your computer. Nothing on the router changes |
| `restore --from FILE` | Restores all of `/etc/adv` from a backup on your computer |

> [!WARNING]
> Backups contain the panel password and may contain WiFi passwords. Do not upload or share them. `/etc/rc.local` and `/etc/config` are backed up but never restored automatically.

The tools follow your computer's language. Set `G5TS_LANG=en` or `G5TS_LANG=zh` to choose one.

Every run ends with `rootctl.py restore` and a check that the temporary root access is closed.

## 🔬 Check your device

```bash
python3 tools/verify.py
```

| Option | What it does | Interrupts the connection? |
|---|---|---|
| none | Read-only checks, changes nothing | No |
| `--sim` | With a SIM inserted, tests signal, incoming SMS and cell locking. **Refuses to run while data roaming is on**, and never touches the data or roaming switches | Briefly, while locking a cell |
| `--write` | Changes each setting once, reads it back and restores it | Usually not |
| `--write --disrupt` | Also changes bands and network mode, locks a cell and switches data on and off | Yes, for a few minutes |
| `--scan` | Searches for operators once | Yes, for one to two minutes |
| `--sms-to NUMBER` | Sends a real SMS, which your operator may charge for | No |

Reports are written to `reports/`. They contain no IMEI, ICCID, IMSI, phone numbers, message text, MAC addresses or IP addresses.

## 🔐 Security

- The panel listens only on the LAN address and accepts only clients in the same subnet. Checking for "a private address" is not enough, because operators also use `10.x` and `100.64.x` inside their networks.
- It can only be opened by IP address, and cross-site requests are rejected. Sessions are tied to the client's IP address and expire after 12 hours. Eight wrong passwords within 10 minutes pause logins.
- The default password `admin` unlocks everything, including the root terminal, so anyone on your LAN can run commands as root. That may be fine if you are the only user. Change it on the System page before letting others connect.
- Each connection uses about 4 MB, and this firmware reboots when memory runs out. The panel therefore handles at most 8 connections at once and queues the rest. Logs are cleared once they pass 200 KB.
- The backend only calls allowlisted interfaces and checks every argument. These calls do not go through a shell.
- The factory ports 80 and 443 are untouched. Installing adds two blocks to the end of `/etc/rc.local`, one to start the panel and one to reapply a custom IMEI, and skips any that already exist. Other startup entries are left alone.

**Do not expose port 2333 to the internet.** The panel has root access and uses plain HTTP.

## 🗂 Layout

```text
panel/advd.pl          Backend, started per connection by busybox tcpsvd, no Perl modules
panel/www/index.html   The whole interface, loads nothing external
panel/zimei/           atserver client and boot script for the custom IMEI
panel/start.sh         Starts and supervises the panel, runs scheduled tasks every minute
panel/ttl.sh           TTL rules
tools/deploy.py        Install, back up, restore
tools/verify.py        Checks on a real device
tests/                 Simulated router and automated tests
docs/                  Feature status, screenshots, font license
```

## 🧪 Development

The tests run the real backend against simulated `ubus`, `uci` and `iptables` commands. With Docker installed:

```bash
tests/run.sh
```

Finished changes collect on `main` and are released together, at most once a month unless something serious needs fixing. Every version has a `vMAJOR.MINOR.PATCH` tag. See [CONTRIBUTING.md](CONTRIBUTING.md) for branches, commits and releases.

## ⚠️ Known limits

- **4G cell lock may not work on every firmware.** Locking the cell in use has worked on my device, but public notes say the G5TS rejects this setting. The page tells you if it had no effect, and you can lock bands instead.
- **Don't rely on the data roaming switch to avoid charges.** On my device, mobile data used roaming traffic with the switch off. When abroad, turn mobile data off.
- **Received SMS may be unreadable.** Messages sent from this panel can be read back as plain text. Received ones have not been tested yet.
- **Changing the IMEI is risky.** It is illegal in many places. It can also restart the modem, drop the connection for a while or stop you from getting back on your network. The page only checks for 15 digits and the Luhn digit, not whether your operator accepts the number. To undo a change, write your original IMEI again.
- **QCI has not been verified on real hardware.** It only has a value while mobile data is connected.
- APNs that need a username and password have to be set in the factory panel.

## 📜 Disclaimer

This is a personal project. It is not affiliated with or endorsed by ZTE. Rooting the router, locking bands or cells and changing modem settings can cut your connection, void your warranty, or break local law or your operator's terms. Use it only on your own device and at your own risk.

## 💖 Credits

- [UFI-TOOLS](https://github.com/kanoqwq/UFI-TOOLS) (MIT) inspired the feature list. It targets Android and Unisoc devices with different interfaces, and none of its code is used here.
- [ebenhoeh80/zte-g5ts](https://github.com/ebenhoeh80/zte-g5ts), [zte-cpe-rs](https://github.com/1zun4/zte-cpe-rs) and [zte-advanced-router-panel-ng](https://github.com/papatsonis/zte-advanced-router-panel-ng) document G5TS interfaces. Only facts about the interfaces were used.
- The visual style takes cues from [kevin.moe](https://kevin.moe) and [moedove.com](https://moedove.com). The illustrations were drawn for this project.
- Headings use M PLUS Rounded 1c under the [SIL OFL 1.1](docs/licenses/OFL-MPLUSRounded1c.txt).

## 📄 License

The code is under the [MIT License](LICENSE), © 2026 Kevin Tan. The heading font keeps its own OFL 1.1 license.

## ⭐ Star history

<a href="https://www.star-history.com/?repos=kevintan2025%2Fzte-g5ts&type=date&legend=top-left">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/chart?repos=kevintan2025/zte-g5ts&type=date&theme=dark&legend=top-left">
    <img src="https://api.star-history.com/chart?repos=kevintan2025/zte-g5ts&type=date&legend=top-left" alt="Star history chart" width="100%">
  </picture>
</a>
