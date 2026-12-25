"use strict";
// Opens the packaged app as a person would, waits for the devices, closes it, and checks that the scanner stopped too.
const { _electron } = require("playwright-core");
const path = require("node:path");

const exe = {
  linux: "release/linux-unpacked/rollcall",
  win32: "release/win-unpacked/Rollcall.exe",
  darwin: `release/mac${process.arch === "arm64" ? "-arm64" : ""}/Rollcall.app/Contents/MacOS/Rollcall`,
}[process.platform];

(async () => {
  const app = await _electron.launch({ executablePath: path.join(__dirname, exe), args: ["--demo", ...(process.platform === "linux" ? ["--no-sandbox"] : [])], timeout: 60000 });
  const page = await app.firstWindow();
  await page.waitForURL(/^http:\/\/127\.0\.0\.1:\d+\/$/, { timeout: 60000 });
  const url = page.url();
  await page.locator("#summary", { hasText: "23 devices on your network" }).waitFor({ timeout: 60000 });
  await page.screenshot({ path: path.join(__dirname, "release", `window-${process.platform}-${process.arch}.png`) });
  await app.close();
  for (let i = 0; i < 20; i++) {
    try { await fetch(url + "api/state"); } catch { console.log("The app opens, finds the devices and closes cleanly"); return; }
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error("The scanner kept running after the app closed");
})().catch((err) => { console.error(err); process.exit(1); });
