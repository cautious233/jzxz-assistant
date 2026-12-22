const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { parseHTML } = require('linkedom');
const source = fs.readFileSync(__dirname + '/../extension/content.js', 'utf8');
function fixture({ disabled = false, has2k = true, path = '/ai/banana_modifier/operate', settings = {} } = {}) {
  const { document, window } = parseHTML(`<html><body>
    <button class="micro-modal-close">close</button>
    <div role="button"><div class="option_title_text_model">Seedream</div>
    <div class="operate_box_a" ${disabled ? 'aria-disabled="true"' : ''}>
      <span class="option_title_text_quality">1k</span>
      <div class="menu" hidden>${has2k ? '<div class="option_box_a"><span class="option_label_a">2k</span></div>' : ''}</div>
    </div></div></body></html>`);
  let now = 1000, next, interval, closed = 0, selected = 0, opens = 0;
  const trigger = document.querySelector('.operate_box_a');
  const quality = document.querySelector('.option_title_text_quality');
  const menu = document.querySelector('.menu');
  window.Element.prototype.getClientRects = function () { return this.closest('[hidden]') ? [] : [{}]; };
  trigger.click = () => {
    opens++;
    const open = trigger.classList.toggle('micro-popover-open');
    menu.hidden = !open;
  };
  document.querySelector('.micro-modal-close').click = () => closed++;
  const option = document.querySelector('.option_box_a');
  if (option) option.click = () => { selected++; quality.textContent = '2k'; };
  const location = { href: 'https://www.jzxz.com' + path, pathname: path.split('?')[0] };
  let onChange;
  vm.runInNewContext(source, {
    document, window, location, Date: { now: () => now },
    chrome: { runtime: {}, storage: {
      local: { get: (defaults, callback) => callback({ ...defaults, ...settings }) },
      onChanged: { addListener: callback => { onChange = callback; } }
    } },
    getComputedStyle: () => ({ visibility: 'visible' }),
    setTimeout: cb => { next = cb; return 1; },
    setInterval: (cb,ms) => { if(ms===1000)interval = cb; },
    MutationObserver: class { observe() {} }
  });
  const tick = () => { interval(); const cb = next; next = undefined; cb?.(); };
  return { document, location, quality, tick, change: changes => onChange(changes, 'local'), advance: ms => { now += ms; }, stats: () => ({ closed, selected, opens }) };
}
const f = fixture();
f.tick(); f.tick();
assert.equal(f.quality.textContent, '2k');
assert.equal(f.stats().opens, 2, 'open and close only the extension-owned menu');
f.quality.textContent = '1k'; f.tick();
assert.equal(f.stats().selected, 1, 'preserve manual quality override');
f.document.querySelector('.option_title_text_model').textContent = 'Banana';
f.tick(); f.tick();
assert.equal(f.stats().selected, 2, 'default again after switching models');
f.quality.textContent = '1k'; f.location.href += '?agent=2';
f.tick(); f.tick();
assert.equal(f.stats().selected, 3, 'default again after route changes');
f.advance(16000);
const closed = f.stats().closed; f.tick();
assert.equal(f.stats().closed, closed, 'keep popups opened after startup');
const disabled = fixture({ disabled: true }); disabled.tick(); disabled.tick();
assert.equal(disabled.stats().selected, 0);
const unavailable = fixture({ has2k: false }); unavailable.tick(); unavailable.advance(3000); unavailable.tick(); unavailable.tick();
assert.equal(unavailable.stats().opens, 2, 'stop retrying unsupported models');
const home = fixture({ path: '/ai/banana_modifier/' }); home.tick(); home.tick();
assert.equal(home.stats().opens, 0, 'never open quality menus on the agent homepage');
const query = fixture({ path: '/ai/banana_modifier/operate?source=index' }); query.tick(); query.tick();
assert.equal(query.stats().selected, 1, 'operate page with query parameters is supported');
const off = fixture({ settings: { closeAds: false, auto2k: false } }); off.tick(); off.tick();
assert.deepEqual(off.stats(), { closed: 0, selected: 0, opens: 0 });
off.change({ auto2k: { newValue: true } }); off.tick(); off.tick();
assert.equal(off.stats().selected, 1, 'apply enabling 2K without reloading the page');
off.quality.textContent = '1k'; off.change({ auto2k: { newValue: false } }); off.tick(); off.tick();
assert.equal(off.stats().selected, 1, 'disabled 2K stays off');
off.change({ closeAds: { newValue: true } }); off.tick();
assert.ok(off.stats().closed > 0, 'ad switch applies immediately');
const manifest = JSON.parse(fs.readFileSync(__dirname + '/../extension/manifest.json'));
assert.equal(manifest.action.default_popup, 'popup.html');
assert.equal(manifest.background.service_worker, 'bridge.js');
home.advance(20000);
const banner = home.document.createElement('button');
banner.setAttribute('aria-label', '关闭当前活动横幅');
home.document.body.appendChild(banner);
let campaigns = 2;
banner.click = () => { if (--campaigns === 0) banner.remove(); };
home.change({ closeAds: { newValue: false } }); home.tick();
assert.equal(campaigns, 2);
home.change({ closeAds: { newValue: true } }); home.advance(20000); home.tick();
assert.equal(campaigns, 1);
home.advance(1000); home.tick();
assert.equal(campaigns, 0);
console.log('PASS: quality defaults, manual override, routes, toggles, disabled/unsupported models, startup popups, settings popup manifest');

const ads = fixture();
ads.advance(20000);
ads.document.body.insertAdjacentHTML('beforeend', `
  <div role="dialog"><button aria-label="关闭">图片预览</button></div>
  <div class="ant-modal-body"><div class="popup_window">
    <button aria-label="查看活动详情"><img alt="活动海报" src="/jzxz_advert/test.png"></button>
    <button aria-label="关闭活动弹窗" class="module_close_button"><span data-icon="close-circle"></span></button>
  </div></div>`);
const adClose = ads.document.querySelector('[aria-label="关闭活动弹窗"]');
let dismissals = 0;
adClose.click = () => dismissals++;
ads.document.querySelector('[aria-label="查看活动详情"]').click = () => assert.fail('clicked promotion');
ads.document.querySelector('[aria-label="关闭"]').click = () => assert.fail('closed preview');
ads.tick(); assert.equal(dismissals, 1);
adClose.removeAttribute('aria-label');
ads.advance(1000); ads.tick(); assert.equal(dismissals, 2);
ads.change({ closeAds: { newValue: false } });
ads.advance(1000); ads.tick(); assert.equal(dismissals, 2);
