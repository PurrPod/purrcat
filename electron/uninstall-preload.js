const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('uninstallApi', {
  getInfo: () => ipcRenderer.invoke('uninstall:get-info'),
  run: (options) => ipcRenderer.invoke('uninstall:run', options),
  close: () => ipcRenderer.send('uninstall:close'),
});
