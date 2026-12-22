#!/usr/bin/python3
import json
import os
import socket
import socketserver
import struct
import sys
from pathlib import Path

# 使用同一固定位置，避免 Edge 与 MCP 客户端使用不同 TMPDIR。
WINDOWS = os.name == 'nt'
ROOT = (Path(os.environ['LOCALAPPDATA']) / 'JZXZ Assistant' / 'state' if WINDOWS
        else Path('/tmp') / ('jzxz-bridge-' + str(os.getuid())))
ADDRESS = str(ROOT / 'edge.sock')
KEYS = ('closeAds', 'auto2k')


import base64
import hashlib
import stat
import subprocess
import tempfile
import time
import uuid
from contextlib import ExitStack
from urllib.parse import urlsplit

LIMIT = 900000
VERSION = '1.4.1'
POLICY = ('建筑学长生成全程仅限本 MCP。禁止 Computer Use、浏览器代操作、外部自动化或其他工具兜底，'
          '包括选模型、上传、标词处理、提交、轮询、取原图和故障恢复。故障只用本服务只读核验，'
          '无法确认就暂停报告，保留原 request_id，禁止自动重新提交。')
REQUEST = {'type':'string','minLength':1,'maxLength':128}
CDNS = {'assets-hs-cdn.jianzhuxuezhang.com','assets-hs-cdn.jzxz.com','image-assets.jzxz.com'}

TEXT = {'type':'string','minLength':1}
TAB = {'type':'integer','minimum':1}
TAB_ARG = {'tab_id':TAB}
JOB = dict(TAB_ARG, job_id=TEXT,job_time=TEXT,job_prompt=TEXT)

def tool(name, desc, fields, required=()):
    return {'name':name,'description':'[仅限本 MCP，禁止 Computer Use 及外部代操作] '+desc,'inputSchema':{'type':'object','properties':fields,
        'required':list(required),'additionalProperties':False}}

TOOLS = {t['name']:t for t in [
    tool('check_render_pipeline','只读检查现有页面与扩展协议、任务状态和原图可用性。不创建页面，不消耗额度。',TAB_ARG,['tab_id']),
    tool('get_render_request','按原请求号只读核验，遇到提交超时或回执延迟只查此工具。候选任务须核对，禁止重发。',dict(TAB_ARG,request_id=REQUEST),['request_id']),
    tool('reload_extension','仅在用户授权更新或重载时使用，重载本扩展自身。不会刷新原标签或提交任务。之后用 get_settings 核对版本。',{}),
    tool('get_settings','读取插件设置和版本',{}),
    tool('set_settings','修改插件默认 2K / 关闭广告设置',{k:{'type':'boolean'} for k in KEYS}),
    tool('open_render_page','返回已打开的建筑学长操作页；没有则打开。new_tab 可创建独立草稿页。后台休眠时可指定 foreground=true 在前台创建',{'new_tab':{'type':'boolean'},'foreground':{'type':'boolean'}}),
    tool('get_render_state','读取草稿的实际模型、比例、分辨率、张数、提示词、按顺序的附件、prompt_check 标词与位置和 draft_token',TAB_ARG),
    tool('prepare_render','编辑草稿，不提交。返回 prompt_check 和灯具措辞修订 prompt_edits，复核后再提交。显式指定 resolution 可覆盖自动 2K。',dict(TAB_ARG,
        model=TEXT,prompt={'type':'string','maxLength':16000},ratio=TEXT,
        resolution={'type':'string','enum':['1K','2K','4K']},count={'type':'integer','minimum':1,'maximum':9})),
    tool('upload_images','按路径顺序追加 PNG、JPEG、WebP，返回草稿；多页时指定 tab_id。',dict(TAB_ARG,
        paths={'type':'array','minItems':1,'maxItems':9,'items':TEXT}),['paths']),
    tool('submit_render','提交当前草稿并消耗页面显示的额度。使用最新 draft_token 和唯一 request_id；无回执只查 get_render_request，禁止换号补发。',
        dict(TAB_ARG,draft_token=TEXT,request_id=REQUEST),['tab_id','draft_token','request_id']),
    tool('list_render_jobs','列出当前页已加载的真实任务，最新在前。',dict(TAB_ARG,limit={'type':'integer','minimum':1,'maximum':30})),
    tool('get_render_job','查询生成状态与结果原图。页面刷新后可用返回的 time、prompt 作备用定位。',JOB,['job_id']),
    tool('download_render','从指定已完成任务下载一张原图，index 从 0 开始。目标为尚不存在的绝对文件路径。',dict(JOB,
        index={'type':'integer','minimum':0},destination=TEXT),['job_id','destination'])
]}
INTERNAL = {'upload_begin','upload_chunk','upload_finish','upload_abort'}
WIRE = {'get_settings','set_settings','open_render_page','get_render_state','prepare_render',
        'submit_render','list_render_jobs','get_render_job'} | INTERNAL

def validate(name, args):
    if name not in TOOLS or not isinstance(args,dict):
        raise ValueError('未知工具或参数类型错误')
    schema=TOOLS[name]['inputSchema']
    if set(args)-set(schema['properties']) or set(schema['required'])-set(args):
        raise ValueError('参数缺失或包含未知字段')
    for key,value in args.items():
        f=schema['properties'][key]
        kind={'string':str,'boolean':bool,'array':list,'integer':int}[f['type']]
        if type(value) is not kind:
            raise ValueError('参数类型有误：'+key)
        if kind is str and not f.get('minLength',0)<=len(value)<=f.get('maxLength',20000):
            raise ValueError('文本长度有误：'+key)
        if kind is int and not f.get('minimum',0)<=value<=f.get('maximum',2**53-1):
            raise ValueError('数值超出范围：'+key)
        if 'enum' in f and value not in f['enum']:
            raise ValueError('不支持的选项：'+key)
    if name=='set_settings' and not args:
        raise ValueError('请指定设置项')

def image_type(head):
    if head.startswith(b'\x89PNG\r\n\x1a\n'): return 'image/png'
    if head.startswith(b'\xff\xd8\xff'): return 'image/jpeg'
    if head[:4]==b'RIFF' and head[8:12]==b'WEBP': return 'image/webp'
    raise ValueError('仅支持真实的 PNG、JPEG 和 WebP 图片')

def ensure_root():
    ROOT.mkdir(mode=0o700, exist_ok=True)
    if WINDOWS:
        return
    info = ROOT.lstat()
    if ROOT.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise RuntimeError('本机连接目录权限异常')


def lock_file(file, blocking=True):
    if WINDOWS:
        import msvcrt
        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_LOCK if blocking else msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(file, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))


def cache_file(key):
    ensure_root()
    directory = ROOT / 'workflow'
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.is_symlink() or (not WINDOWS and (directory.stat().st_uid!=os.getuid() or directory.stat().st_mode & 0o077)):
        raise RuntimeError('工作流记录目录权限异常')
    return directory / hashlib.sha256(key.encode()).hexdigest()

def save(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        out.write(encode(data))
    os.replace(out.name, path)

def load(path):
    return json.loads(path.read_bytes()) if path.exists() else {}

def upload(args):
    paths=args['paths']
    if not 1<=len(paths)<=9 or not all(isinstance(p,str) and Path(p).is_absolute() for p in paths):
        raise ValueError('请提供 1–9 个本地图片的绝对路径')
    target={k:v for k,v in args.items() if k=='tab_id'}
    if not target:
        tabs=wire('open_render_page',{})['pages']
        if len(tabs)!=1: raise ValueError('多个操作页，请指定 tab_id')
        target={'tab_id':tabs[0]['tab_id']}
    target['transfer']=uuid.uuid4().hex
    with ExitStack() as stack:
        files=[]; meta=[]
        for name in paths:
            p=Path(name)
            if not p.is_file(): raise ValueError('找不到图片：'+p.name)
            allowed={'.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp'}
            if p.suffix.lower() not in allowed:
                raise ValueError('参考图只允许 PNG、JPEG、WebP：'+p.name)
            f=stack.enter_context(p.open('rb')); info=os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or not 0<info.st_size<=64*1024**2:
                raise ValueError('每张图片限 64 MiB')
            mime=image_type(f.read(16));f.seek(0)
            if allowed[p.suffix.lower()]!=mime:
                raise ValueError('文件扩展名和图片内容不一致：'+p.name)
            files.append(f);meta.append({'name':p.name,'size':info.st_size,'type':mime})
        # Lock only this draft, including across separate MCP client processes.
        ledger=cache_file('upload:'+str(target['tab_id']))
        with ledger.with_suffix('.lock').open('a') as lock:
            lock_file(lock)
            state=wire('get_render_state',{'tab_id':target['tab_id']})
            saved=load(ledger)
            for f,item in zip(files,meta):
                digest=hashlib.sha256()
                for block in iter(lambda:f.read(262144),b''):
                    digest.update(block)
                f.seek(0)
                key=item['name']+':'+digest.hexdigest()
                images=state['images']
                entry=saved.get(key, {})
                if entry.get('url') and any(i['url']==entry['url'] for i in images):
                    continue
                if 'before' in entry:
                    base=entry['before']
                    if ([i['url'] for i in images[:len(base)]]==base and len(images)>len(base)
                        and images[len(base)]['name']==item['name']
                        and images[len(base)]['url'].startswith('https://')):
                        saved[key]={'url':images[len(base)]['url']}
                        save(ledger,saved)
                        continue
                    raise ValueError('前一次上传状态待核对，不重复发送 '+item['name']+'。当前附件：'+str([i['name'] for i in images]))
                if any(i['name']==item['name'] for i in images):
                    raise ValueError('草稿中有同名附件，无法验证内容：'+item['name'])
                target['transfer']=uuid.uuid4().hex
                wire('upload_begin',dict(target,files=[item]))
                try:
                    offset=0
                    for block in iter(lambda:f.read(192*1024),b''):
                        wire('upload_chunk',dict(target,index=0,offset=offset,data=base64.b64encode(block).decode('ascii')))
                        offset+=len(block)
                    base=[i['url'] for i in images]
                    saved[key]={'before':base}
                    save(ledger,saved)
                    try:
                        state=wire('upload_finish',target)
                    except (ValueError,OSError):
                        state=wire('get_render_state',{'tab_id':target['tab_id']})
                    current=state['images']
                    if (len(current)!=len(base)+1 or [i['url'] for i in current[:-1]]!=base
                        or current[-1]['name']!=item['name'] or not current[-1]['url'].startswith('https://')):
                        raise ValueError('尚未确认 '+item['name']+'，已暂停。当前附件：'+str([i['name'] for i in current]))
                    saved[key]={'url':current[-1]['url']}
                    save(ledger,saved)
                except (ValueError,OSError):
                    try: wire('upload_abort',target)
                    except (ValueError,OSError): pass
                    raise
            return state

def original_url(url):
    if not isinstance(url,str) or any(ord(c)<=32 or c=='\\' for c in url): return False
    try: u=urlsplit(url)
    except ValueError: return False
    if u.scheme!='https' or u.netloc not in CDNS or u.fragment: return False
    from urllib.parse import unquote,parse_qsl
    path=unquote(u.path).lower()
    if any(x in path for x in ('/upload/','/avatar/','/icons/','/thumbnail/','/../','%', '\\')): return False
    if not path.endswith(('.jpg','.png','.jpeg','.webp')): return False
    return all(k.lower() in ('expires','signature','ossaccesskeyid','auth_key','token','sign','t','x-oss-date','x-oss-expires','x-oss-signature','x-oss-signature-version','x-oss-credential','x-oss-security-token')
               for k,v in parse_qsl(u.query,keep_blank_values=True))

def normalize(job):
    job=dict(job)
    urls=job.get('images') or []
    if not all(original_url(url) for url in urls):
        urls=[]
    job['images']=urls
    if job.get('state') not in ('failed','running') and not urls and (
            '下载图片' in job.get('info','') or job.get('state')=='complete'):
        job.update(state='original_unavailable',retry='get_render_job',resubmit=False)
    return job

def pipeline(args):
    errors=[]
    try: settings=wire('get_settings',{})
    except (OSError,ValueError) as error:
        errors.append('get_settings '+str(error))
        settings={}
    try: jobs=[normalize(r) for r in wire('list_render_jobs',dict(args,limit=10))]
    except (OSError,ValueError) as error:
        errors.append('list_render_jobs '+str(error))
        jobs=[]
    counts={}
    for job in jobs:
        state=job.get('state','unknown')
        counts[state]=counts.get(state,0)+1
    return dict(server_version=VERSION,extension_version=settings.get('version'),tab_id=args['tab_id'],
                transport='mcp_only',computer_use=False,external_fallback=False,
                bridge_protocol=settings.get('render_protocol'),errors=errors,
                page_protocol=jobs[0].get('render_protocol',1) if jobs else None,
                recent_states=counts,download_verified=False,
                next_step='pause' if errors else 'get_render_job' if counts.get('original_unavailable') else 'get_render_state')

def stamp(text):
    return hashlib.sha256(text.strip().encode()).hexdigest()

def model_of(job):
    parts=job.get('info','').split('\n')[0].split('|')
    return parts[1].strip() if len(parts)>1 else ''

def locate_job(args):
    ref=load(cache_file('job:'+args['job_id']))
    tab=args.get('tab_id',ref.get('tab_id'))
    scope={'tab_id':tab} if tab else {}
    key=args['job_id']
    try:
        job=normalize(wire('get_render_job',dict(scope,job_id=key)))
        if job['id']!=key: raise ValueError('回执任务号不匹配')
        return dict(job,**scope)
    except ValueError as err:
        if '任务不在当前页面' not in str(err): raise
    when=ref.get('time') or args.get('job_time')
    expected=ref.get('prompt_hash') or stamp(ref.get('prompt') or args.get('job_prompt',''))
    if not when or expected==stamp(''):
        raise ValueError('当前页没有这个任务号，使用 list_render_jobs 核对原标签页，不会切换或新建页面')
    matches=[j for j in wire('list_render_jobs',dict(scope,limit=30))
             if j.get('time')==when and stamp(j.get('prompt',''))==expected
             and (not ref.get('model') or model_of(j)==ref['model'])]
    if len(matches)!=1: raise ValueError('无法唯一定位原任务，请用 list_render_jobs 核对，不重复提交')
    return dict(normalize(matches[0]),**scope)

def request_status(args):
    key=args['request_id']
    rec=load(cache_file('request:'+key))
    if not rec: raise ValueError('本地没有该请求回执，先用 list_render_jobs 核验，禁止补发')
    tab=args.get('tab_id',rec['tab_id'])
    if rec.get('job_id'):
        return dict(locate_job(dict(job_id=rec['job_id'],tab_id=tab)),request_id=key,resubmit=False)
    rows=wire('list_render_jobs',dict(tab_id=tab,limit=30))
    hits=[]
    for j in rows:
        if j['id'] in rec['before'] or stamp(j.get('prompt',''))!=rec['prompt_hash'] or model_of(j)!=rec['model']:
            continue
        try: dt=time.mktime(time.strptime(j.get('time',''),'%Y-%m-%d %H:%M:%S'))-rec['started']
        except (ValueError,TypeError,OverflowError): continue
        if -5<=dt<=300: hits.append(j['id'])
    return dict(request_id=key,tab_id=tab,state='candidate' if len(hits)==1 else 'ambiguous' if hits else 'unconfirmed',
                candidate_job_ids=hits,resubmit=False,next_step='get_render_job' if hits else 'get_render_request')

def submit(args):
    key=args['request_id']
    path=cache_file('request:'+key)
    with path.with_suffix('.lock').open('a') as lock:
        lock_file(lock)
        prior=load(path)
        if prior:
            if prior['token']!=args['draft_token'] or args.get('tab_id',prior['tab_id'])!=prior['tab_id']:
                raise ValueError('原请求号已绑定其他草稿或标签页')
            return request_status(args)
        if 'tab_id' not in args:
            raise ValueError('提交前请用 open_render_page 确认 tab_id 并明确传入')
        tab=args['tab_id']
        draft=wire('get_render_state',dict(tab_id=tab))
        if draft.get('draft_token')!=args['draft_token'] or not draft.get('prompt') or draft.get('mode')!='图片生成':
            raise ValueError('请重新用 get_render_state 核对草稿')
        if draft.get('prompt_check',{}).get('blocked'):
            raise ValueError('检测到标词，未提交。用 get_render_state 查看 prompt_check')
        # v1.3.4 pages support the same closed set of MCP operations. Keep the local receipt guard on both versions.
        if draft.get('render_protocol',1) not in (1,2):
            raise ValueError('未知页面协议，未提交')
        before=wire('list_render_jobs',dict(tab_id=tab,limit=30))
        rec=dict(tab_id=tab,token=args['draft_token'],model=draft['model'],started=time.time(),
                 before=[j['id'] for j in before],prompt_hash=stamp(draft['prompt']))
        save(path,rec)
        try:
            job=normalize(wire('submit_render',dict(args,render_protocol=2)))
        except (OSError,ValueError) as exc:
            raise ValueError(str(exc)+'。保留 request_id='+key+'，只查 get_render_request，不重发') from exc
        if not job.get('id') or job['id'] in rec['before'] or stamp(job.get('prompt',''))!=rec['prompt_hash'] or model_of(job)!=rec['model']:
            return dict(request_id=key,tab_id=tab,state='unconfirmed',resubmit=False,next_step='get_render_request')
        save(cache_file('job:'+job['id']),dict(tab_id=tab,time=job.get('time'),prompt_hash=rec['prompt_hash'],model=rec['model']))
        save(path,dict(rec,job_id=job['id']))
        return dict(job,tab_id=tab,request_id=key,resubmit=False)

# In-process, short-lived snapshot. Only exact tab and completed job IDs are eligible.
# Cache no prompts, use no URL supplied by an MCP caller and always validate again on disk.
recent_originals={}
def list_results(args):
    jobs=[normalize(j) for j in wire('list_render_jobs',args)]
    now=time.monotonic()
    for key,(expiry,_) in list(recent_originals.items()):
        if now>=expiry: recent_originals.pop(key,None)
    tab=args.get('tab_id')
    if tab:
        for job in jobs:
            key=(tab,job['id'])
            recent_originals.pop(key,None)
            if job.get('state')=='complete' and job.get('images'):
                data={k:job[k] for k in ('id','info','state','images') if k in job}
                recent_originals[key]=(now+120,dict(data,tab_id=tab))
    while len(recent_originals)>60: recent_originals.pop(next(iter(recent_originals)))
    return jobs

def image_size(data, mime):
    """Read the dimensions of a PNG, WebP or JPEG without platform-specific tools."""
    data.seek(0)
    header=data.read(32)
    if mime=='image/png' and len(header)>=24 and header[8:16]==b'\x00\x00\x00\rIHDR':
        return struct.unpack('>II',header[16:24])
    if mime=='image/webp' and len(header)>=30:
        if header[12:16]==b'VP8X':
            return tuple(1+int.from_bytes(header[i:i+3],'little') for i in (24,27))
        if header[12:16]==b'VP8L' and header[20]==47:
            bits=int.from_bytes(header[21:25],'little')
            return (bits&16383)+1, ((bits>>14)&16383)+1
        if header[12:16]==b'VP8 ' and header[23:26]==b'\x9d\x01\x2a':
            return tuple(x&16383 for x in struct.unpack('<HH',header[26:30]))
    if mime=='image/jpeg':
        data.seek(2)
        while data.tell()<16*1024**2 and data.read(1)==b'\xff':
            marker=data.read(1)
            while marker==b'\xff':
                marker=data.read(1)
            if not marker or marker[0] in (0xda,0xd9): break
            size=int.from_bytes(data.read(2),'big')
            if size<2: break
            if 0xc0<=marker[0]<=0xcf and marker[0] not in (0xc4,0xc8,0xcc):
                frame=data.read(5)
                if len(frame)!=5 or size<7: break
                h,w=struct.unpack('>HH',frame[1:])
                return w,h
            data.seek(size-2,1)
    raise ValueError('无法识别成图尺寸，未保存')


def download(args):
    dest=Path(args['destination'])
    if not dest.is_absolute() or not dest.parent.is_dir() or dest.exists():
        raise ValueError('目标须为现有目录下尚不存在的绝对文件路径')
    expiry,record=recent_originals.get((args.get('tab_id'),args['job_id']),(0,None))
    if not record or time.monotonic()>=expiry or 'job_time' in args or 'job_prompt' in args:
        record=locate_job({k:v for k,v in args.items() if k in JOB})
    index=args.get('index',0)
    if record['state']=='original_unavailable':
        raise ValueError('任务已有下载入口，但缺少可核验的原图。保留任务号，用 get_render_job 复查，不重发。')
    if record['state']!='complete' or index>=len(record['images']):
        raise ValueError('指定任务尚无该序号的成图')
    url=record['images'][index]
    if not original_url(url):
        raise ValueError('原图地址不属于建筑学长成图 CDN')
    curl = str(Path(os.environ['SystemRoot'])/'System32/curl.exe') if WINDOWS else '/usr/bin/curl'
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix='.jzxz-') as folder:
        tmp = Path(folder)/'original'
        result=subprocess.run([curl,'-q','--fail','--silent','--show-error','--proto','=https',
            '--max-time','90','--max-filesize',str(128*1024**2),'--output',str(tmp),'--',url],
            capture_output=True,timeout=100)
        if result.returncode: raise ValueError('原图下载失败：'+result.stderr.decode(errors='replace')[:300])
        with tmp.open('rb') as data:
            mime=image_type(data.read(16))
            w,h=image_size(data,mime)
        quality=record.get('info','').split('\n')[0].split('|')[-1].strip().upper()
        if min(w,h)<1 or max(w,h)<{'1K':700,'2K':1500,'4K':3000}.get(quality,640):
            raise ValueError('图片无法解码或疑似缩略图，未保存。请用 get_render_job 复查原任务')
        if WINDOWS:
            tmp.rename(dest)
        else:
            os.link(tmp,dest)
    return {'path':str(dest),'width':w,'height':h,'bytes':dest.stat().st_size,'mime':mime,'job_id':record['id'],'index':index,'tab_id':record.get('tab_id')}


def encode(value):
    return json.dumps(value, ensure_ascii=False).encode()


def read_frame(fd,timeout):
    # A wedged extension must not hold the shared native host forever.
    import select
    deadline=time.monotonic()+timeout
    def take(size):
        result=bytearray()
        while len(result)<size:
            remain=deadline-time.monotonic()
            if remain<=0 or not select.select([fd],[],[],remain)[0]:
                raise TimeoutError('扩展回执超时')
            chunk=os.read(fd,size-len(result))
            if not chunk: raise EOFError()
            result.extend(chunk)
        return result
    length,=struct.unpack('<I',take(4))
    if not 0<length<=LIMIT: raise ValueError('扩展回执长度异常')
    return json.loads(take(length))

class Relay(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(5)
        try:
            request = json.loads(self.rfile.readline(LIMIT))
            if request['method'] not in WIRE:
                raise ValueError('未知工具')
            raw = encode(request)
            sys.stdout.buffer.write(struct.pack('<I', len(raw)) + raw)
            sys.stdout.buffer.flush()
            timeout={'get_settings':20,'upload_finish':70,'open_render_page':50}.get(request['method'],50)
            try:
                reply=read_frame(sys.stdin.fileno(),timeout)
            except (EOFError,OSError,ValueError):
                # Discard the channel, including late replies. Edge reconnects with a fresh host.
                os._exit(1)
            if not isinstance(reply,dict) or reply.get('id') != request['id']:
                os._exit(1)
            try:
                self.wfile.write(encode(reply) + b'\n')
            except (BrokenPipeError, ConnectionResetError):
                pass
        except (EOFError, BrokenPipeError):
            os._exit(0)


def windows_native():
    import threading
    from multiprocessing.connection import Listener
    from queue import Queue, Empty
    replies = Queue()
    key = os.urandom(32)
    address = r'\\.\pipe\jzxz-' + uuid.uuid4().hex

    def serve(listener):
        from multiprocessing import AuthenticationError
        while True:
            try:
                with listener.accept() as peer:
                    if not peer.poll(5):
                        continue
                    raw = peer.recv_bytes(LIMIT)
                    request = json.loads(raw)
                    if request['method'] not in WIRE:
                        continue
                    sys.stdout.buffer.write(struct.pack('<I', len(raw)) + raw)
                    sys.stdout.buffer.flush()
                    try:
                        response = replies.get(timeout=75)
                    except Empty:
                        os._exit(1)
                    if json.loads(response)['id'] == request['id']:
                        peer.send_bytes(response)
            except (EOFError, OSError, AuthenticationError, KeyError, ValueError):
                continue

    with (ROOT/'host.lock').open('a') as lock:
        lock_file(lock, blocking=False)
        with Listener(address, family='AF_PIPE', authkey=key) as listener:
            save(ROOT/'pipe.json', {'address':address, 'key':key.hex()})
            threading.Thread(target=serve, args=(listener,), daemon=True).start()
            while True:
                header = sys.stdin.buffer.read(4)
                if len(header) != 4:
                    return
                length, = struct.unpack('<I', header)
                if length > LIMIT:
                    return
                replies.put(sys.stdin.buffer.read(length))


def native():
    if WINDOWS:
        ensure_root()
        return windows_native()
    import select
    ensure_root()
    with (ROOT / 'host.lock').open('w') as lock:
        lock_file(lock, blocking=False)
        Path(ADDRESS).unlink(missing_ok=True)
        with socketserver.UnixStreamServer(ADDRESS, Relay) as server:
            while True:
                ready, _, _ = select.select([server, sys.stdin.buffer], [], [])
                if sys.stdin.buffer in ready:
                    break
                server.handle_request()
        Path(ADDRESS).unlink(missing_ok=True)


def call(name, args):
    validate(name,args)
    if name=='upload_images': return upload(args)
    if name=='download_render': return download(args)
    if name=='get_render_job': return locate_job(args)
    if name=='submit_render': return submit(args)
    if name=='get_render_request': return request_status(args)
    if name=='check_render_pipeline': return pipeline(args)
    if name=='list_render_jobs': return list_results(args)
    if name=='reload_extension':
        if not wire('get_settings',{}).get('can_reload_self'):
            raise ValueError('当前活动版本尚不支持自重载')
        return transact('get_settings',{'maintenance':'reload_self'})
    if name=='get_settings': return dict(wire(name,args),server_version=VERSION,transport='mcp_only',computer_use=False)
    return wire(name,args)

def wire(name,args):
    if name not in ('get_render_job','list_render_jobs'):
        return wire_request(name,args)
    for attempt in range(4):
        result=wire_request(name,dict(args,async_history=True))
        if not isinstance(result,dict) or result.get('history_pending') is not True:
            return result
        if attempt<3: time.sleep(0.6)
    raise ValueError('历史记录回执延迟，已保留只读请求，请用相同标签及参数继续查询，不重复提交')

def wire_request(name,args):
    # Only read operations can be repeated after an uncertain reply. No upload, page creation or submit replays.
    try:
        return transact(name,args)
    except ConnectionError:
        if name not in ('get_settings','list_render_jobs','get_render_job'): raise
        time.sleep(1)
        return transact(name,args)

def transact(name,args):
    if name not in WIRE: raise ValueError('操作不在 MCP 业务白名单内')
    request = {'id': uuid.uuid4().hex, 'method': name, 'args': args}
    ensure_root()
    if WINDOWS:
        from multiprocessing.connection import Client
        pipe=load(ROOT/'pipe.json')
        if not pipe: raise ConnectionError('建筑学长助手未连接，未发送请求')
        try:
            with Client(pipe['address'],family='AF_PIPE',authkey=bytes.fromhex(pipe['key'])) as client:
                client.send_bytes(encode(request))
                if not client.poll(85): raise TimeoutError('等待 Edge 响应超时')
                reply=json.loads(client.recv_bytes(LIMIT))
                if reply.get('id')!=request['id']: raise ConnectionError('响应编号不符')
        except (OSError,EOFError,ValueError) as error:
            raise ConnectionError(name+' 回执不明确，先通过 MCP 核验') from error
    else:
        # Each transaction writes once after the socket is connected.
        for pause in (0,0.5,1,2,4):
            if pause: time.sleep(pause)
            client=socket.socket(socket.AF_UNIX)
            client.settimeout(4)
            try:
                client.connect(ADDRESS)
                break
            except (FileNotFoundError,ConnectionRefusedError):
                client.close()
            except OSError:
                client.close()
                raise
        else:
            raise ConnectionError('建筑学长助手未连接，未发送请求。暂停工作流，连接恢复后仅用 MCP 核验。')
        with client:
            client.settimeout({'get_settings':35,'list_render_jobs':55,'get_render_job':55,'open_render_page':60}.get(name,85))
            try:
                client.sendall(encode(request) + b'\n')
                data=client.makefile('rb').readline(LIMIT)
                if not data: raise ConnectionError('连接中断')
                reply=json.loads(data)
                if reply.get('id')!=request['id']: raise ConnectionError('响应编号不符')
            except (OSError, ValueError) as error:
                raise ConnectionError(name+' 未收到有效回执，未自动重发。先用 MCP 查询原请求及任务记录。') from error
    if reply.get('error') in ('未知操作','未知工具'):
        raise ValueError('Edge 活动扩展或本机连接程序仍使用旧操作集，请重新加载建筑学长助手并重新打开渲染页。')
    if 'error' in reply:
        raise ValueError(reply['error'])
    return reply['result']


def dispatch(message):
    method = message['method']
    if method == 'initialize':
        supported = ('2024-11-05','2025-03-26','2025-06-18','2025-11-25')
        requested = message.get('params', {}).get('protocolVersion')
        return {'protocolVersion': requested if requested in supported else supported[-1],
                'instructions':POLICY,'serverInfo': {'name': 'jzxz-assistant', 'version': VERSION}, 'capabilities': {'tools': {}}}
    if method == 'ping':
        return {}
    if method == 'tools/list':
        return {'tools':list(TOOLS.values())}
    if method == 'tools/call':
        try:
            result = call(message['params']['name'], message['params'].get('arguments', {}))
            return {'content':[{'type':'text','text':json.dumps(result, ensure_ascii=False)}]}
        except (KeyError, ValueError, OSError, EOFError, RuntimeError, subprocess.SubprocessError) as error:
            return {'isError':True,'content':[{'type':'text','text':str(error)+'\n'+POLICY}]}
    raise KeyError(method)


if __name__ == '__main__':
    if WINDOWS:
        sys.stdin.reconfigure(encoding='utf-8')
        sys.stdout.reconfigure(encoding='utf-8')
    if sys.argv[1:] == ['--native']:
        native()
    else:
        for line in sys.stdin:
            req = {}
            try:
                req = json.loads(line)
                if 'id' not in req:
                    continue
                response = {'result':dispatch(req)}
            except (KeyError, TypeError, ValueError) as exc:
                response = {'error':{'code':-32601 if isinstance(exc,KeyError) else -32600,'message':str(exc)}}
            print(json.dumps(dict(response,jsonrpc='2.0',id=req.get('id'))),flush=True)
