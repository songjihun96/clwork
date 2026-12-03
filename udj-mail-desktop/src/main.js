const { app, BrowserWindow, ipcMain, Tray, Menu, Notification, dialog, shell, nativeImage, session } = require('electron');
const path = require('path');
const os = require('os');
const fs = require('fs');

const SELFTEST = process.argv.includes('--selftest');
if (SELFTEST) app.setPath('userData', fs.mkdtempSync(path.join(os.tmpdir(), 'udjmail-selftest-')));

const store = require('./store');
const { AccountConn, testAccount, friendly } = require('./mail');

app.setAppUserModelId('kr.udj.mail-desktop');
if (!SELFTEST && !app.requestSingleInstanceLock()) { app.quit(); }

let win = null;
let tray = null;
let quitting = false;
const conns = new Map();
const unread = new Map();

const ICON = path.join(__dirname, '..', 'build', 'icon.png');
const TRAY_ICON = path.join(__dirname, '..', 'build', 'tray.png');

function send(ch, payload) { if (win && !win.isDestroyed()) win.webContents.send(ch, payload); }

const events = new (require('events').EventEmitter)();

function onConnEvent(type, payload) {
  events.emit(type, payload);
  if (type === 'newmail') {
    unread.set(payload.accountId, (unread.get(payload.accountId) || 0) + 1);
    updateTray();
    send('mail:new', payload);
    if (store.getSettings().notify && Notification.isSupported()) {
      const n = new Notification({ title: `${payload.from} → ${payload.email}`, body: payload.subject, icon: ICON, silent: false });
      n.on('click', () => { showWindow(); send('mail:open', payload); });
      n.show();
    }
  } else if (type === 'status') {
    send('account:status', payload);
  }
}

function connFor(id) {
  let c = conns.get(id);
  if (!c) {
    c = new AccountConn(store.getAccount(id), onConnEvent);
    conns.set(id, c);
    c.startWatch();
  }
  return c;
}

async function resetConn(id) {
  const c = conns.get(id);
  if (c) { conns.delete(id); await c.close(); }
}

function updateTray() {
  if (!tray) return;
  const n = [...unread.values()].reduce((a, b) => a + b, 0);
  tray.setToolTip(n ? `우리동네 메일 - 새 메일 ${n}통` : '우리동네 메일');
  if (win) win.setOverlayIcon(n ? nativeImage.createFromPath(TRAY_ICON) : null, n ? `새 메일 ${n}통` : '');
}

function showWindow() {
  if (!win) createWindow();
  if (win.isMinimized()) win.restore();
  win.show();
  win.focus();
  unread.clear();
  updateTray();
}

function createWindow() {
  win = new BrowserWindow({
    width: 1280, height: 820, minWidth: 900, minHeight: 560,
    title: '우리동네 메일', icon: ICON, show: false, autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true, nodeIntegration: false, sandbox: true, webviewTag: false,
      spellcheck: false,
    },
  });
  win.removeMenu();
  win.loadFile(path.join(__dirname, 'renderer', 'index.html'));
  win.once('ready-to-show', () => { if (!process.argv.includes('--hidden') && !SELFTEST) win.show(); });
  // 메일 안의 링크는 기본 브라우저로만 연다
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^(https?:|mailto:)/i.test(url)) shell.openExternal(url);
    return { action: 'deny' };
  });
  win.webContents.on('will-navigate', (e, url) => { if (!url.startsWith('file:')) e.preventDefault(); });
  win.webContents.on('will-frame-navigate', (e) => { if (!e.url.startsWith('about:') && !e.url.startsWith('file:')) { e.preventDefault(); if (/^(https?:|mailto:)/i.test(e.url)) shell.openExternal(e.url); } });
  win.on('close', (e) => {
    if (!quitting && store.getSettings().closeToTray && !SELFTEST) { e.preventDefault(); win.hide(); }
  });
  win.on('focus', () => { unread.clear(); updateTray(); });
}

function createTray() {
  tray = new Tray(nativeImage.createFromPath(TRAY_ICON));
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: '열기', click: showWindow },
    { label: '새 메일 쓰기', click: () => { showWindow(); send('ui:compose'); } },
    { type: 'separator' },
    { label: '끝내기', click: () => { quitting = true; app.quit(); } },
  ]));
  tray.on('click', showWindow);
  updateTray();
}

function applyAutostart() {
  if (SELFTEST || !app.isPackaged) return;
  app.setLoginItemSettings({ openAtLogin: !!store.getSettings().autostart, args: ['--hidden'] });
}

// ---------------------------------------------------------------- IPC
function handle(ch, fn) {
  ipcMain.handle(ch, async (_e, ...args) => {
    try { return { ok: true, data: await fn(...args) }; }
    catch (e) { return { ok: false, error: e && e.message ? e.message : String(e) }; }
  });
}

handle('accounts:list', () => store.listAccounts());
handle('accounts:test', (input) => testAccount(input));
handle('accounts:save', async (input) => {
  if (input.password) await testAccount({ ...store.load().accounts.find((a) => a.id === input.id), ...input });
  const a = await store.upsertAccount(input);
  await resetConn(a.id);
  connFor(a.id);
  return a;
});
handle('accounts:remove', async (id) => { await resetConn(id); store.removeAccount(id); return true; });
handle('folders', (id) => connFor(id).folders());
handle('folders:create', (id, name) => connFor(id).createFolder(name));
handle('list', (id, folder, opts) => connFor(id).list(folder, opts));
handle('list:unified', async (opts = {}) => {
  const accs = store.listAccounts();
  const res = await Promise.allSettled(accs.map((a) => connFor(a.id).list('INBOX', { pageSize: opts.pageSize || 60, query: opts.query || '' })));
  const items = [];
  const errors = [];
  res.forEach((r, i) => { if (r.status === 'fulfilled') items.push(...r.value.items); else errors.push(`${accs[i].email}: ${friendly(r.reason)}`); });
  items.sort((a, b) => b.date - a.date);
  return { total: items.length, items, errors };
});
handle('message', (id, folder, uid, opts) => connFor(id).get(folder, uid, { showImages: store.getSettings().showImages, ...(opts || {}) }));
handle('message:seen', (id, folder, uid, seen) => connFor(id).setSeen(folder, uid, seen));
handle('message:delete', (id, folder, uid) => connFor(id).remove(folder, uid));
handle('message:junk', (id, folder, uid) => connFor(id).junk(folder, uid));
handle('message:move', (id, folder, uid, target) => connFor(id).move(folder, uid, target));
handle('attachment:save', async (id, folder, uid, idx, filename) => {
  const r = await dialog.showSaveDialog(win, { defaultPath: path.join(app.getPath('downloads'), filename || 'attachment') });
  if (r.canceled || !r.filePath) return null;
  await connFor(id).saveAttachment(folder, uid, idx, r.filePath);
  return r.filePath;
});
handle('attachment:open-folder', (p) => { shell.showItemInFolder(p); return true; });
handle('files:pick', async () => {
  const r = await dialog.showOpenDialog(win, { properties: ['openFile', 'multiSelections'] });
  if (r.canceled) return [];
  return r.filePaths.map((p) => ({ path: p, name: path.basename(p), size: fs.statSync(p).size }));
});
handle('send', (id, draft) => connFor(id).send(draft));
handle('settings:get', () => store.getSettings());
handle('settings:set', (s) => { const r = store.setSettings(s); applyAutostart(); return r; });
handle('templates:get', () => store.getTemplates());
handle('templates:set', (list) => store.setTemplates(list));
handle('app:info', () => ({ version: app.getVersion() }));

// ---------------------------------------------------------------- 시작
app.on('second-instance', showWindow);
app.on('before-quit', () => { quitting = true; });
app.on('window-all-closed', () => { if (SELFTEST) app.quit(); });

app.whenReady().then(async () => {
  // 카메라·마이크·위치 등 권한 요청은 모두 거절
  session.defaultSession.setPermissionRequestHandler((_wc, _perm, cb) => cb(false));
  createWindow();
  if (!SELFTEST) createTray();
  applyAutostart();
  for (const a of store.listAccounts()) connFor(a.id);
  if (SELFTEST) {
    require('./selftest')({ win, store, connFor, events })
      .then((ok) => app.exit(ok ? 0 : 1))
      .catch((e) => { console.error('SELFTEST FAIL', e); app.exit(1); });
  }
});
