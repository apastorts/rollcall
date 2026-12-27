"use strict";
// Installs the finished app the way a person would, offers it an update from this computer, clicks the button, and checks that the
// app was replaced and opened again. Usage: node update-test.js [deb]
const { _electron } = require("playwright-core");
const { execFileSync, spawnSync } = require("node:child_process");
const crypto = require("node:crypto");
const fs = require("node:fs");
const http = require("node:http");
const os = require("node:os");
const path = require("node:path");

const release = path.join(__dirname, "release"), home = fs.mkdtempSync(path.join(os.tmpdir(), "rollcall-test-"));
const end = process.argv[2] === "deb" ? "linux-amd64.deb" : { linux: "linux-x86_64.AppImage", win32: "win-x64.exe", darwin: `mac-${process.arch === "arm64" ? "arm64" : "x64"}.dmg` }[process.platform];
const built = path.join(release, fs.readdirSync(release).find((f) => f.endsWith(end)));
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

function place() { // returns the app to open, and a check that it was replaced
  if (process.platform === "win32") {
    execFileSync(built, ["/S", `/D=${path.join(home, "Rollcall")}`]);
    const exe = path.join(home, "Rollcall", "Rollcall.exe"), before = fs.statSync(exe).birthtimeMs;
    return [exe, () => fs.existsSync(exe) && fs.statSync(exe).birthtimeMs !== before];
  }
  if (process.platform === "darwin") {
    const mount = path.join(home, "disk");
    execFileSync("hdiutil", ["attach", built, "-nobrowse", "-readonly", "-mountpoint", mount]);
    execFileSync("ditto", [path.join(mount, "Rollcall.app"), path.join(home, "Rollcall.app")]);
    execFileSync("hdiutil", ["detach", mount, "-force"]);
    const exe = path.join(home, "Rollcall.app", "Contents", "MacOS", "Rollcall"), before = fs.statSync(exe).ino;
    return [exe, () => fs.existsSync(exe) && fs.statSync(exe).ino !== before];
  }
  if (end.endsWith(".deb")) {
    execFileSync("sudo", ["apt-get", "install", "-y", built]);
    const exe = "/opt/Rollcall/rollcall", before = fs.statSync(exe).ctimeMs;
    return [exe, () => fs.statSync(exe).ctimeMs !== before];
  }
  const exe = path.join(home, "Rollcall.AppImage");
  fs.copyFileSync(built, exe); fs.chmodSync(exe, 0o755);
  const before = fs.statSync(exe).ino;
  return [exe, () => fs.statSync(exe).ino !== before];
}

(async () => {
  let asked = 0, spoil = true;
  const bytes = fs.readFileSync(built), name = `Rollcall-99.0.0-${end}`;
  const server = http.createServer((req, res) => {
    const base = `http://127.0.0.1:${server.address().port}/`;
    if (req.url === "/latest") {
      asked++;
      return res.end(JSON.stringify({ tag_name: "v99.0.0", assets: [{ name, size: bytes.length, browser_download_url: base + name, digest: "sha256:" + crypto.createHash("sha256").update(bytes).digest("hex") }] }));
    }
    const copy = Buffer.from(bytes);
    if (spoil) copy[1000] ^= 1; // the first download arrives damaged
    spoil = false;
    res.end(copy);
  });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));

  const [exe, replaced] = place();
  const env = { ...process.env, ROLLCALL_TEST_UPDATES: `http://127.0.0.1:${server.address().port}/` };
  const app = await _electron.launch({ executablePath: exe, args: ["--demo", ...(process.platform === "linux" ? ["--no-sandbox"] : [])], env, timeout: 120000 });
  const page = await app.firstWindow();
  await page.waitForURL(/^http:\/\/127\.0\.0\.1:\d+\/$/, { timeout: 60000 });
  const button = page.locator("#update");
  await button.filter({ hasText: "Update to 99.0.0" }).waitFor({ timeout: 60000 });
  await page.screenshot({ path: path.join(release, `update-${end}.png`) });
  await button.click();
  await page.locator("#alert", { hasText: "damaged" }).waitFor({ timeout: 120000 });
  if (replaced()) throw new Error("A damaged download was installed");
  console.log("A damaged download is refused");

  const closed = app.waitForEvent("close", { timeout: 180000 });
  await button.click();
  await closed;
  for (let i = 0; i < 120 && !(replaced() && (asked > 1 || process.platform === "win32")); i++) await wait(1000);
  if (!replaced()) throw new Error("The app was not replaced");
  if (process.platform === "win32") { // Windows opens the new app without our settings, so look for it by name
    for (let i = 0; i < 60; i++) { if (spawnSync("tasklist", ["/FI", "IMAGENAME eq Rollcall.exe"]).stdout.toString().includes("Rollcall.exe")) { asked = 2; break; } await wait(1000); }
  }
  if (asked < 2) throw new Error("The new version did not open");
  console.log(`The update from ${end} was downloaded, installed and opened`);
  if (process.platform === "win32") spawnSync("taskkill", ["/F", "/T", "/IM", "Rollcall.exe"]);
  else spawnSync("pkill", ["-f", "ollcall.*--demo"]);
  process.exit(0);
})().catch((err) => { console.error(err); process.exit(1); });
