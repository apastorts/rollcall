<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.svg">
    <img src="docs/logo-light.svg" alt="Rollcall" height="96">
  </picture>
</p>

<p align="center">See every device on your network. Free, for everyone.</p>

<p align="center">
  <a href="https://github.com/apastorts/rollcall/actions/workflows/tests.yml"><img src="https://github.com/apastorts/rollcall/actions/workflows/tests.yml/badge.svg?branch=main" alt="Tests"></a>
  <a href="https://github.com/apastorts/rollcall/actions/workflows/build.yml"><img src="https://github.com/apastorts/rollcall/actions/workflows/build.yml/badge.svg?branch=main" alt="Build apps"></a>
  <a href="https://github.com/apastorts/rollcall/releases"><img src="https://img.shields.io/github/downloads/apastorts/rollcall/total" alt="Downloads"></a>
</p>

<p align="center"><a href="https://buymeacoffee.com/detapas"><img src="docs/coffee.svg" alt="Buy me a coffee" height="44"></a></p>

![Rollcall showing a board with a cell for every network address, coloured icons for the devices found, and a list with their details](docs/screenshot.png)

Rollcall calls every address on your network and shows who answers: name, type, IP address, MAC address, maker, model, reply time and open services. Click a device to see everything about it, rename it or open its web page. You can search, filter, sort and export the list to a spreadsheet.

Choose **Change range** to scan only some addresses, or a different subnet that your router can reach. **Pin** keeps the top in view while you scroll, and **Map** hides the board to make room for the list.

Your results stay on your device. There is no account and no tracking, and it works without internet. Read the [privacy policy](PRIVACY.md).

## Install

Download the file for your system from [Releases](https://github.com/apastorts/rollcall/releases). Nothing else is needed.

| System | File ends in |
|---|---|
| Windows | `win-x64.exe` |
| Mac with Apple silicon | `mac-arm64.dmg` |
| Mac with Intel | `mac-x64.dmg` |
| Ubuntu or Debian | `linux-amd64.deb`, then `sudo apt install ./FILE` |
| Other Linux | `linux-x86_64.AppImage` |
| iPhone, iPhone Duo and iPad | Not here: coming to the App Store as **Rollcall by TGSW** |

The apps are not signed with a paid certificate, so your system warns you the first time:

- **Windows:** choose **More info**, then **Run anyway**.
- **Mac:** try to open it once, then go to **System Settings > Privacy & Security** and choose **Open Anyway**. Allow access to devices on your local network when asked.

**Updates:** from version 1.1.0, an **Update** button appears when there is a new version. Click it, and Rollcall downloads it, installs it and opens again. Windows or Linux may ask for your password. To stop it from looking, open the **Help** menu (press Alt on Windows and Linux) and turn off **Look for updates by itself**.

**What phones can't do:** Android and iOS keep MAC addresses from apps, so the phone apps show the maker only when a device says it, and list only the devices that answered the last scan, plus any you renamed. For the full picture, use Rollcall on a computer.

## Other ways to run it

**With Python** 3.9 or newer, and nothing else to install:

    git clone https://github.com/apastorts/rollcall.git
    cd rollcall
    python3 rollcall.py

On Windows use `py rollcall.py`. Add `--demo` to look around with made-up devices.

**On a Linux server with Docker:**

    docker compose up -d --build

Then open `http://SERVER-IP:8765`. It scans again every 15 minutes. Docker Desktop on Mac and Windows cannot see your network, so use the app there.

To open it by a name instead of an IP address, put `ROLLCALL_HOSTS=your.server.name` in a `.env` file next to `compose.yaml`.

> [!WARNING]
> The server version has no login. Anyone who can open the page can see your devices, rename them and scan any private network the server can reach. Don't put it on the internet unless something in front of it asks for a sign-in.

<details>
<summary>All options</summary>

| Option | Docker setting | What it does |
|---|---|---|
| `--port 8766` | `ROLLCALL_PORT` | Use another port |
| `--host 0.0.0.0` | `ROLLCALL_HOST` | Let other devices open the page |
| `--subnet 192.168.1.0/24` | `ROLLCALL_SUBNET` | Choose what to scan: a private subnet up to /22, or a range such as `192.168.1.10-60` |
| `--every 15` | `ROLLCALL_EVERY` | Scan again every 15 minutes |
| `--data FOLDER` | `ROLLCALL_DATA` | Where names and history are kept |

</details>

## Good to know

- Phones sleep, so they may show as offline until they wake up. Scan again to catch them.
- Phones also use a random MAC address, which hides their maker. Rename them once and Rollcall remembers.
- MAC addresses only show for the network you are connected to. Routers hide them from other subnets.
- The type of device is a best guess. The details say why, and you can correct it with Rename.
- An unplugged device can still show as online for up to a minute.
- Only scan networks that are yours or that you have permission to check.

## Help make it better

Anyone can add to Rollcall. [CONTRIBUTING.md](CONTRIBUTING.md) shows how to run it in two minutes, where everything is and how to teach it a new device. Bug reports and ideas are welcome in [Issues](https://github.com/apastorts/rollcall/issues).

## Support Rollcall

Rollcall is free and always will be. If it helps you, you can [buy me a coffee](https://buymeacoffee.com/detapas).

## Licence

[GPL-2.0](LICENSE). Use it, change it and share it. If you share a changed version, share its code too.

The bundled icons, fonts and maker list have their own open licences, listed in [assets/LICENSES.txt](assets/LICENSES.txt).
