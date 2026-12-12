const { contextBridge, ipcRenderer } = require('electron');

async function call(ch, ...args) {
  const r = await ipcRenderer.invoke(ch, ...args);
  if (!r.ok) throw new Error(r.error);
  return r.data;
}

contextBridge.exposeInMainWorld('mail', {
  accounts: () => call('accounts:list'),
  testAccount: (a) => call('accounts:test', a),
  saveAccount: (a) => call('accounts:save', a),
  removeAccount: (id) => call('accounts:remove', id),
  folders: (id) => call('folders', id),
  createFolder: (id, name) => call('folders:create', id, name),
  list: (id, folder, opts) => call('list', id, folder, opts),
  listUnified: (opts) => call('list:unified', opts),
  message: (id, folder, uid, opts) => call('message', id, folder, uid, opts),
  setSeen: (id, folder, uid, seen) => call('message:seen', id, folder, uid, seen),
  remove: (id, folder, uid) => call('message:delete', id, folder, uid),
  junk: (id, folder, uid) => call('message:junk', id, folder, uid),
  move: (id, folder, uid, target) => call('message:move', id, folder, uid, target),
  saveAttachment: (id, folder, uid, idx, name) => call('attachment:save', id, folder, uid, idx, name),
  showInFolder: (p) => call('attachment:open-folder', p),
  pickFiles: () => call('files:pick'),
  send: (id, draft) => call('send', id, draft),
  settings: () => call('settings:get'),
  setSettings: (s) => call('settings:set', s),
  templates: () => call('templates:get'),
  setTemplates: (l) => call('templates:set', l),
  info: () => call('app:info'),
  on: (ch, fn) => {
    const allowed = ['mail:new', 'mail:open', 'account:status', 'ui:compose'];
    if (!allowed.includes(ch)) return;
    ipcRenderer.on(ch, (_e, p) => fn(p));
  },
});
