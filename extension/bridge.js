'use strict';
const operateURL='https://www.jzxz.com/ai/banana_modifier/operate';
const pageMessage=(tabId,method,args={})=>chrome.tabs.sendMessage(tabId,{type:'jzxz-render',method,args},{frameId:0});
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function pages() {
  const tabs=await chrome.tabs.query({});
  const matches=await Promise.all(tabs.map(async t=>{
    try {if((await pageMessage(t.id,'ping'))?.result) return {tab_id:t.id,active:t.active};}catch{}
  }));
  return matches.filter(Boolean);
}
async function render(method,args) {
  if(method==='open_render_page') {
    const matches=await pages();
    if(matches.length && !args.new_tab) return {pages:matches};
    const t=await chrome.tabs.create({url:operateURL,active:false});
    for(let i=0;i<100;i++){
      try {if((await pageMessage(t.id,'ping'))?.result) return {pages:[{tab_id:t.id,active:false}]};}catch{}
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
let port;
function connect(){
  if(port)return;
  const current=chrome.runtime.connectNative('com.jzxz.assistant');
  port=current;
  current.onDisconnect.addListener(()=>{void chrome.runtime.lastError;if(port===current)port=undefined;});
  current.onMessage.addListener(async ({id,method,args})=>{
    try{
      let result;
      if(method==='get_settings'||method==='set_settings'){
        if(method==='set_settings'){
          const entries=Object.entries(args);
          if(!entries.length||!entries.every(([k,v])=>['auto2k','closeAds'].includes(k)&&typeof v==='boolean'))throw Error('参数无效');
          await chrome.storage.local.set(args);
        }
        result={...await chrome.storage.local.get({closeAds:true,auto2k:true}),version:chrome.runtime.getManifest().version,render_protocol:1};
      }else result=await render(method,args);
      if(current===port)current.postMessage({id,result});
    }catch(e){if(current===port)current.postMessage({id,error:e.message});}
  });
}
chrome.runtime.onStartup.addListener(connect);
chrome.runtime.onInstalled.addListener(connect);
chrome.runtime.onMessage.addListener(message=>{if(message.type==='wakeBridge')connect();});
