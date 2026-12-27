"use strict";
// Starts the Python scanner, waits until it answers, then shows it in a window.
const { app, BrowserWindow, Menu, dialog, ipcMain, shell } = require("electron");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const net = require("node:net");
const path = require("node:path");
const update = require("./update.js");

const FIRST_PORT = 8765;
let win = null, backend = null, address = null, quitting = false, starting = false, log = "";

function portFree(port) {
  return new Promise((resolve) => {
    const s = net.createServer();
    s.once("error", () => resolve(false));
    s.listen({ port, host: "127.0.0.1", exclusive: true }, () => s.close(() => resolve(true)));
  });
}
async function pickPort() { // the same port each time keeps your light or dark choice
  for (let port = FIRST_PORT; port < FIRST_PORT + 50; port++) if (await portFree(port)) return port;
  throw new Error("No free port between 8765 and 8814.");
}

function command() {
  if (app.isPackaged) {
    const exe = process.platform === "win32" ? "rollcall-backend.exe" : "rollcall-backend";
    return [path.join(process.resourcesPath, "backend", exe), []];
  }
  return [process.platform === "win32" ? "python" : "python3", [path.join(__dirname, "..", "rollcall.py")]];
}

async function startBackend() {
  if (starting) return;
  starting = true;
  log = "";
  try {
    const port = await pickPort(), [exe, args] = command();
    const extra = process.argv.includes("--demo") ? ["--demo"] : [];
    const child = backend = spawn(exe, [...args, "--host", "127.0.0.1", "--port", String(port), "--no-browser", "--stop-with-parent",
      "--data", path.join(app.getPath("userData"), "devices"), ...extra], { stdio: ["pipe", "pipe", "pipe"], windowsHide: true });
    let ended = null;
    child.stdin.on("error", () => {});
    for (const stream of [child.stdout, child.stderr]) stream.on("data", (d) => { log = (log + d).slice(-4000); });
    child.once("error", (err) => { ended = err.message; });
    child.once("exit", (code) => {
      ended = ended || `The scanner stopped (code ${code}).`;
      if (backend !== child) return;
      backend = null;
      if (!quitting && !starting) failed(ended);
    });
    const url = `http://127.0.0.1:${port}/`;
    for (let i = 0; i < 150; i++) {
      if (ended) throw new Error(ended);
      try {
        if ((await fetch(url + "api/state")).ok) { address = url; if (win) await win.loadURL(url); return; }
      } catch (err) { if (ended) throw new Error(ended); }
      await new Promise((r) => setTimeout(r, 200));
    }
    throw new Error("The scanner did not answer within 30 seconds.");
  } catch (err) {
    if (!quitting) setImmediate(() => failed(err.message));
  } finally { starting = false; }
}

function stopBackend() {
  const child = backend;
  backend = null;
  if (child) { child.stdin.end(); child.kill(); }
}

async function failed(reason) {
  stopBackend();
  address = null;
  const { response } = await dialog.showMessageBox({
    type: "error", title: "Rollcall", message: "Rollcall could not run its scanner",
    detail: [reason, log.trim()].filter(Boolean).join("\n\n"), buttons: ["Try again", "Quit"], cancelId: 1,
  });
  if (response === 1) return app.quit();
  if (win) win.loadFile("loading.html");
  startBackend();
}

/* ---------- updates */
const settingsFile = () => path.join(app.getPath("userData"), "settings.json");
function autoCheck(value) {
  let settings = {};
  try { settings = JSON.parse(fs.readFileSync(settingsFile(), "utf8")); } catch { /* none saved yet */ }
  if (value === undefined) return settings.checkForUpdates !== false;
  fs.writeFileSync(settingsFile(), JSON.stringify({ ...settings, checkForUpdates: value }));
}
let found = null, state = { step: "none" };
function tell(next) { state = next; if (win) win.webContents.send("update", state); }
async function look(asked) {
  if (!app.isPackaged || state.step === "downloading" || state.step === "installing") return;
  try {
    found = await update.check();
    if (found) tell({ step: "ready", version: found.version });
    else if (asked) dialog.showMessageBox({ type: "info", title: "Rollcall", message: `Rollcall ${app.getVersion()} is the newest version.` });
  } catch (err) {
    if (asked) dialog.showMessageBox({ type: "warning", title: "Rollcall", message: "Could not look for an update", detail: `Check your internet connection and try again.\n\n${err.message}` });
  }
}
async function installUpdate() {
  if (!found || state.step !== "ready") return;
  const { version } = found;
  try {
    let shown = -1;
    tell({ step: "downloading", version, percent: 0 });
    const file = await update.download(found, (part) => {
      const percent = Math.floor(part * 100);
      if (percent !== shown) tell({ step: "downloading", version, percent: shown = percent });
    });
    tell({ step: "installing", version });
    await update.install(file);
    app.quit();
  } catch (err) { tell({ step: "ready", version, error: err.message }); }
}
const fromPage = (e) => win && e.sender === win.webContents && address && e.senderFrame && e.senderFrame.url.startsWith(address);
ipcMain.on("update-state", (e) => { if (fromPage(e)) e.sender.send("update", state); });
ipcMain.on("update-install", (e) => { if (fromPage(e)) installUpdate(); });

function buildMenu() {
  const help = { role: "help", submenu: [
    { label: "Look for updates", click: () => look(true) },
    { label: "Look for updates by itself", type: "checkbox", checked: autoCheck(), click: (item) => autoCheck(item.checked) },
    { type: "separator" },
    { label: "Rollcall on GitHub", click: () => shell.openExternal("https://github.com/apastorts/rollcall") }] };
  return Menu.buildFromTemplate([...(process.platform === "darwin" ? [{ role: "appMenu" }] : []),
    { role: "fileMenu" }, { role: "editMenu" }, { role: "viewMenu" }, { role: "windowMenu" }, help]);
}

function openOutside(url) {
  if (/^https?:\/\//i.test(url)) shell.openExternal(url);
}

function createWindow() {
  win = new BrowserWindow({
    width: 1320, height: 900, minWidth: 380, minHeight: 560, backgroundColor: "#0f3b32", title: "Rollcall",
    icon: path.join(__dirname, "icon.png"), autoHideMenuBar: true,
    webPreferences: { preload: path.join(__dirname, "preload.js"), contextIsolation: true, sandbox: true, nodeIntegration: false },
  });
  // Device pages open in your normal browser. This window only ever shows Rollcall.
  win.webContents.setWindowOpenHandler(({ url }) => { openOutside(url); return { action: "deny" }; });
  win.webContents.on("will-navigate", (e, url) => {
    if (!address || new URL(url).origin !== new URL(address).origin) { e.preventDefault(); openOutside(url); }
  });
  const allowed = new Set(["clipboard-sanitized-write"]);
  win.webContents.session.setPermissionRequestHandler((_, permission, done) => done(allowed.has(permission)));
  win.on("closed", () => { win = null; });
  if (address) win.loadURL(address); else win.loadFile("loading.html");
}

if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on("second-instance", () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
  app.whenReady().then(() => {
    Menu.setApplicationMenu(buildMenu());
    createWindow();
    update.tidy();
    const lookByItself = () => { if (autoCheck()) look(false); };
    setTimeout(lookByItself, 4000);
    setInterval(lookByItself, 12 * 3600 * 1000);
    startBackend();
    app.on("activate", () => { if (!win) createWindow(); });
  });
  app.on("window-all-closed", () => { if (process.platform !== "darwin") app.quit(); });
  app.on("before-quit", () => { quitting = true; });
  app.on("will-quit", stopBackend);
}
