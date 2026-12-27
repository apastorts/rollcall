"use strict";
// Lets the page show an update and ask for it. Nothing else of the app is open to the page.
const { contextBridge, ipcRenderer } = require("electron");
contextBridge.exposeInMainWorld("rollcallDesktop", {
  onUpdate: (show) => { ipcRenderer.on("update", (_, state) => show(state)); ipcRenderer.send("update-state"); },
  install: () => ipcRenderer.send("update-install"),
});
