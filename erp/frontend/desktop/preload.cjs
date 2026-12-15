const { contextBridge, ipcRenderer } = require("electron");

const apiArgument = process.argv.find((argument) => argument.startsWith("--adinath-api-base-url="));
let apiBaseUrl = "";

if (apiArgument) {
  try {
    apiBaseUrl = decodeURIComponent(apiArgument.slice("--adinath-api-base-url=".length));
  } catch {
    apiBaseUrl = "";
  }
}

contextBridge.exposeInMainWorld("adinathDesktop", Object.freeze({
  apiBaseUrl,
  platform: process.platform,
  configureApiOrigin: (value) => ipcRenderer.invoke("adinath:configure-api-origin", value),
}));
