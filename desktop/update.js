"use strict";
// Looks for a newer release on GitHub, downloads it, checks it and installs it. Only asks GitHub, and sends nothing about you.
const { app, net, shell } = require("electron");
const { execFile, spawn } = require("node:child_process");
const crypto = require("node:crypto");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const REPO = "apastorts/rollcall";
const PAGE = `https://github.com/${REPO}/releases/latest`;
// The tests offer an update from this computer. Any other address is ignored.
const TEST = /^http:\/\/127\.0\.0\.1:\d+\/$/.test(process.env.ROLLCALL_TEST_UPDATES || "") ? process.env.ROLLCALL_TEST_UPDATES : null;
const LATEST = TEST ? TEST + "latest" : `https://api.github.com/repos/${REPO}/releases/latest`;
const FILES = TEST || `https://github.com/${REPO}/releases/download/`;

const run = (file, args) => new Promise((resolve, reject) => execFile(file, args, { windowsHide: true }, (err, out) => err ? reject(err) : resolve(out)));

function newer(a, b) {
  const [x, y] = [a, b].map((v) => v.replace(/^v/, "").split(".").map(Number));
  for (let i = 0; i < 3; i++) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0);
  return false;
}

/** How the file for this computer ends, or null when this copy cannot update itself. */
function ending({ platform, arch, translated, appImage, exe }) {
  if (platform === "win32") return "win-x64.exe";
  if (platform === "darwin") return arch === "arm64" || translated ? "mac-arm64.dmg" : "mac-x64.dmg";
  if (platform === "linux" && arch === "x64") return appImage ? "linux-x86_64.AppImage" : exe.startsWith("/opt/") ? "linux-amd64.deb" : null;
  return null;
}

async function check() {
  const end = ending({ platform: process.platform, arch: process.arch, translated: app.runningUnderARM64Translation, appImage: process.env.APPIMAGE, exe: process.execPath });
  const res = await net.fetch(LATEST, { headers: { Accept: "application/vnd.github+json" }, cache: "no-store" });
  if (!res.ok) throw new Error(`GitHub answered with ${res.status}.`);
  const release = await res.json();
  if (!/^v\d+\.\d+\.\d+$/.test(release.tag_name) || !newer(release.tag_name, app.getVersion())) return null;
  const version = release.tag_name.slice(1);
  const file = end && (release.assets || []).find((a) => a.name === `Rollcall-${version}-${end}`);
  if (!file || !file.browser_download_url.startsWith(FILES) || !/^sha256:[0-9a-f]{64}$/.test(file.digest || "")) return null; // still being published
  return { version, name: file.name, url: file.browser_download_url, size: file.size, sha256: file.digest.slice(7) };
}

async function download(update, progress) {
  const folder = path.join(app.getPath("temp"), "rollcall-update");
  fs.rmSync(folder, { recursive: true, force: true });
  fs.mkdirSync(folder, { recursive: true, mode: 0o700 });
  const target = path.join(folder, update.name), res = await net.fetch(update.url, { cache: "no-store" });
  if (!res.ok) throw new Error(`The download failed with ${res.status}.`);
  const hash = crypto.createHash("sha256"), file = await fs.promises.open(target, "wx", 0o600);
  let done = 0;
  try {
    for await (const part of res.body) {
      hash.update(part); await file.write(part);
      done += part.length; progress(Math.min(1, done / update.size));
    }
  } finally { await file.close(); }
  if (hash.digest("hex") !== update.sha256) { fs.rmSync(target); throw new Error("The download was damaged. Try again."); }
  return target;
}

/** Replaces the app. When this returns, the app must quit; the new one opens by itself. */
async function install(file) {
  if (process.platform === "win32") return installWindows(file);
  if (process.platform === "darwin") return installMac(file);
  return process.env.APPIMAGE ? installAppImage(file) : installDeb(file);
}

async function installWindows(file) {
  const args = ["--updated", "/S", "--force-run"];
  let writable = true;
  try {
    const probe = path.join(path.dirname(process.execPath), ".rollcall-update");
    fs.writeFileSync(probe, ""); fs.rmSync(probe);
  } catch { writable = false; }
  const [exe, all] = writable ? [file, args] : [path.join(process.resourcesPath, "elevate.exe"), [file, ...args]]; // asks for an administrator
  await new Promise((resolve, reject) => {
    const child = spawn(exe, all, { detached: true, stdio: "ignore" });
    child.once("error", reject);
    child.once("spawn", () => { child.unref(); resolve(); });
  });
}

async function installMac(file) {
  const current = process.execPath.slice(0, process.execPath.indexOf(".app/") + 4), folder = path.dirname(current);
  const mount = fs.mkdtempSync(path.join(os.tmpdir(), "rollcall-")), fresh = path.join(folder, ".Rollcall-new.app"), old = path.join(folder, ".Rollcall-old.app");
  try {
    if (current.includes("/AppTranslocation/") || current.startsWith("/Volumes/")) throw new Error("not in the Applications folder");
    fs.rmSync(fresh, { recursive: true, force: true }); fs.rmSync(old, { recursive: true, force: true });
    await run("/usr/bin/hdiutil", ["attach", file, "-nobrowse", "-readonly", "-mountpoint", mount]);
    try { await run("/usr/bin/ditto", [path.join(mount, "Rollcall.app"), fresh]); } finally { await run("/usr/bin/hdiutil", ["detach", mount, "-force"]).catch(() => {}); }
    await run("/usr/bin/codesign", ["--verify", "--deep", fresh]);
    fs.renameSync(current, old);
    try { fs.renameSync(fresh, current); } catch (err) { fs.renameSync(old, current); throw err; }
  } catch (err) {
    fs.rmSync(fresh, { recursive: true, force: true });
    shell.openPath(file);
    throw new Error("Your Mac did not let Rollcall replace itself. The new version is open in Finder: drag it to Applications.");
  }
  app.relaunch();
}

async function installAppImage(file) {
  const current = process.env.APPIMAGE, fresh = current + ".new";
  await fs.promises.copyFile(file, fresh);
  await fs.promises.chmod(fresh, 0o755);
  await fs.promises.rename(fresh, current);
  app.relaunch({ execPath: current, args: process.argv.slice(1) });
}

async function installDeb(file) {
  try { await run("pkexec", ["/usr/bin/apt-get", "install", "-y", file]); } // asks for your password
  catch (err) {
    if (err.code === 126) throw new Error("The update was not allowed. Nothing has changed.");
    shell.showItemInFolder(file);
    throw new Error(`Rollcall could not install the update. Open a terminal and run: sudo apt install ${file}`);
  }
  app.relaunch();
}

/** Removes what the last update left behind. */
function tidy() {
  fs.rm(path.join(app.getPath("temp"), "rollcall-update"), { recursive: true, force: true }, () => {});
  if (process.platform === "darwin" && process.execPath.includes(".app/")) {
    const folder = path.dirname(process.execPath.slice(0, process.execPath.indexOf(".app/") + 4));
    fs.rm(path.join(folder, ".Rollcall-old.app"), { recursive: true, force: true }, () => {});
  }
}

module.exports = { PAGE, check, download, ending, install, newer, tidy };
