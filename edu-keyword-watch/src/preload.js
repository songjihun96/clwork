const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('api', {
  getState: () => ipcRenderer.invoke('state:get'),
  saveSettings: (patch) => ipcRenderer.invoke('settings:save', patch),
  startCrawl: () => ipcRenderer.invoke('crawl:start'),
  cancelCrawl: () => ipcRenderer.invoke('crawl:cancel'),
  onProgress: (fn) => ipcRenderer.on('crawl:progress', (_e, p) => fn(p)),
  updateItems: (ids, patch) => ipcRenderer.invoke('items:update', ids, patch),
  clearItems: () => ipcRenderer.invoke('items:clear'),
  openExternal: (url) => ipcRenderer.invoke('open:external', url),
  openSourcesFile: () => ipcRenderer.invoke('open:sourcesFile'),
  reloadSources: () => ipcRenderer.invoke('sources:reload'),
  keyStatus: () => ipcRenderer.invoke('keys:status'),
  testWriter: () => ipcRenderer.invoke('writer:test'),
  setKey: (which, value) => ipcRenderer.invoke('keys:set', which, value),
  chooseFolder: () => ipcRenderer.invoke('dialog:chooseFolder'),
  openPath: (p) => ipcRenderer.invoke('open:path', p),
  makeArticles: (ids) => ipcRenderer.invoke('article:make', ids),
  cancelArticles: () => ipcRenderer.invoke('article:cancel'),
  onArticleProgress: (fn) => ipcRenderer.on('article:progress', (_e, p) => fn(p)),
});
