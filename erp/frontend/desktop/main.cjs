const { app, BrowserWindow, dialog, ipcMain, net, protocol, session } = require("electron");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

protocol.registerSchemesAsPrivileged([
  {
    scheme: "app",
    privileges: {
      standard: true,
      secure: true,
      supportFetchAPI: true,
      corsEnabled: true,
      stream: true,
    },
  },
]);

const DEV_URL = "http://127.0.0.1:5173";
let setupWindow = null;
let applicationProtocolRegistered = false;

function normalizeApiOrigin(value, isDevelopment) {
  if (typeof value !== "string" || !value.trim()) {
    throw new Error("Enter the central ERP HTTPS address supplied by your administrator.");
  }

  let parsed;
  try {
    parsed = new URL(value.trim());
  } catch {
    throw new Error("Enter a valid HTTPS address, such as https://erp.yourdomain.in.");
  }
  const localHosts = new Set(["localhost", "127.0.0.1", "[::1]"]);
  if (parsed.username || parsed.password || parsed.pathname !== "/" || parsed.search || parsed.hash) {
    throw new Error("Enter only the server origin, without credentials, /api path, query, or fragment.");
  }
  if (parsed.protocol !== "https:" && !(isDevelopment && parsed.protocol === "http:" && localHosts.has(parsed.hostname))) {
    throw new Error("Packaged Adinath Agro ERP requires a valid HTTPS central API address.");
  }
  if (!isDevelopment) {
    const reservedLabels = new Set(["localhost", "example", "test", "invalid"]);
    if (localHosts.has(parsed.hostname.toLowerCase()) || parsed.hostname.toLowerCase().split(".").some((label) => reservedLabels.has(label))) {
      throw new Error("Enter the real central server address, not localhost or a documentation placeholder.");
    }
  }
  return parsed.origin;
}

function readRuntimeApiOrigin(configPath) {
  try {
    const runtimeConfig = JSON.parse(fs.readFileSync(configPath, "utf8"));
    if (runtimeConfig.version !== 1 || typeof runtimeConfig.apiBaseUrl !== "string") return null;
    return normalizeApiOrigin(runtimeConfig.apiBaseUrl, false);
  } catch (error) {
    if (error.code !== "ENOENT") console.warn("The saved ERP server address needs to be set up again.");
    return null;
  }
}

function getPackagedApiOrigin() {
  const savedConfigPath = path.join(app.getPath("userData"), "runtime-config.json");
  const savedOrigin = readRuntimeApiOrigin(savedConfigPath);
  if (savedOrigin) return savedOrigin;

  const bundledConfigPath = path.join(process.resourcesPath, "desktop-runtime", "runtime-config.json");
  return readRuntimeApiOrigin(bundledConfigPath);
}

function getApiOrigin() {
  if (app.isPackaged) return getPackagedApiOrigin();
  return normalizeApiOrigin(process.env.ADINATH_API_BASE_URL || "http://127.0.0.1:8000", true);
}

function contentSecurityPolicy(apiOrigin) {
  const websocketOrigin = apiOrigin.replace(/^https:/, "wss:").replace(/^http:/, "ws:");
  return [
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    `connect-src 'self' ${apiOrigin} ${websocketOrigin}`,
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}

async function registerApplicationProtocol(apiOrigin) {
  const distributionRoot = path.join(app.getAppPath(), "dist");
  const resolvedRoot = path.resolve(distributionRoot);
  await protocol.handle("app", async (request) => {
    let requestUrl;
    try {
      requestUrl = new URL(request.url);
    } catch {
      return new Response("Not found", { status: 404 });
    }
    if (requestUrl.hostname !== "erp") {
      return new Response("Not found", { status: 404 });
    }

    let pathname;
    try {
      pathname = decodeURIComponent(requestUrl.pathname);
    } catch {
      return new Response("Not found", { status: 404 });
    }
    const relativePath = pathname.replace(/^\/+/, "") || "index.html";
    const candidate = path.resolve(resolvedRoot, relativePath);
    const relativeCandidate = path.relative(resolvedRoot, candidate);
    if (relativeCandidate === ".." || relativeCandidate.startsWith(`..${path.sep}`) || path.isAbsolute(relativeCandidate)) {
      return new Response("Not found", { status: 404 });
    }

    let target = candidate;
    try {
      const stat = await fs.promises.stat(target);
      if (!stat.isFile()) target = path.join(resolvedRoot, "index.html");
    } catch {
      // Route paths are resolved by React Router; missing asset paths remain 404s.
      if (path.extname(relativePath)) return new Response("Not found", { status: 404 });
      target = path.join(resolvedRoot, "index.html");
    }

    try {
      return await net.fetch(pathToFileURL(target).toString());
    } catch {
      return new Response("Application resource unavailable", { status: 404 });
    }
  });

  session.defaultSession.webRequest.onHeadersReceived((details, callback) => {
    if (details.url.startsWith("app://erp/")) {
      callback({
        responseHeaders: {
          ...details.responseHeaders,
          "Content-Security-Policy": [contentSecurityPolicy(apiOrigin)],
          "X-Content-Type-Options": ["nosniff"],
        },
      });
      return;
    }
    callback({ responseHeaders: details.responseHeaders });
  });
  applicationProtocolRegistered = true;
}

async function ensureApplicationProtocol(apiOrigin) {
  if (app.isPackaged && !applicationProtocolRegistered) {
    await registerApplicationProtocol(apiOrigin);
  }
}

async function createMainWindow(apiOrigin) {
  const preloadPath = path.join(__dirname, "preload.cjs");
  const window = new BrowserWindow({
    width: 1440,
    height: 900,
    title: "Adinath Agro ERP",
    minWidth: 980,
    minHeight: 650,
    show: false,
    backgroundColor: "#f6f8fa",
    autoHideMenuBar: true,
    webPreferences: {
      preload: preloadPath,
      additionalArguments: [`--adinath-api-base-url=${encodeURIComponent(apiOrigin)}`],
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
      allowRunningInsecureContent: false,
      webviewTag: false,
    },
  });

  const allowedOrigin = app.isPackaged ? "app://erp" : DEV_URL;
  window.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  window.webContents.on("will-navigate", (event, targetUrl) => {
    if (!targetUrl.startsWith(`${allowedOrigin}/`) && targetUrl !== allowedOrigin) {
      event.preventDefault();
    }
  });
  window.webContents.on("will-redirect", (event, targetUrl) => {
    if (!targetUrl.startsWith(`${allowedOrigin}/`) && targetUrl !== allowedOrigin) {
      event.preventDefault();
    }
  });
  window.webContents.on("will-attach-webview", (event) => event.preventDefault());
  window.once("ready-to-show", () => {
    console.info("Adinath Agro desktop window is ready.");
    window.show();
  });
  window.webContents.on("did-fail-load", (_event, errorCode, errorDescription, failedUrl, isMainFrame) => {
    if (!isMainFrame) return;
    console.error("Adinath Agro desktop page failed to load.", { errorCode, errorDescription, failedUrl });
    window.show();
  });
  window.webContents.on("render-process-gone", (_event, details) => {
    console.error("Adinath Agro desktop renderer stopped.", details);
  });

  if (app.isPackaged) {
    await window.loadURL("app://erp/");
  } else {
    await window.loadURL(DEV_URL);
    if (process.env.ADINATH_OPEN_DEVTOOLS === "1") {
      window.webContents.openDevTools({ mode: "detach" });
    }
  }
}

async function saveApiOrigin(apiOrigin) {
  const configPath = path.join(app.getPath("userData"), "runtime-config.json");
  const temporaryPath = `${configPath}.${process.pid}.tmp`;
  await fs.promises.mkdir(path.dirname(configPath), { recursive: true });
  await fs.promises.writeFile(
    temporaryPath,
    `${JSON.stringify({ version: 1, apiBaseUrl: apiOrigin }, null, 2)}\n`,
    { encoding: "utf8", mode: 0o600, flag: "wx" },
  );
  await fs.promises.rename(temporaryPath, configPath);
}

function showServerSetupWindow() {
  if (setupWindow && !setupWindow.isDestroyed()) {
    setupWindow.focus();
    return;
  }

  const setupPath = path.join(__dirname, "setup.html");
  const setupUrl = pathToFileURL(setupPath).toString();
  setupWindow = new BrowserWindow({
    width: 560,
    height: 500,
    minWidth: 480,
    minHeight: 440,
    resizable: false,
    show: false,
    title: "Connect to Adinath Agro ERP",
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
      allowRunningInsecureContent: false,
      webviewTag: false,
    },
  });

  setupWindow.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  setupWindow.webContents.on("will-navigate", (event, targetUrl) => {
    if (targetUrl !== setupUrl) event.preventDefault();
  });
  setupWindow.once("ready-to-show", () => setupWindow?.show());
  setupWindow.on("closed", () => {
    setupWindow = null;
  });
  setupWindow.loadFile(setupPath);

  ipcMain.removeHandler("adinath:configure-api-origin");
  ipcMain.handle("adinath:configure-api-origin", async (event, value) => {
    if (!setupWindow || event.sender !== setupWindow.webContents) {
      throw new Error("ERP server configuration is available only in the setup window.");
    }

    const apiOrigin = normalizeApiOrigin(value, false);
    await saveApiOrigin(apiOrigin);
    await ensureApplicationProtocol(apiOrigin);
    await createMainWindow(apiOrigin);
    const configuredWindow = setupWindow;
    setupWindow = null;
    configuredWindow.close();
    return { ok: true };
  });
}

app.whenReady().then(async () => {
  try {
    session.defaultSession.setPermissionRequestHandler((_webContents, _permission, callback) => callback(false));
    session.defaultSession.setPermissionCheckHandler(() => false);
    const apiOrigin = getApiOrigin();
    if (apiOrigin) {
      await ensureApplicationProtocol(apiOrigin);
      await createMainWindow(apiOrigin);
    } else {
      showServerSetupWindow();
    }
  } catch (error) {
    dialog.showErrorBox("Adinath Agro ERP could not start", error.message || "The desktop configuration is invalid.");
    app.quit();
  }
});

app.on("activate", async () => {
  if (BrowserWindow.getAllWindows().length === 0) {
    try {
      const apiOrigin = getApiOrigin();
      if (!apiOrigin) {
        showServerSetupWindow();
        return;
      }
      await ensureApplicationProtocol(apiOrigin);
      await createMainWindow(apiOrigin);
    } catch (error) {
      dialog.showErrorBox("Adinath Agro ERP could not start", error.message || "The desktop configuration is invalid.");
    }
  }
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});
