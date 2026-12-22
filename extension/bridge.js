'use strict';
const operateURL='https://www.jzxz.com/ai/banana_modifier/operate';
// Keep only a requested history read in memory. A slow renderer can answer after the
// first caller's deadline. Never cache upload, editor, account or submission calls.
const pendingReads=new Map();
async function readHistory(tabId,method,args){
  const key=JSON.stringify([tabId,method,args.job_id||'',args.limit||0,args.job_time||'',args.job_prompt||'']);
  let entry=pendingReads.get(key);
  if(entry&&Date.now()-entry.started>180000){pendingReads.delete(key);entry=null;}
  if(!entry){
    if(pendingReads.size>=12)throw Error('历史读取繁忙，请稍后核验');
    entry={started:Date.now()};
    pendingReads.set(key,entry);
    const forget=()=>{if(pendingReads.get(key)===entry)pendingReads.delete(key);};
    const timer=setTimeout(forget,180000);
    entry.promise=chrome.tabs.sendMessage(tabId,{type:'jzxz-render',method,args},{frameId:0})
      .catch(e=>({error:e.message})).then(r=>{
        clearTimeout(timer);
        entry.expiry=setTimeout(forget,60000);
        return r||{error:'未收到页面回执'};
      });
  }
  let timer;
  try{
    const result=await Promise.race([entry.promise,new Promise(resolve=>{
      timer=setTimeout(()=>resolve({waiting:true}),8000);
    })]);
    if(result.waiting)return {result:{history_pending:true,tab_id:tabId}};
    clearTimeout(entry.expiry);
    if(pendingReads.get(key)===entry)pendingReads.delete(key);
    return result;
  }finally{clearTimeout(timer);}
}
chrome.tabs.onRemoved?.addListener(tabId=>{
  for(const key of pendingReads.keys())if(JSON.parse(key)[0]===tabId)pendingReads.delete(key);
});

async function pageMessage(tabId,method,args={}){
  if(args.async_history===true && (method==='list_render_jobs'||method==='get_render_job'))return readHistory(tabId,method,args);
  let timer;
  const deadline=method==='ping'?1000:method==='upload_finish'?60000:45000;
  try{
    return await Promise.race([
      chrome.tabs.sendMessage(tabId,{type:'jzxz-render',method,args},{frameId:0}),
      new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error(
        '标签页 '+tabId+' 响应超时，只通过 MCP 核对草稿或任务记录，未重发'
      )),deadline);})
    ]);
  }finally{clearTimeout(timer);}
}
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function pages() {
  const tabs=await chrome.tabs.query({});
  const matches=await Promise.all(tabs.map(async t=>{
    try {if((await pageMessage(t.id,'ping'))?.result) return {tab_id:t.id,active:t.active};}catch{}
  }));
  return matches.filter(Boolean);
}
const renderMethods=new Set(['open_render_page','get_render_state','prepare_render','upload_begin',
  'upload_chunk','upload_finish','upload_abort','submit_render','list_render_jobs','get_render_job']);
async function render(method,args) {
  if(!renderMethods.has(method))throw Error('仅接受建筑学长 MCP 业务操作');
  if(method==='submit_render' && args.render_protocol!==2)throw Error('MCP 版本不匹配，未提交');
  if(method==='open_render_page') {
    const matches=args.new_tab?[]:await pages();
    if(matches.length) return {pages:matches};
    const t=await chrome.tabs.create({url:operateURL,active:args.foreground===true});
    for(let i=0;i<100;i++){
      try {if((await pageMessage(t.id,'ping'))?.result) return {pages:[{tab_id:t.id,active:args.foreground===true}]};}catch{}
      await delay(200);
    }
    throw Error('操作页未就绪，标签页 '+t.id+'；请检查登录状态');
  }
  let tabId=args.tab_id;
  if(tabId===undefined){
    const matches=await pages();
    if(matches.length!==1)throw Error('请用 open_render_page 获取工作页并指定 tab_id');
    tabId=matches[0].tab_id;
  }
  const send=async()=>{
    const r=await pageMessage(tabId,method,args);
    if(!r || r.error) throw Error(r?.error||'标签页不是建筑学长操作页');
    return r.result;
  };
  if(method!=='submit_render') return send();
  const key='submit:'+args.request_id;
  const prior=(await chrome.storage.session.get(key))[key];
  if(prior){
    if(prior.tab_id!==tabId||prior.token!==args.draft_token) throw Error('此 request_id 已用于其他草稿');
    if(prior.job)return prior.job;
    throw Error('此提交已尝试，请先查询该页生成记录，避免重复扣次');
  }
  const claim={token:args.draft_token,tab_id:tabId};
  await chrome.storage.session.set({[key]:claim});
  const job=await send();
  await chrome.storage.session.set({[key]:{...claim,job}});
  return job;
}
let port, retryTimer, backoff=500;
let activeRequests=0,reloadPending=false;
function reloadSelf(){
  if(reloadPending||activeRequests!==1)throw Error('有操作进行中，未重载');
  reloadPending=true;
  setTimeout(()=>chrome.runtime.reload(),600);
  return {scheduled:true,version:chrome.runtime.getManifest().version};
}
function retry(){
  clearTimeout(retryTimer);
  retryTimer=setTimeout(connect, backoff);
  backoff=Math.min(backoff*2,15000);
}
function connect(){
  if(port)return;
  clearTimeout(retryTimer);
  let current;
  try{current=chrome.runtime.connectNative('com.jzxz.assistant');}catch{retry();return;}
  port=current;
  current.onDisconnect.addListener(()=>{
    void chrome.runtime.lastError;
    if(port!==current)return;
    port=undefined;
    retry(); // Reconnect transport only. Never replay uploads or submissions.
  });
  current.onMessage.addListener(async ({id,method,args})=>{
    activeRequests++;
    try{
      if(reloadPending)throw Error('扩展正在重载，稍后只读复查');
      backoff=500;
      let result;
      if(method==='get_settings' && args?.maintenance==='reload_self'){
        result=reloadSelf();
      }else if(method==='get_settings'||method==='set_settings'){
        if(method==='set_settings'){
          const entries=Object.entries(args);
          if(!entries.length||!entries.every(([k,v])=>['auto2k','closeAds'].includes(k)&&typeof v==='boolean'))throw Error('参数无效');
          await chrome.storage.local.set(args);
        }
        result={...await chrome.storage.local.get({closeAds:true,auto2k:true}),version:chrome.runtime.getManifest().version,render_protocol:2,transport:"mcp_only",can_reload_self:true,async_history:true};
      }else result=await render(method,args);
      if(current===port)current.postMessage({id,result});
    }catch(e){if(current===port)current.postMessage({id,error:e.message});}
    finally{activeRequests--;}
  });
}
chrome.runtime.onStartup.addListener(connect);
connect();
chrome.runtime.onInstalled.addListener(connect);
chrome.runtime.onMessage.addListener(message=>{if(message.type==='wakeBridge')connect();});
