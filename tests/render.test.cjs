const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {webcrypto} = require('node:crypto');
const {parseHTML} = require('linkedom');
const ext = path.join(__dirname, '../extension');
const {document,window} = parseHTML(`<body><button aria-label="本月剩余次数: 587 · 增加"></button><section role="button">
<div role="textbox" contenteditable="true" aria-label="输入描述，可使用 @ 提及参考图">甲</div>
<div class="option_title_text_a">图片生成</div><div class="option_title_text_a">Banana2.1</div>
<div class="operate_box_a"><b class="option_title_text_a">自动</b><b class="option_title_text_a">1k</b><b class="option_title_text_a">1张</b></div>
<div class="upload_list_a"></div><input type="file" multiple><button aria-label="提交创作"></button></section></body>`);
window.Element.prototype.getClientRects=function(){return this.closest('[hidden]')?[]:[{}];};
const editor=document.querySelector('[contenteditable]'),trigger=document.querySelector('.operate_box_a');
trigger.onclick=()=>{
  let menu=document.querySelector('[role=tooltip]');
  if(menu) menu.remove(); else {
    menu=document.createElement('div');menu.setAttribute('role','tooltip');
    for(const [s,i] of [['16:9',0],['2k',1],['2张',2]]){
      const b=document.createElement('span');b.textContent=s;b.onclick=()=>{trigger.children[i].textContent=s;};menu.append(b);
    }
    document.body.append(menu);
  }
  trigger.classList.toggle('micro-popover-open',menu.isConnected);
};
let handler, clickCount=0;
document.execCommand=(cmd,ui,value)=>{editor.textContent=value||'';return true;};
document.createRange=()=>({selectNodeContents(){}});
const fakeWindow={getSelection:()=>({removeAllRanges(){},addRange(){}})};
class Transfer{constructor(){this.files=[];this.items={add:f=>this.files.push(f)};}}
const input=document.querySelector('input');
input.addEventListener('change',()=>{for(const f of input.files){
  const img=document.createElement('img');img.title=f.name;img.src='https://image-assets.jianzhuxuezhang.com/upload/'+f.name;
  document.querySelector('.upload_list_a').append(img);
}});
document.querySelector('[aria-label="提交创作"]').onclick=()=>{
 clickCount++;
 const card=document.createElement('div');card.id='test-job';card.className='item_container_a';
 card.innerHTML='<time>T</time><div class="record_content"></div><div class="response_container_a">图片生成|Banana2.1|16:9|2K<img src="https://assets-hs-cdn.jianzhuxuezhang.com/gpt_img/result.png"></div>';
 card.querySelector('.record_content').textContent=editor.innerText;document.body.append(card);
};
const context={document,window:fakeWindow,location:{pathname:'/ai/banana_modifier/operate'},
  getComputedStyle:()=>({visibility:'visible'}),chrome:{storage:{local:{get:async()=>({}),set:async()=>{}}},runtime:{id:'ext',onMessage:{addListener(fn){handler=fn;}}}},
  MutationObserver:class{observe(){}},createImageBitmap:async()=>({close(){}}),crypto:webcrypto,TextEncoder,URL,File,Uint8Array,DataTransfer:Transfer,atob,Event:window.Event,setTimeout};
vm.runInNewContext(fs.readFileSync(path.join(ext,'render.js'),'utf8'),context);
async function call(method,args={}){
 const r=await new Promise(resolve=>handler({type:'jzxz-render',method,args},{id:'ext'},resolve));
 await Promise.resolve();
 if(r.error)throw Error(r.error);
 return r.result;
}
(async()=>{
 const fixed=await call('prepare_render',{prompt:'避免灯管裸露'});
 assert.match(fixed.prompt,/灯具暗藏/);assert.equal(fixed.prompt_edits.length,1);
 await assert.rejects(call('upload_begin',{transfer:'bad',files:[{name:'a.dwg',size:3,type:'image/png'}]}),/PNG/);
 const d=await call('prepare_render',{prompt:'示例验收',ratio:'16:9',resolution:'2K',count:2});
 assert.deepEqual([d.prompt,d.ratio,d.resolution,d.count],['示例验收','16:9','2K',2]);
 await call('upload_begin',{transfer:'T',files:[{name:'a.png',size:3,type:'image/png'},{name:'b.jpg',size:3,type:'image/jpeg'},{name:'c.jpg',size:3,type:'image/jpeg'}]});
 await assert.rejects(call('upload_chunk',{transfer:'T',index:1,offset:1,data:'QUJD'}),/顺序/);
 for(let i=0;i<3;i++)await call('upload_chunk',{transfer:'T',index:i,offset:0,data:'QUJD'});
 assert.equal(d.remaining_monthly,587);
 const draft=await call('upload_finish',{transfer:'T'});
 assert.deepEqual(Array.from(draft.images,x=>x.name),['a.png','b.jpg','c.jpg']);
 await assert.rejects(call('submit_render',{render_protocol:2,draft_token:d.draft_token}),/变更/);
 assert.equal(clickCount,0);
 const j=await call('submit_render',{render_protocol:2,draft_token:draft.draft_token});
 assert.equal(j.id,'test-job');assert.equal(j.state,'complete');assert.equal(clickCount,1);
 const fallback=await call('get_render_job',{job_id:'old',job_time:j.time,job_prompt:j.prompt});
 assert.equal(fallback.images[0],'https://assets-hs-cdn.jianzhuxuezhang.com/gpt_img/result.png');
 const image=document.querySelector('.response_container_a img');
 image.src='https://assets-hs-cdn.jzxz.com/results/example.png?x-oss-process=image/resize,w_480';
 assert.equal((await call('get_render_job',{job_id:j.id})).images[0],'https://assets-hs-cdn.jzxz.com/results/example.png');
 image.src='https://image-assets.jzxz.com/upload/example.png';
 assert.equal((await call('get_render_job',{job_id:j.id})).images.length,0);
 const store={};let listener,ack,sendCount=0;
 const port={onDisconnect:{addListener(){}},onMessage:{addListener(fn){listener=fn;}},postMessage(x){ack(x);}};
 const chrome={tabs:{sendMessage:async()=>{sendCount++;return {result:j};}},storage:{session:{
   get:async k=>({[k]:store[k]}),set:async v=>Object.assign(store,v)}},runtime:{
   connectNative:()=>port,onStartup:{addListener:fn=>fn()},onInstalled:{addListener(){}},onMessage:{addListener(){}}}};
 vm.runInNewContext(fs.readFileSync(path.join(ext,'bridge.js'),'utf8'),{chrome,setTimeout,clearTimeout});
 const request=args=>new Promise(resolve=>{ack=resolve;listener({id:1,method:'submit_render',args});});
 const args={tab_id:1,render_protocol:2,request_id:'r',draft_token:'token'};
 assert.equal((await request(args)).result.id,j.id);assert.equal((await request(args)).result.id,j.id);
 assert.equal(sendCount,1);
 assert.match((await request({...args,draft_token:'other'})).error,/其他草稿/);
 console.log('PASS: draft, ratio/resolution/count, ordered binary upload, stale draft, submit, result discovery, stable lookup, duplicate submit');
})().catch(e=>{console.error(e);process.exitCode=1;});
