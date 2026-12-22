(() => {
  "use strict";
  const titleSelector = '[class*="option_title_text_"]';
  const triggerSelector = '[class*="operate_box_"]';
  const optionSelector = '[class*="option_box_"]';
  let initialized = new WeakMap();
  let route = location.href;
  let dismissUntil = Date.now() + 15000;
  let timer;
  let pending;
  let settings;

  function visible(element) {
    return element && element.getClientRects().length > 0 &&
      getComputedStyle(element).visibility !== "hidden" &&
      !element.closest('[hidden], [aria-hidden="true"]');
  }

  function enabled(element) {
    return !element.closest('[disabled], [aria-disabled="true"], [class*="disabled"]');
  }

  const campaignMedia = 'img[src*="/jzxz_advert/"], img[alt*="活动海报"], [aria-label="查看活动详情"]';
  const popupScope = '[role="dialog"], [aria-modal="true"], .ant-modal-body, .micro-modal-body, [class*="popup_window"], [class*="popup_content"]';
  function campaignClose() {
    const buttons = document.querySelectorAll('button[aria-label], [role="button"][aria-label]');
    for (const button of buttons) {
      const label = button.getAttribute('aria-label');
      if (/^关闭.{0,10}(活动|促销|广告|优惠|横幅)/.test(label) && visible(button) && enabled(button)) return button;
    }
    // 活动图片与关闭控件必须属于同一个弹层，避免误点海报或工作区按钮。
    for (const media of document.querySelectorAll(campaignMedia)) {
      if (!visible(media) || media.closest('[class*="image-preview"], [class*="image_preview"]')) continue;
      let scope = media.closest(popupScope);
      while (scope) {
        const close = [...scope.querySelectorAll('button, [role="button"], .ant-modal-close, .micro-modal-close')].find(el =>
          visible(el) && enabled(el) && !el.contains(media) && (
            /^(关闭|close|dismiss|×|✕)$/i.test((el.getAttribute('aria-label') || el.title || el.textContent).trim()) ||
            /(?:^|[-_])close(?:[-_]|$)/i.test(el.className) || el.querySelector('[data-icon="close-circle"], [data-icon="close"]')
          ));
        if (close) return close;
        scope = scope.parentElement?.closest(popupScope);
      }
    }
  }

  let lastCampaignClick = -Infinity;
  function dismissPopups() {
    if (!settings.closeAds) return;
    if (Date.now() - lastCampaignClick >= 800) {
      const close = campaignClose();
      if (close) {
        lastCampaignClick = Date.now();
        close.click();
        return;
      }
    }
    if (Date.now() > dismissUntil || dismissUntil === 0) return;
    const close = [...document.querySelectorAll(
      '.micro-modal-close, .ant-modal-close, .micro-drawer-close, .ant-drawer-close,' +
      '.micro-alert-close-icon, .ant-alert-close-icon,' +
      '.micro-image-preview-operations-operation-close,' +
      '[role="dialog"] [aria-label="close"], [role="dialog"] [aria-label="Close"],' +
      '[role="dialog"] [aria-label="关闭"]'
    )].find(element => visible(element) && enabled(element));
    if (close) {
      close.click();
      return;
    }
    // shortcut: 没有关闭按钮的弹窗只尝试网站原生遮罩，新增自定义弹窗时补充其关闭控件。
    const mask = [...document.querySelectorAll(
      '.micro-drawer-mask, .ant-drawer-mask, .micro-modal-mask, .ant-modal-mask'
    )].find(visible);
    if (mask) mask.click();
  }

  function signature(trigger) {
    const editor = trigger.closest('[role="button"]') || trigger.parentElement;
    return [...editor.querySelectorAll(titleSelector)]
      .filter(element => !element.closest(triggerSelector))
      .map(element => element.textContent.trim()).join('|');
  }

  globalThis.jzxzKeepQuality = () => {
    for (const trigger of document.querySelectorAll(triggerSelector)) {
      if (visible(trigger)) initialized.set(trigger, signature(trigger));
    }
    pending = undefined;
  };

  function setDefaults() {
    if (!settings.auto2k || !/^\/ai\/banana_modifier\/operate\/?$/.test(location.pathname)) {
      if (pending?.trigger.isConnected && pending.trigger.classList.contains('micro-popover-open')) {
        pending.trigger.click();
      }
      pending = undefined;
      return;
    }
    if (pending) {
      if (!pending.trigger.isConnected) {
        pending = undefined;
        return;
      }
      const option = [...pending.trigger.querySelectorAll(optionSelector)].find(element =>
        visible(element) && enabled(element) &&
        /^2k$/i.test(element.querySelector('[class*="option_label_"]')?.textContent.trim() || '')
      );
      if (option) {
        const trigger = pending.trigger;
        option.click();
        pending = undefined;
        // 只有扩展自己打开的菜单才自动收起。
        if (trigger.classList.contains('micro-popover-open')) trigger.click();
      } else if (Date.now() > pending.until) {
        const trigger = pending.trigger;
        pending = undefined;
        if (trigger.classList.contains('micro-popover-open')) trigger.click();
      }
      return;
    }
    for (const trigger of document.querySelectorAll(triggerSelector)) {
      if (!visible(trigger) || !enabled(trigger)) continue;
      const quality = [...trigger.querySelectorAll(titleSelector)]
        .find(element => /^[124]k$/i.test(element.textContent.trim()));
      if (!quality) continue;
      const model = signature(trigger);
      if (initialized.get(trigger) === model) continue;
      initialized.set(trigger, model);
      if (/^2k$/i.test(quality.textContent.trim())) continue;
      // 用户正在操作菜单时，留给用户选择。
      if (trigger.classList.contains('micro-popover-open')) continue;
      pending = { trigger, until: Date.now() + 2500 };
      trigger.click();
      break;
    }
  }

  function run() {
    timer = undefined;
    if (!settings || globalThis.jzxzRenderBusy) return;
    if (location.href !== route) {
      route = location.href;
      dismissUntil = Date.now() + 15000;
      initialized = new WeakMap();
      pending = undefined;
    }
    dismissPopups();
    setDefaults();
  }

  function schedule() {
    if (!timer) timer = setTimeout(run, 120);
  }

  document.addEventListener('pointerdown', event => {
    if (event.isTrusted) dismissUntil = 0;
  }, true);
  document.addEventListener('keydown', event => {
    if (event.isTrusted) dismissUntil = 0;
  }, true);
  new MutationObserver(schedule).observe(document.documentElement, {
    childList: true, subtree: true, attributes: true,
    attributeFilter: ['class', 'style', 'hidden', 'aria-hidden', 'disabled']
  });
  setInterval(schedule, 1000);
  function wakeBridge() {
    try {
      if (chrome.runtime.id) chrome.runtime.sendMessage?.({type:'wakeBridge'})?.catch(()=>{});
    } catch { /* Extension reloaded. A new page will own the connection. */ }
  }
  wakeBridge();
  const wakeOnRenderPage=()=>{
    if (/^\/ai\/banana_modifier\/operate\/?$/.test(location.pathname)) wakeBridge();
  };
  window.addEventListener('pageshow',wakeOnRenderPage);
  document.addEventListener('visibilitychange',wakeOnRenderPage);
  setInterval(wakeOnRenderPage,15000);
  chrome.storage.local.get({ closeAds: true, auto2k: true }, saved => {
    if (chrome.runtime.lastError) return;
    settings = saved;
    schedule();
  });
  chrome.storage.onChanged.addListener((changes, area) => {
    if (area !== 'local' || !settings) return;
    for (const key of ['closeAds', 'auto2k']) {
      if (changes[key]) settings[key] = changes[key].newValue ?? true;
    }
    if (changes.auto2k) initialized = new WeakMap();
    if (changes.closeAds?.newValue) dismissUntil = Date.now() + 15000;
    schedule();
  });
})();
