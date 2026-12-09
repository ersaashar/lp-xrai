import { app, BrowserWindow, Menu, ipcMain, shell, globalShortcut, dialog } from 'electron'
import { autoUpdater, UpdateInfo } from 'electron-updater'
import { fileURLToPath } from 'node:url'
import path from 'node:path'
import { spawn, ChildProcess } from 'node:child_process'
import fs from 'node:fs'
import http from 'node:http'
import { randomBytes } from 'node:crypto'
import { homedir } from 'node:os'

const __dirname = path.dirname(fileURLToPath(import.meta.url))

// Support relaunch in Dev mode by preserving the Vite URL
const args = process.argv.slice(1);
const devUrlArg = args.find(a => a.startsWith('--dev-url='))?.split('=')[1];

// ... (directory structure comments) ...
const APP_ROOT = path.join(__dirname, '..')
process.env.APP_ROOT = APP_ROOT

// 🚧 Use ['ENV_NAME'] avoid vite:define plugin - Vite@2.x
export const VITE_DEV_SERVER_URL = devUrlArg || process.env['VITE_DEV_SERVER_URL']
export const MAIN_DIST = path.join(APP_ROOT, 'dist-electron')
export const RENDERER_DIST = path.join(APP_ROOT, 'dist')

const VITE_PUBLIC = VITE_DEV_SERVER_URL ? path.join(APP_ROOT, 'public') : RENDERER_DIST
process.env.VITE_PUBLIC = VITE_PUBLIC

let win: BrowserWindow | null
let backendProcess: ChildProcess | null = null
let isQuitting = false;
let allowQuitProceed = false;
let isInstallingUpdate = false;
let updateReadyToInstall = false;

// Per-launch token shared with the backend so web pages cannot call the local API.
const LOCAL_API_TOKEN = randomBytes(32).toString('hex');

function localAuthHeader(): Record<string, string> {
  return { 'X-Xrai-Token': LOCAL_API_TOKEN };
}

// --- IPC: Get App Version ---
ipcMain.handle('get-app-version', () => {
  return app.getVersion();
});

ipcMain.handle('get-local-token', () => LOCAL_API_TOKEN);

// --- Graceful Shutdown Helper ---
async function shutdownBackendGracefully(): Promise<void> {
  if (!backendProcess || !app.isPackaged) return Promise.resolve();

  return new Promise((resolve) => {
    console.log('Requesting graceful backend shutdown...');
    
    // Set timeout - force kill after 5 seconds if it hangs
    const forceKillTimeout = setTimeout(() => {
      console.warn('Backend shutdown timed out, forcing kill...');
      backendProcess?.kill('SIGKILL');
      resolve();
    }, 5000);

    backendProcess?.once('exit', () => {
      console.log('Backend exited gracefully.');
      clearTimeout(forceKillTimeout);
      resolve();
    });

    const req = http.request({ 
      hostname: '127.0.0.1', 
      port: 18000, 
      path: '/api/shutdown', 
      method: 'POST',
      timeout: 2000,
      headers: localAuthHeader(),
    });

    req.on('error', (err) => {
      console.error('Shutdown request failed:', err.message);
      backendProcess?.kill(); // Fallback to normal kill if API is unreachable
      resolve();
    });

    req.end();
  });
}

// --- Auto Updater Logic ---
autoUpdater.autoDownload = true;
autoUpdater.autoInstallOnAppQuit = false;
autoUpdater.logger = null;
let updaterConfigured = false;
let updateCheckInFlight = false;
let updateErrorReported = false;
let startupAutoCheck = false;
let startupCheckTriggered = false;

function readStartupAutoCheck(): boolean {
  try {
    const config = JSON.parse(fs.readFileSync(path.join(homedir(), 'Documents', 'xrai', 'config.json'), 'utf8'));
    if (!config || typeof config !== 'object' || Array.isArray(config)) throw new Error();
    if (!('updates' in config)) return false;
    const updates = config.updates;
    if (!updates || typeof updates !== 'object' || Array.isArray(updates)) throw new Error();
    if (!('auto_check' in updates)) return false;
    if (typeof updates.auto_check !== 'boolean') throw new Error();
    return updates.auto_check;
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return false;
    console.warn('Unable to read automatic update preference; startup check disabled.');
    return false;
  }
}

function configureUpdater(): void {
  const rawBase = (process.env.XRAI_API_URL || '').trim().replace(/\/+$/, '');
  const key = (process.env.XRAI_API_KEY || '').trim();
  if (!rawBase || !/^https:\/\//i.test(rawBase) || !key || /[\s\\?#]/u.test(rawBase) || !/^[\x21-\x7e]+$/.test(key) || /^https:\/\/[^/]*@/i.test(rawBase)) return;
  try {
    const base = new URL(rawBase);
    if (base.protocol !== 'https:' || !base.hostname || base.username || base.password || base.port === '0') return;
    const host = base.hostname;
    if (!host.startsWith('[') && !host.replace(/\.$/, '').split('.').every(
      label => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/i.test(label)
    )) return;
    base.pathname = `${base.pathname.replace(/\/+$/, '')}/updates/`;
    const feed = base;
    autoUpdater.netSession.webRequest.onBeforeSendHeaders({ urls: ['<all_urls>'] }, (details, callback) => {
      try {
        const destination = new URL(details.url);
        if (destination.protocol !== 'https:' || destination.origin !== feed.origin || !destination.pathname.startsWith(feed.pathname)) {
          callback({ cancel: true });
          return;
        }
        callback({ requestHeaders: { ...details.requestHeaders, 'x-api-key': key } });
      } catch {
        callback({ cancel: true });
      }
    });
    autoUpdater.setFeedURL({ provider: 'generic', url: feed.href });
    updaterConfigured = true;
  } catch {
    // Invalid environment values leave the updater disabled.
  }
}

async function checkForApplicationUpdates(): Promise<void> {
  if (!app.isPackaged) {
    win?.webContents.send('update-error', 'unsupported');
    return;
  }
  if (!updaterConfigured) {
    win?.webContents.send('update-error', 'middleware_not_configured');
    return;
  }
  if (updateCheckInFlight || updateReadyToInstall) return;
  updateCheckInFlight = true;
  updateErrorReported = false;
  try {
    const result = await autoUpdater.checkForUpdates();
    await result?.downloadPromise;
  } catch {
    if (!updateErrorReported) win?.webContents.send('update-error', 'request_failed');
  } finally {
    updateCheckInFlight = false;
  }
}

autoUpdater.on('checking-for-update', () => {
  console.log('Checking for update...');
  win?.webContents.send('update-checking');
});

autoUpdater.on('update-available', (info: UpdateInfo) => {
  win?.webContents.send('update-available', info.version);
});

autoUpdater.on('update-not-available', () => {
  console.log('Update not available.');
  if (!updateReadyToInstall) {
    win?.webContents.send('update-not-available');
  }
});

autoUpdater.on('download-progress', (progress) => {
  win?.webContents.send('download-progress', progress.percent);
});

autoUpdater.on('update-downloaded', (_info: UpdateInfo) => {
  console.log('Update downloaded and ready to install');
  updateReadyToInstall = true;
  win?.webContents.send('update-ready');
});

autoUpdater.on('error', () => {
  updateErrorReported = true;
  win?.webContents.send('update-error', 'request_failed');
});

ipcMain.on('check-for-updates', () => {
  void checkForApplicationUpdates();
});

ipcMain.on('install-update', () => {
  if (!app.isPackaged || !updateReadyToInstall) return;
  isQuitting = true;
  isInstallingUpdate = true;
  app.quit();
});
// --------------------------

function createWindow() {
  console.log('Creating main window...');
  Menu.setApplicationMenu(null);
  win = new BrowserWindow({
    title: `${app.getName()} v${app.getVersion()}`,
    icon: path.join(VITE_PUBLIC, 'liolio-512x512.png'),
    autoHideMenuBar: true,
    frame: true,
    width: 1280,
    height: 800,
    webPreferences: {
      preload: path.join(__dirname, 'preload.mjs'),
      devTools: true,
    },
  })

  // Attach the launch token to every request aimed at the local backend.
  const backendOrigin = 'http://127.0.0.1:18000'
  win.webContents.session.webRequest.onBeforeSendHeaders(
    { urls: [`${backendOrigin}/*`] },
    (details, callback) => {
      callback({
        requestHeaders: {
          ...details.requestHeaders,
          'X-Xrai-Token': LOCAL_API_TOKEN,
        },
      })
    },
  )

  // Close behavior in packaged app:
  // - normal close when no update ready
  // - prompt choices if update already downloaded
  if (!VITE_DEV_SERVER_URL) {
    win.on('close', (e) => {
      if (isQuitting) return;

      if (updateReadyToInstall) {
        e.preventDefault();

        const choice = dialog.showMessageBoxSync(win!, {
          type: 'question',
          buttons: ['Install and Exit', 'Exit Without Installing', 'Cancel'],
          defaultId: 0,
          cancelId: 2,
          title: 'Update Ready',
          message: 'An update is ready to install.',
          detail: 'Choose Install and Exit to apply the update now, or exit without installing.',
        });

        if (choice === 0) {
          isQuitting = true;
          isInstallingUpdate = true;
          app.quit();
        } else if (choice === 1) {
          isQuitting = true;
          isInstallingUpdate = false;
          app.quit();
        }
        return;
      }

      isQuitting = true;
    });
  }

  win.webContents.on('did-finish-load', () => {
    win?.webContents.send('main-process-message', (new Date).toLocaleString())

    if (app.isPackaged && !startupCheckTriggered) {
      startupCheckTriggered = true;
      if (startupAutoCheck) void checkForApplicationUpdates();
    }
  })

  if (VITE_DEV_SERVER_URL) {
    win.loadURL(VITE_DEV_SERVER_URL)
  } else {
    win.loadFile(path.join(RENDERER_DIST, 'index.html'))
  }

  // Keyboard Shortcuts (Global) for DevTools
  win.webContents.on('before-input-event', (event, input) => {
    if (input.type === 'keyDown') {
      // Toggle DevTools (Ctrl+Shift+I or F12)
      if ((input.control && input.shift && input.key.toLowerCase() === 'i') || input.key === 'F12') {
        win?.webContents.toggleDevTools()
        event.preventDefault()
      }
    }
  })

  win.show();
}

// Quit when all windows are closed, except on macOS. There, it's common
// for applications and their menu bar to stay active until the user quits
// explicitly with Cmd + Q.
app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit()
    win = null
  }
})

// Main Quit Logic
app.on('before-quit', (e) => {
  if (app.isPackaged && isInstallingUpdate && !backendProcess && !allowQuitProceed) {
    e.preventDefault();
    allowQuitProceed = true;
    autoUpdater.quitAndInstall(false, true);
    return;
  }

  if (app.isPackaged && backendProcess && !allowQuitProceed) {
    e.preventDefault();
    allowQuitProceed = true;
    console.log('Initiating graceful shutdown before quit...');
    shutdownBackendGracefully().then(() => {
      if (isInstallingUpdate) {
        autoUpdater.quitAndInstall(false, true);
      } else {
        app.quit();
      }
    });
  }
});

app.on('will-quit', () => {
  // Unregister all shortcuts.
  try {
    if (app.isReady()) {
      globalShortcut.unregisterAll()
    }
  } catch {
    // Shortcuts might not have been registered
  }

  // Ensure processes are dead
  if (backendProcess) {
    backendProcess.kill()
    backendProcess = null
  }
})

// --- Single Instance Lock ---
const gotTheLock = app.requestSingleInstanceLock();

if (!gotTheLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (win) {
      if (win.isMinimized()) win.restore();
      win.focus();
    }
  });

  app.on('activate', () => {
    // On OS X it's common to re-create a window in the app when the
    // dock icon is clicked and there are no other windows open.
    if (BrowserWindow.getAllWindows().length === 0) {
      createWindow()
    }
  })

  app.whenReady().then(() => {
    if (app.isPackaged) {
      startupAutoCheck = readStartupAutoCheck();
      configureUpdater();
    }

    // Spawn Backend if packaged (Production)
    if (app.isPackaged) {
      const backendPath = path.join(process.resourcesPath, 'backend', 'run_server.exe')
      console.log('Launching backend from:', backendPath)

      // Kill any "zombie" processes from previous crashes
      if (process.platform === 'win32') {
        spawn('taskkill', ['/F', '/IM', 'run_server.exe', '/T']);
      }

      // Small delay to let taskkill finish
      setTimeout(() => {
        const backendEnv = {
          ...process.env,
          XRAI_APP_VERSION: app.getVersion(),
          XRAI_LOCAL_TOKEN: LOCAL_API_TOKEN,
        };
        backendProcess = spawn(backendPath, [], {
          cwd: path.dirname(backendPath),
          detached: false,
          stdio: 'pipe',
          env: backendEnv,
        })

        backendProcess.stdout?.on('data', (data) => console.log(`[Backend]: ${data}`));
        backendProcess.stderr?.on('data', (data) => console.error(`[Backend ERROR]: ${data}`));

        backendProcess.on('error', (err) => {
          console.error('Failed to start backend:', err)
        })
      }, 500);
    }

    // IPC: Reveal File in Explorer
    ipcMain.on('reveal-file', (_event, filePath) => {
      if (!filePath) return;

      let cleanPath = filePath.replace(/\//g, path.sep);
      
      if (process.platform === 'win32' && cleanPath.startsWith('\\') && cleanPath.length > 2 && cleanPath[2] === ':') {
          cleanPath = cleanPath.substring(1);
      }

      console.log(`[Reveal Request]: ${filePath} -> Cleaned: ${cleanPath}`);

      if (path.isAbsolute(cleanPath) && fs.existsSync(cleanPath)) {
          console.log(`[Reveal Success] Found Absolute Path: ${cleanPath}`);
          shell.showItemInFolder(cleanPath);
          return;
      }

      const documentsPath = app.getPath('documents');
      const projectRoot = path.resolve(__dirname, '..', '..');

      const possibleBases = [
          path.join(documentsPath, 'xrai', 'captures'),
          path.join(documentsPath, 'xrai', 'recordings'),
          path.join(projectRoot, 'backend', 'data', 'captures'),
          path.join(projectRoot, 'backend', 'data', 'recordings'),
          path.join(process.cwd(), 'backend', 'data', 'captures'),
          path.join(process.cwd(), 'backend', 'data', 'recordings'),
          path.join(process.cwd(), '..', 'backend', 'data', 'captures'),
          path.join(process.cwd(), '..', 'backend', 'data', 'recordings'),
      ];

      for (const base of possibleBases) {
          const fullPath = path.resolve(base, cleanPath);
          if (fs.existsSync(fullPath)) {
              console.log(`[Reveal Success] Found at: ${fullPath}`);
              shell.showItemInFolder(fullPath);
              return;
          }
      }

      console.warn(`[Reveal Failed] Could not find specific file. Opening parent directory...`);
      const fallbackDir = app.isPackaged 
          ? path.join(documentsPath, 'xrai') 
          : path.join(projectRoot, 'backend', 'data');
      
      if (fs.existsSync(fallbackDir)) {
          shell.openPath(fallbackDir);
      }
    });


    // IPC: Restart App
    ipcMain.on('restart-app', () => {
      console.log('Restarting app...');

      const relaunchWithArgs = () => {
        const relaunchArgs = process.argv.slice(1).filter(a => !a.startsWith('--dev-url='));
        if (VITE_DEV_SERVER_URL) {
          relaunchArgs.push(`--dev-url=${VITE_DEV_SERVER_URL}`);
        }
        app.relaunch({ args: relaunchArgs });
        BrowserWindow.getAllWindows().forEach(w => w.destroy());
        app.exit(0);
      };

      if (app.isPackaged && backendProcess) {
        isQuitting = true;
        shutdownBackendGracefully().then(() => {
          relaunchWithArgs();
        });
      } else {
        // Development: Just restart Electron, leave the terminal backend alone
        console.log('Dev restart: Relaunching Electron UI...');
        relaunchWithArgs();
      }
    });

    // IPC: Open URL in default external browser
    ipcMain.on('open-external-url', (_event, rawUrl) => {
      const url = typeof rawUrl === 'string' ? rawUrl.trim() : '';
      if (!url) return;
      shell.openExternal(url).catch((error) => {
        console.error('Failed to open external URL:', error);
      });
    });

    createWindow()
  })
}
