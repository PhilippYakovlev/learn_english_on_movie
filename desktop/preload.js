const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('app', { platform: process.platform === 'darwin' ? 'mac' : 'win', pickFolder: () => ipcRenderer.invoke('pick-folder') });
ipcRenderer.on('full', (_, on) => document.documentElement.classList.toggle('full', on));
