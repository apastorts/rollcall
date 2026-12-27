# Privacy policy

*Rollcall, also listed as "Rollcall by TGSW". Last updated 27 December 2026.*

**Rollcall does not collect any data about you.** There is no account, no advertising, no analytics and no tracking. The developer, Abel Pastor Orts, never receives anything from the app.

This covers the apps for iPhone, iPad, Android, Windows, Mac and Linux, and the server version.

## What Rollcall does on your network

When you scan, Rollcall contacts the addresses on the network you are connected to, or in the range you choose, to see which devices answer. From those that do, it reads what they share: their name, type, maker, model, IP address, reply time, open services and the title of any web page they offer, and on a computer also their MAC address. It does not try passwords or change anything on them.

It scans only private local networks. The phone apps never scan over mobile data.

## Where the results are kept

The results, and any names you give your devices, are saved only on the device or server that runs Rollcall. They are not sent to the developer or to anyone else.

If you have turned on backups for your iPhone, iPad or computer, your backup may include them.

To delete them, remove the app. On a computer, also delete its data folder:

- **Windows:** `%APPDATA%\Rollcall`
- **Mac:** `~/Library/Application Support/Rollcall`
- **Linux:** `~/.config/Rollcall`
- **Python or Docker:** the `data` folder inside Rollcall's folder

## When something leaves the app

- **Name lookups.** To find device names, Rollcall asks the DNS server your network uses, usually your router, for the names of the local addresses that answered. Depending on your network's settings, your internet provider or another DNS service may see those requests. They contain local addresses, such as 192.168.1.20.
- **Updates.** The apps for Windows, Mac and Linux ask GitHub twice a day, and when they start, whether there is a new version. GitHub sees your IP address, as with any website, but Rollcall sends nothing about you, your network or your devices. You can turn this off in the **Help** menu. The phone apps, and Rollcall run with Python or Docker, never do this.
- **Export.** If you export the list, the file goes only where you choose to save or send it.
- **Links.** If you open a device's web page, it opens in your browser, and that device handles the visit.

Apple, Google or GitHub may collect their own information when you download the app from them. Their privacy policies cover that.

## Permissions

- **Local network** (iPhone, iPad and Mac): needed to find the devices.
- **Network and Wi-Fi access** (Android): needed to know which network you are on and to find the devices.

Rollcall does not ask for your location, contacts, photos, camera or microphone.

## Changes and questions

If this policy changes, the new version will appear on this page with a new date. Earlier versions stay visible in the page's history.

Questions? [Open an issue](https://github.com/apastorts/rollcall/issues). Issues are public, so please leave out personal details.
