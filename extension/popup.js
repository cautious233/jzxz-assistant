"use strict";
chrome.runtime.sendMessage({type:"wakeBridge"}).catch(()=>{});
const status = document.getElementById('status');
chrome.storage.local.get({ closeAds: true, auto2k: true }, settings => {
  if (chrome.runtime.lastError) {
    status.textContent = '读取设置失败，请重新打开。';
    return;
  }
  for (const key of ['closeAds', 'auto2k']) {
    const input = document.getElementById(key);
    input.checked = settings[key];
    input.disabled = false;
    input.addEventListener('change', () => {
      input.disabled = true;
      chrome.storage.local.set({ [key]: input.checked }, () => {
        input.disabled = false;
        if (chrome.runtime.lastError) {
          input.checked = !input.checked;
          status.textContent = '保存失败，请重试。';
        } else {
          status.textContent = '设置已保存';
        }
      });
    });
  }
});
