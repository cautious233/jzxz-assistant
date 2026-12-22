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
  // Only learn from the live prompt editor when the site reports a word error.
  const wordKey='jzxz.flaggedTerms.v1';
  const knownTerms=new Set(['裸露']);
  const loaded=chrome.storage.local.get(wordKey).then(data=>{
    for(const t of data[wordKey]||[]) if(typeof t==='string'&&t.length<=16) knownTerms.add(t);
  }).catch(()=>{});
  const lightingRules=[
    ['避免灯管裸露','灯具暗藏于构件内侧'],
    ['灯具不裸露','灯具采用暗藏安装'],
    ['灯管不裸露','灯管采用暗藏安装']
  ];
  function lightingEdit(prompt){
    const replacements=[];
    for(const [from,to] of lightingRules) if(prompt.includes(from)){
      const replacement=from==='避免灯管裸露'&&prompt.includes('竖梃')?'灯具暗藏于竖梃内侧':to;
      replacements.push({from,to:replacement});prompt=prompt.replaceAll(from,replacement);
    }
    return {prompt,replacements};
  }
  function red(css){
    const rgb=css?.match(/[\d.]+/g)?.map(Number);
    return rgb && rgb[0]>135 && rgb[0]-rgb[1]>45 && rgb[0]-rgb[2]>35 && (rgb[3]??1)>0;
  }
  function markedWords(root) {
    const result=new Set();
    // A word can wrap across lines or adjacent, separately styled spans.
    const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);
    let run='';
    function flush(){
      const term=run.trim();
      if(term && term.length<=16 && !/[\s@:/\\]|\d{5}/.test(term))result.add(term);
      run='';
    }
    for(let n=walker.nextNode();n;n=walker.nextNode()){
      let marked=false;
      for(let e=n.parentElement;e&&e!==root;e=e.parentElement){
        const s=getComputedStyle(e);
        if(red(s.color)||red(s.backgroundColor)||(/underline|line-through/.test(s.textDecorationLine)&&red(s.textDecorationColor))
          || /sensitive|forbidden|illegal|violation|banned/i.test(e.className||'')){
          marked=true;break;
        }
      }
      if(marked)run+=n.textContent;else flush();
    }
    flush();return [...result];
  }
  function wordReport(root,prompt,warning) {
    const marked=warning?markedWords(root):[];
    const hits=[...new Set([...marked,...knownTerms])].filter(term=>prompt.includes(term)).map(term=>{
      const positions=[];
      for(let i=prompt.indexOf(term);i>=0;i=prompt.indexOf(term,i+term.length))positions.push(i+1);
      return {term,positions,source:marked.includes(term)?'page':'local'};
    });
    return {blocked:!!warning||hits.length>0,warning, hits,suggestions:lightingEdit(prompt).replacements};
  }
  function reportNow(){
    const root=editor(),panel=composer();
    if(!root||!panel)return null;
    const warning=[panel,panel.parentElement,...all('[role="alert"],[class*="message-notice"]')]
      .flatMap(el=>(el?.innerText||'').split('\n'))
      .find(line=>line.length<110&&/描述中包含敏感词|含有敏感词|存在敏感词|提示词.*(违规|敏感词)/.test(line)&&!root.innerText.includes(line))||'';
    const report=wordReport(root,root.innerText.trim(),warning);
    const add=report.hits.filter(h=>h.source==='page'&&!knownTerms.has(h.term));
    if(add.length){
      add.forEach(h=>knownTerms.add(h.term));
      chrome.storage.local.set({[wordKey]:[...knownTerms].slice(-64)}).catch(()=>{});
    }
    return report;
  }
  function guardMessage(report){
    const detail=report.hits.map(h=>h.term+'（第'+h.positions.join('、')+'字符）').join('、');
    const suggestion=report.suggestions.map(r=>r.from+' → '+r.to).join('、');
    return '提示词需修订，已停止提交。'+report.warning+detail+(suggestion?'。建议：'+suggestion:'')+'。请核对任务列表及新草稿，不自动重提。';
  }
  // Capture manual rejections too, including when no MCP call is in progress.
  let guardTimer;
  function watchPrompt(){
    if(guardTimer||!onPage()||!chrome.runtime?.id)return;
    guardTimer=setTimeout(()=>{guardTimer=undefined; if(chrome.runtime?.id)reportNow();},250);
  }
  new MutationObserver(watchPrompt).observe(document.documentElement,{childList:true,subtree:true,characterData:true});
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
    await loaded;
    return {...state,render_protocol:2,prompt_check:reportNow(),source:'current_draft',remaining_monthly:remaining ? Number(remaining[1].replaceAll(',', '')) : null,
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
  const cdns=new Set(['assets-hs-cdn.jianzhuxuezhang.com','assets-hs-cdn.jzxz.com','image-assets.jzxz.com']);
  function original(raw){
    if(!raw)return;
    try {
      const u=new URL(raw);
      if(u.protocol!=='https:'||!cdns.has(u.host)||u.username||u.password||u.hash)return;
      const path=decodeURIComponent(u.pathname);
      if(/\/(upload|avatar|icons|thumbnail)\/|%|\\/i.test(path)||! /\.(png|jpe?g|webp)$/i.test(path))return;
      // Only undo a standalone, recognised OSS preview transform. Never edit signed URLs.
      const entries=[...u.searchParams];
      if(entries.length===1 && entries[0][0]==='x-oss-process' &&
        /^image\/resize,(?:m_lfit,)?[wh]_\d+(?:,[wh]_\d+)?(?:\/quality,q_\d+)?(?:\/format,webp)?$/.test(entries[0][1]))u.search='';
      else if(entries.some(([key])=>! /^(expires|signature|ossaccesskeyid|auth_key|token|sign|t|x-oss-date|x-oss-expires|x-oss-signature|x-oss-signature-version|x-oss-credential|x-oss-security-token)$/i.test(key)))return;
      return u.href;
    } catch{return;}
  }
  function resultImages(response){
    const images=new Set();
    if(!response)return [];
    for(const el of response.querySelectorAll('img,[data-original],[data-original-src],[style*="background-image"]')){
      if(el.closest('[class*="upload_list_"],[class*="reference_"],[class*="avatar_"],button,[role="menu"]'))continue;
      const bg=el.style?.backgroundImage?.match(/^url\(["']?([^"')]+)["']?\)$/)?.[1];
      const choices=[el.getAttribute('data-original'),el.getAttribute('data-original-src'),
                     el.getAttribute('data-src'),el.src,el.currentSrc,bg];
      const url=choices.map(original).find(Boolean);
      if(url)images.add(url);
    }
    return [...images];
  }
  function imageDiagnostics(response){
    if(!response)return [];
    return [...response.querySelectorAll('img,[data-original],[data-src],[style*="background-image"]')].slice(0,12).map(el=>{
      const raw=el.getAttribute('data-original')||el.getAttribute('data-src')||el.currentSrc||el.src||'';
      try{
        const url=new URL(raw);
        return {host:url.hostname,scheme:url.protocol,extension:url.pathname.match(/\.(png|webp|jpe?g)$/i)?.[1]||'',
          kind:/^\/upload\//.test(url.pathname)?'upload':'other',
          query_keys:[...url.searchParams.keys()].filter(k=>/^[a-zA-Z][a-zA-Z0-9_-]{0,25}$/.test(k)).slice(0,10),
          width:el.naturalWidth,height:el.naturalHeight};
      }catch{return {kind:'no_url'};}
    });
  }
  function cards() {
    return [...document.querySelectorAll('[id][class*="item_container_"]')].map(e=>{
      const response=e.querySelector('[class*="response_container_"]');
      const images=resultImages(response);
      const prompt=e.querySelector('.record_content')?.textContent.trim() || '';
      const time=e.querySelector('time')?.textContent.trim() || '';
      const info=response?.innerText || e.querySelector('[class*="bottom_extra_"]')?.innerText || '';
      const state=/失败|生成异常|已取消/.test(info)?'failed':/生成中|排队中|取消任务|处理中/.test(info)?'running':
        images.length?'complete':/下载图片/.test(info)?'original_unavailable':'unknown';
      return {source:'history_card',render_protocol:2,id:e.id,time,prompt,state,images,info:info.slice(0,220),
        ...(state==='original_unavailable'?{image_diagnostics:imageDiagnostics(response)}:{})};
    });
  }
  function job(args) {
    const list=cards(), found=list.filter(e=>e.id===args.job_id);
    if(found.length===1)return found[0];
    if(found.length>1)throw Error('任务号不唯一，已暂停');
    if(args.job_time && args.job_prompt){
      const byTime=list.filter(e=>e.time===args.job_time && e.prompt===args.job_prompt);
      if(byTime.length===1)return byTime[0];
      if(byTime.length>1)throw Error('匹配多个任务，已暂停');
    }
    throw Error('任务不在当前页面已加载的记录中');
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
      const edit=lightingEdit(a.prompt??'');
      if(a.prompt!==undefined) {
        a={...a,prompt:edit.prompt};
        setPrompt(a.prompt);
        await until(()=>values().prompt===a.prompt.trim(),'提示词写入失败');
      }
      await sleep(220);
      return {...await draft(),prompt_edits:edit.replacements};
    }
    if(method==='upload_begin') {
      const before=await draft();
      const types=new Map([['png','image/png'],['jpg','image/jpeg'],['jpeg','image/jpeg'],['webp','image/webp']]);
      for(const f of a.files){
        const ext=/\.(png|jpe?g|webp)$/i.exec(f.name)?.[1]?.toLowerCase();
        if(!ext || types.get(ext)!==f.type || !Number.isSafeInteger(f.size) || f.size<1 || f.size>64*1024*1024)
          throw Error('仅允许扩展名与内容一致的 PNG、JPEG、WebP 图片，每张最大 64 MiB');
      }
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
        const file=new File(f.parts,f.name,{type:f.type});
        try{
          const bitmap=await createImageBitmap(file);
          bitmap.close();
        }catch{throw Error('图片无法解码，未上传：'+f.name);}
        if(t.before.images.length===expected && t.before.draft_token!==(await draft()).draft_token)
          throw Error('解码时草稿变化，已停止上传');
        dt.items.add(file);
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
      if(a.render_protocol!==2)throw Error('请重新连接新版 jzxz-assistant MCP，未提交');
      const current=await draft();
      if(current.prompt_check?.blocked)throw Error(guardMessage(current.prompt_check));
      if(!current.prompt || current.mode!=='图片生成' || current.draft_token!==a.draft_token) throw Error('草稿内容或参数已变更，请重新读取后提交');
      const button=composer().querySelector('button[aria-label="提交创作"]');
      if(!visible(button)||button.disabled||button.getAttribute('aria-busy')==='true') throw Error('提交按钮不可用');
      const prior=new Set(cards().map(c=>c.id));
      button.click();
      return until(()=>{
        const matches=cards().filter(c=>!prior.has(c.id)&&c.prompt===current.prompt&&
          c.info.split('\n')[0].split('|')[1]?.trim()===current.model);
        if(matches.length===1)return matches[0];
        if(matches.length>1)throw Error('同一模型出现多个匹配项，只能按请求号复查');
        const report=reportNow();
        if(report?.blocked)throw Error(guardMessage(report));
      },
        '回执延迟，请只用 get_render_request 核对，禁止重发',18000);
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
