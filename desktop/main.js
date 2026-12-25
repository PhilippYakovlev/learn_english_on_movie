// Desktop app: starts the same Python server as the browser version, with Python and ffmpeg from inside the app,
// and shows its page in a window.
const { app, BrowserWindow, Menu, dialog, ipcMain, shell } = require('electron');
const { spawn } = require('child_process');
const fs = require('fs');
const path = require('path');

const mac = process.platform === 'darwin', win = process.platform === 'win32';
if (process.env.LEM_USER_DATA) app.setPath('userData', process.env.LEM_USER_DATA); // for tests
const res = app.isPackaged ? process.resourcesPath : path.join(__dirname, 'vendor', `${mac ? 'mac' : 'win'}-${process.arch}`);
const player = app.isPackaged ? path.join(res, 'player') : path.join(__dirname, '..');
const home = () => path.join(app.getPath('userData'), 'player');
const PORT = '47650'; // always the same: the page keeps its place in each video under this address

let server, window, address, log = '';

function startServer() {
  fs.mkdirSync(home(), { recursive: true });
  const python = path.join(res, 'python', ...(win ? ['python.exe'] : ['bin', 'python3']));
  // -I: settings of another Python on this computer do not matter; -B: write nothing into the signed app
  server = spawn(python, ['-I', '-B', '-X', 'utf8', '-c', 'import sys, runpy; sys.path.insert(0, sys.argv[1]); sys.argv = [sys.argv[1] + "/server.py"]; runpy.run_path(sys.argv[0], run_name="__main__")', player], {
    cwd: home(), windowsHide: true,
    env: { ...process.env, WORD_PLAYER_HOME: home(), WORD_PLAYER_BIN: path.join(res, 'bin'), WORD_PLAYER_PORT: PORT },
  });
  return new Promise((done, fail) => {
    server.stdout.on('data', d => { const m = String(d).match(/http:\/\/127\.0\.0\.1:\d+\//); if (m) done(m[0]); });
    server.stderr.on('data', d => { log = (log + d).slice(-4000); });
    server.on('error', fail);
    server.on('exit', code => {
      fail(Error(log || `The player stopped (${code})`));
      if (address && !quitting) { dialog.showErrorBox('The player stopped', log.slice(-1500) || `Code ${code}`); app.quit(); }
    });
  });
}

function openWindow() {
  window = new BrowserWindow({
    width: 1200, height: 780, minWidth: 640, minHeight: 440, backgroundColor: '#0b0c0e', show: false,
    titleBarStyle: mac ? 'hiddenInset' : 'default', autoHideMenuBar: true,
    webPreferences: { preload: path.join(__dirname, 'preload.js'), autoplayPolicy: 'no-user-gesture-required' },
  });
  window.once('ready-to-show', () => window.show());
  window.on('closed', () => { window = null; });
  // only the player's own page lives in this window
  window.webContents.setWindowOpenHandler(({ url }) => { if (/^https:\/\//.test(url)) shell.openExternal(url); return { action: 'deny' }; });
  window.webContents.on('will-navigate', (e, url) => { if (!url.startsWith(address)) e.preventDefault(); });
  window.webContents.session.setPermissionRequestHandler((_, permission, answer) => answer(permission === 'fullscreen'));
  const full = on => window?.webContents.send('full', on);
  window.on('enter-full-screen', () => full(true)); window.on('leave-full-screen', () => full(false));
  window.loadURL(address);
}

ipcMain.handle('pick-folder', async e => {
  if (!e.senderFrame.url.startsWith(address)) return '';
  const r = await dialog.showOpenDialog(window, { title: 'Choose a folder with videos', buttonLabel: 'Choose', properties: ['openDirectory'] });
  return r.canceled ? '' : r.filePaths[0];
});

function menu() {
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    ...(mac ? [{ role: 'appMenu' }] : []),
    { label: 'File', submenu: [{ label: 'Show My Data Folder', click: () => shell.openPath(home()) }, { type: 'separator' }, { role: mac ? 'close' : 'quit' }] },
    { role: 'editMenu' },
    { label: 'View', submenu: [{ role: 'reload' }, { type: 'separator' }, { role: 'resetZoom' }, { role: 'zoomIn' }, { role: 'zoomOut' }, { type: 'separator' }, { role: 'togglefullscreen' }] },
    { role: 'windowMenu' },
    { role: 'help', submenu: [
      { label: 'About This Player', click: () => shell.openExternal('https://github.com/PhilippYakovlev/learn_english_on_movie') },
      { label: 'Licenses', click: () => shell.openPath(app.isPackaged ? path.join(res, 'THIRD-PARTY.md') : path.join(__dirname, 'THIRD-PARTY.md')) }] },
  ]));
}

let quitting = false;
if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on('second-instance', () => { if (window) { if (window.isMinimized()) window.restore(); window.focus(); } });
  app.on('before-quit', () => { quitting = true; server?.stdin.end(); }); // the server stops when its stdin closes
  app.on('window-all-closed', () => app.quit());
  app.whenReady().then(async () => {
    menu();
    try { address = await startServer(); openWindow(); }
    catch (e) { dialog.showErrorBox('The player could not start', String(e.message).slice(-1500)); app.quit(); }
  });
}
