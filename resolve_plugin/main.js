// Resolve Motion: Workflow Integration panel for DaVinci Resolve Studio.
// Opens a window inside Resolve (Workspace > Workflow Integrations > Resolve Motion)
// and starts the local Python backend if it isn't running yet.
const { app, BrowserWindow } = require('electron');
const { spawn } = require('child_process');
const http = require('http');
const path = require('path');
const os = require('os');
const fs = require('fs');

const PORT = 47821;
const HOME = path.join(os.homedir(), 'Movies', 'ResolveMotion');
const PY = path.join(HOME, '.venv', 'bin', 'python');

function ping(cb) {
  const req = http.get({ host: '127.0.0.1', port: PORT, path: '/api/ping', timeout: 800 },
    (res) => { res.resume(); cb(res.statusCode === 200); });
  req.on('error', () => cb(false));
  req.on('timeout', () => { req.destroy(); cb(false); });
}

function startBackend() {
  if (!fs.existsSync(PY)) return false;
  const log = fs.openSync(path.join(HOME, 'panel.log'), 'a');
  const p = spawn(PY, ['-m', 'amg.panel_server', '--port', String(PORT)],
    { detached: true, stdio: ['ignore', log, log], cwd: HOME });
  p.unref();
  return true;
}

function createWindow() {
  const win = new BrowserWindow({
    width: 1360, height: 860, minWidth: 520, minHeight: 600, title: 'Resolve Motion', backgroundColor: '#141414',
    webPreferences: { nodeIntegration: false, contextIsolation: true },
  });
  const tryLoad = (n) => ping((ok) => {
    if (ok) win.loadURL(`http://127.0.0.1:${PORT}/`);
    else if (n > 0) setTimeout(() => tryLoad(n - 1), 500);
    else win.loadFile(path.join(__dirname, 'error.html'));
  });
  ping((ok) => { if (!ok) startBackend(); tryLoad(40); });
}

app.whenReady().then(createWindow);
app.on('window-all-closed', () => app.quit());
