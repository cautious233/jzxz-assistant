const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const event = () => ({addListener(fn) { this.receive = fn; }});
const responses = [], timers = new Map();
let finish, counter = 0, calls = 0, reloads = 0;
const chrome = {
  tabs: {sendMessage() { calls++; return new Promise(resolve => { finish = resolve; }); }},
  runtime: {
    onInstalled: event(), onStartup: event(), onMessage: event(),
    reload() { reloads++; },
    connectNative: () => port,
    getManifest: () => ({version: '1.4.1'})
  },
  storage: {local: {get: async defaults => defaults}}
};
const port = {onDisconnect: event(), onMessage: event(), postMessage: msg => responses.push(msg)};
const context = {
  chrome,
  setTimeout(fn, ms) { timers.set(++counter, {fn,ms}); return counter; },
  clearTimeout(id) { timers.delete(id); }
};
vm.runInNewContext(fs.readFileSync(__dirname+'/../extension/bridge.js','utf8'),context);
async function send(method,args) {
  await port.onMessage.receive({id:'test',method,args});
  return responses.pop();
}
(async () => {
  const read = () => send('list_render_jobs',{tab_id:1,limit:2,async_history:true});
  const first = read();
  [...timers.values()].find(t => t.ms===8000).fn();
  assert.equal((await first).result.history_pending,true);
  finish({result:[{id:'found'}]});
  assert.equal((await read()).result[0].id,'found');
  assert.equal(calls,1);
  const fresh = read();
  finish({result:[]});
  await fresh;
  assert.equal(calls,2);
  assert.match((await send('computer_use',{})).error,/仅接受/);
  assert.equal((await send('get_settings',{})).result.can_reload_self,true);
  const reload = () => send('get_settings',{maintenance:'reload_self'});
  assert.equal((await reload()).result.scheduled,true);
  assert.match((await reload()).error,/重载/);
  assert.equal(reloads,0);
  [...timers.values()].find(t => t.ms===600).fn();
  assert.equal(reloads,1);
  console.log('PASS: delayed reply, read freshness, operation allowlist and single extension reload');
})().catch(e => { console.error(e); process.exitCode = 1; });
