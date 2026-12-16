(() => {
  'use strict';
  const onPage = () => /^\/ai\/banana_modifier\/operate\/?$/.test(location.pathname);
  const visible = e => e && e.getClientRects().length && !e.closest('[hidden],[aria-hidden="true"]') && getComputedStyle(e).visibility !== 'hidden';
  const all = (selector, parent = document) => [...parent.querySelectorAll(selector)].filter(visible);
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  async function until(fn, message, ms = 4500) {
    const end = Date.now() + ms;
    do {
      const value = fn();
      if (value) return value;
      await sleep(100);
    } while (Date.now() < end);
    throw Error(message);
  }
  const editor = () => all('[contenteditable="true"][role="textbox"]').find(e => e.getAttribute('aria-label')?.includes('参考图'));
  const composer = () => editor()?.closest('[role="button"]');
  async function expand() {
    if (!editor()) {
      const folded = all('[class*="upload_card"], .upload_card').find(e => e.querySelector('button[aria-label="提交创作"]'));
      const label = folded && all('span,div', folded).find(e => e.childElementCount === 0 && e.textContent.includes('输入描述'));
      label?.click();
    }
    await until(editor,'请打开已登录的标准图片生成编辑器',20000);
    return composer();
  }
  const titles = () => all('[class*="option_title_text_"]',composer()).map(e=>e.innerText.trim());
  function values() {
    const [mode, model, ratio, resolution, count] = titles();
    const images = all('[class*="upload_list_"] img',composer()).map(e=>({
      name:e.closest('[title]')?.title || '', url:e.currentSrc || e.src
    }));
    return {mode,model,ratio,resolution:resolution?.toUpperCase(),count:parseInt(count)||0,
      prompt:editor().innerText.trim(),images};
  }
  async function digest(s) {
    const data = await crypto.subtle.digest('SHA-256',new TextEncoder().encode(s));
    return Array.from(new Uint8Array(data),b=>b.toString(16).padStart(2,'0')).join('');
  }
  async function draft() {
    await expand();
    const state = values();
    const quotaLabel = all('button[aria-label*="本月剩余次数"]').at(0)?.getAttribute('aria-label') || '';
    const remaining = quotaLabel.match(/剩余次数\s*[:：]?\s*([\d,]+)/);
    const cost = composer().innerText.match(/消耗\s*([\d,]+)\s*次/);
    return {...state,source:'current_draft',remaining_monthly:remaining ? Number(remaining[1].replaceAll(',', '')) : null,
      cost_per_submission:cost ? Number(cost[1].replaceAll(',', '')) : null,draft_token:await digest(JSON.stringify(state))};
  }
  function setPrompt(value) {
    const e = editor();
    e.focus();
    const selection = window.getSelection(), range = document.createRange();
    range.selectNodeContents(e);
    selection.removeAllRanges(); selection.addRange(range);
    if (value) document.execCommand('insertText',false,value);
    else document.execCommand('delete');
  }
  async function select(field, wanted) {
    if (values()[field] === wanted) return;
    const options = all('[class*="option_title_text_"]',composer());
    const trigger = field==='model' ? options[1]?.closest('[class*="option_title_"]') :
      composer().querySelector('[class*="operate_box_"]');
    if (!trigger) throw Error('找不到'+field+'选择器');
    const target = field==='count' ? wanted+'张' : String(wanted);
    const find = () => {
      for (const scope of all('[role="tooltip"],[class*="popover-inner-content"]')) {
        const nodes = all('span,div,button',scope);
        const e = nodes.find(e=>
          [...e.childNodes].some(n=>n.nodeType===3 && n.textContent.trim().toLowerCase()===target.toLowerCase()) ||
          (e.childElementCount===0 && e.textContent.trim().toLowerCase()===target.toLowerCase()));
        if(e) return e;
      }
    };
    if (!find()) trigger.click();
    const opt = await until(find,'当前模型或会员页面未提供 '+target);
    if(opt.closest('[disabled],[aria-disabled="true"],[class*="disabled"]')) throw Error('选项不可用 '+target);
    opt.click();
    await until(()=>values()[field]===wanted,'页面没有选中 '+target);
    if (trigger.classList.contains('micro-popover-open')) trigger.click();
  }
  function cards() {
    return [...document.querySelectorAll('[id][class*="item_container_"]')].map(e=>{
      const response=e.querySelector('[class*="response_container_"]');
      const images=[...response?.querySelectorAll('img')||[]].map(i=>i.currentSrc||i.src).filter(u=>{
        try { const v=new URL(u); return v.protocol==='https:' && v.hostname==='assets-hs-cdn.jianzhuxuezhang.com'; } catch{return false;}
      });
      const prompt=e.querySelector('.record_content')?.textContent.trim() || '';
      const time=e.querySelector('time')?.textContent.trim() || '';
      const info=response?.innerText || e.querySelector('[class*="bottom_extra_"]')?.innerText || '';
      const state=/失败|生成异常|已取消/.test(info)?'failed':/生成中|排队中|取消任务|处理中/.test(info)?'running':images.length?'complete':'unknown';
      return {source:'history_card',id:e.id,time,prompt,state,images,info:info.slice(0,220)};
    });
  }
  function job(args) {
    const list=cards();
    const found=list.find(e=>e.id===args.job_id) || (args.job_time && args.job_prompt &&
      list.find(e=>e.time===args.job_time && e.prompt===args.job_prompt));
    if(!found) throw Error('任务不在当前页面已加载的记录中');
    return found;
  }
  let transfer;
  async function run(method,a) {
    if(method==='get_render_state') return draft();
    if(method==='list_render_jobs') return cards().reverse().slice(0,a.limit||10);
    if(method==='get_render_job') return job(a);
    if(method==='prepare_render') {
      await expand();
      if(values().mode!=='图片生成') throw Error('当前编辑器并非图片生成模式');
      for(const key of ['model','ratio','resolution','count']) if(a[key]!==undefined) await select(key,a[key]);
      if(a.resolution) globalThis.jzxzKeepQuality?.();
      if(a.prompt!==undefined) {
        setPrompt(a.prompt);
        await until(()=>values().prompt===a.prompt.trim(),'提示词写入失败');
      }
      return draft();
    }
    if(method==='upload_begin') {
      const before=await draft();
      if(before.images.length+a.files.length>9) throw Error('参考图超过 9 张');
      if(transfer && Date.now()-transfer.time<120000) throw Error('本页还有一个上传正在传输');
      transfer={id:a.transfer,files:a.files.map(f=>({...f,parts:[],received:0})),before,time:Date.now()};
      return true;
    }
    if(method.startsWith('upload_')) {
      if(!transfer || transfer.id!==a.transfer) throw Error('上传会话已失效');
      if(method==='upload_abort'){transfer=undefined;return true;}
      if(method==='upload_chunk') {
        const f=transfer.files[a.index];
        if(!f || f.received!==a.offset) throw Error('分片顺序错误');
        const bytes=Uint8Array.from(atob(a.data),c=>c.charCodeAt(0));
        if(f.received+bytes.length>f.size) throw Error('分片超出文件大小');
        f.parts.push(bytes); f.received+=bytes.length; transfer.time=Date.now(); return true;
      }
      if(method!=='upload_finish') throw Error('未知上传操作');
      const t=transfer;transfer=undefined;
      if(t.before.draft_token!==(await draft()).draft_token) throw Error('上传途中草稿已变化，请重新查看草稿');
      let expected=t.before.images.length;
      for(const f of t.files) {
        if(f.size!==f.received) throw Error('上传文件不完整');
        const input=composer().querySelector('input[type="file"]');
        if(!input) throw Error('未找到图片上传控件');
        const dt=new DataTransfer();
        dt.items.add(new File(f.parts,f.name,{type:f.type}));
        input.files=dt.files;
        input.dispatchEvent(new Event('change',{bubbles:true}));
        expected++;
        await until(()=>{
          const images=values().images;
          return images.length===expected && /^https:\/\//.test(images[expected-1].url);
        },'附件 '+f.name+' 未确认，请查看草稿后再继续',30000);
      }
      const result=await draft(), added=result.images.slice(t.before.images.length);
      if(added.some((im,i)=>im.name && im.name!==t.files[i].name)) throw Error('页面附件顺序不符，请检查草稿');
      return result;
    }
    if(method==='submit_render') {
      const current=await draft();
      if(!current.prompt || current.mode!=='图片生成' || current.draft_token!==a.draft_token) throw Error('草稿内容或参数已变更，请重新读取后提交');
      const button=composer().querySelector('button[aria-label="提交创作"]');
      if(!visible(button)||button.disabled||button.getAttribute('aria-busy')==='true') throw Error('提交按钮不可用');
      const prior=new Set(cards().map(c=>c.id));
      button.click();
      return until(()=>cards().find(c=>!prior.has(c.id)&&c.prompt===current.prompt),
        '已点击提交但未收到任务卡片，请先查询任务记录',18000);
    }
    throw Error('未知页面操作');
  }
  let busy=false;
  chrome.runtime.onMessage.addListener((msg,sender,reply)=>{
    if(sender.id!==chrome.runtime.id || msg?.type!=='jzxz-render' || !onPage()) return;
    if(msg.method==='ping'){reply({result:true});return;}
    if(busy){reply({error:'此页正在执行另一项 MCP 操作'});return;}
    busy=true;
    globalThis.jzxzRenderBusy=true;
    run(msg.method,msg.args).then(result=>reply({result}),err=>reply({error:err.message})).finally(()=>{busy=false;globalThis.jzxzRenderBusy=false;});
    return true;
  });
})();
