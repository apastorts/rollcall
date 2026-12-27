# Contributing to Rollcall

Rollcall is free for everyone, and help is welcome: code, bug reports, translations, or telling us about a device it gets wrong.

## Start in two minutes

You need Python 3.9 or newer. There is nothing to install.

    git clone https://github.com/apastorts/rollcall.git
    cd rollcall
    python3 rollcall.py --demo

Demo mode uses made-up devices, so you can work on the interface without a network. Leave out `--demo` to scan your own. Reload the page to see changes in `web/`. Restart Rollcall after changing Python.

For the desktop window you also need Node 22:

    cd desktop
    npm install
    npm start

## Where things are

| Path | What it does |
|---|---|
| `scanner.py` | Finds devices, asks for names, checks ports and works out what each device is |
| `rollcall.py` | Local web server, saved devices, live updates and command-line options |
| `demo.py` | The made-up devices |
| `web/` | The interface: plain HTML, CSS and JavaScript, with no build step |
| `desktop/` | The Electron app that starts the scanner and shows its page. `update.js` installs new releases |
| `mobile/` | The Android and iPhone apps. `mobile.py` runs the same scanner and page inside them |
| `assets/oui.tsv.gz` | Which maker owns each MAC address prefix |
| `tests/` | Tests for the logic, the interface and a real scan |
| `scripts/smoke.py` | Checks a built scanner. Runs in GitHub Actions |

A scan has three steps: call every address (ping, TCP and the ARP table), ask for names (Bonjour, UPnP, ONVIF, NetBIOS, DNS), then check common ports. Each finding goes to the page straight away as a server-sent event.

## Common additions

**Recognise a new device.** Add a rule to `classify()` in `scanner.py`. The first match wins, so put specific rules above general ones. Return the type and a short reason, which people see under "Why". Add an example to `demo.py`.

**Check another port.** Add it to `PORTS` in `scanner.py`. If it serves a web page, also add it to `HTTP_PORTS` or `HTTPS_PORTS`, and to `WEB_PORTS` in `web/app.js`.

**Add a type of device.** Add it to `GROUP_OF` in `scanner.py` and to `TYPES` in `web/app.js`. Icons come from [Lucide](https://lucide.dev): copy the shapes into a new `<symbol>` in `web/icons.svg`.

## Ground rules

- **No Python packages.** The scanner uses only the standard library, so it runs anywhere.
- **Nothing leaves the network.** No analytics, no accounts, no calls to outside services.
- **Only look, never touch.** No password guessing, no exploits, no changes to other people's devices, and only private address ranges.
- **Don't trust devices.** Names and pages come from the network. Limit how much you read, and show text with `textContent`, never `innerHTML`.
- **Keep it usable by everyone.** Check the keyboard, a phone-sized window, dark mode and reduced motion.

## Send a change

1. For anything big, open an issue first so we can agree on it.
2. Make a branch, keep the change to one subject, and try it in demo mode and on a real network.
3. Open a pull request saying what changed, why, and which system you tried it on. Add a screenshot if it changes how things look.

## Test your change

    python3 -m unittest discover -s tests

GitHub runs that on Windows, Mac and Linux for every pull request. It also uses the interface in a real browser, scans a virtual network of fake devices, starts the Docker image, and builds and opens the finished app on each system. Everything needs to pass.

You can run those checks yourself too: `python3 tests/ui.py` (needs Playwright) and, on Linux, `sudo python3 tests/network.py`. If you add a rule or fix a bug, please add a test for it in `tests/`.

## Report a problem

Open an issue with your system, how you run Rollcall (app, Python or Docker), what you expected and what happened. If a device is wrong, include its maker, open ports and the "Why" text. **Hide your MAC addresses and device names first**, because issues are public.

For a security problem, don't open an issue. Use **Security > Report a vulnerability** on GitHub.

By contributing, you agree that your work is shared under the [GPL-2.0 licence](LICENSE).

## Phone apps

The phone apps contain Python, the scanner and the page, and show it in a window of their own. `scanner.HOST` tells the scanner which Wi-Fi network the phone is on, because Python cannot look that up there.

    python3 mobile/prepare.py                                    # copy the shared code in, before every build
    cd mobile/android && gradle assembleDebug                    # needs the Android SDK and Python 3.13
    mobile/ios/build.sh test                                     # needs a Mac with Xcode 27.3 or newer and XcodeGen
    mobile/ios/build.sh test-duo                                 # folds and opens an iPhone Duo simulator (9 GB download the first time)

GitHub tests both on an emulated phone. These repository secrets are used for releases:

| Secret | What it is for |
|---|---|
| `ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD` | Signs the Android app, so that people can update it |
| `APPLE_KEY_P8`, `APPLE_KEY_ID`, `APPLE_ISSUER_ID`, `APPLE_TEAM_ID` | Optional. Makes the iPhone package and sends it to Apple |

The phone apps are tested in every build, but their packages are never offered on GitHub.

To get the Android packages (.apk and .aab), run **Build mobile apps** by hand from the Actions page and tick **Keep the Android packages**. They come in a `.7z` file locked with `ANDROID_KEYSTORE_PASSWORD`. To send a new one to App Store Connect, run **Build mobile apps** by hand from the Actions page and tick **Send the iPhone app to App Store Connect**.

## Build and release

On your own computer, for that system only:

    pip install pyinstaller
    cd desktop
    npm ci
    npm run backend
    npm run dist

The installers land in `desktop/release`. To publish a release for every system, set the version in `desktop/package.json`, commit, then push a matching tag such as `v1.0.1`. Desktop apps from 1.1.0 on offer the update as soon as the release has its files.
