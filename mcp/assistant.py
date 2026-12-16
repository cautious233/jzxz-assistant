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
import uuid
from contextlib import ExitStack
from urllib.parse import urlsplit

LIMIT = 900000
VERSION = '1.4.0'
TEXT = {'type':'string','minLength':1}
TAB = {'type':'integer','minimum':1}
TAB_ARG = {'tab_id':TAB}
JOB = dict(TAB_ARG, job_id=TEXT,job_time=TEXT,job_prompt=TEXT)

def tool(name, desc, fields, required=()):
    return {'name':name,'description':desc,'inputSchema':{'type':'object','properties':fields,
        'required':list(required),'additionalProperties':False}}

TOOLS = {t['name']:t for t in [
    tool('get_settings','读取插件设置和版本',{}),
    tool('set_settings','修改插件默认 2K / 关闭广告设置',{k:{'type':'boolean'} for k in KEYS}),
    tool('open_render_page','返回已打开的建筑学长操作页；没有则打开。new_tab 可创建独立草稿页',{'new_tab':{'type':'boolean'}}),
    tool('get_render_state','读取草稿的实际模型、比例、分辨率、张数、提示词、按顺序的附件和 draft_token',TAB_ARG),
    tool('prepare_render','编辑草稿，不提交。显式指定 resolution 可覆盖自动 2K。',dict(TAB_ARG,
        model=TEXT,prompt={'type':'string','maxLength':16000},ratio=TEXT,
        resolution={'type':'string','enum':['1K','2K','4K']},count={'type':'integer','minimum':1,'maximum':9})),
    tool('upload_images','按路径顺序追加 PNG、JPEG、WebP，返回草稿；多页时指定 tab_id。',dict(TAB_ARG,
        paths={'type':'array','minItems':1,'maxItems':9,'items':TEXT}),['paths']),
    tool('submit_render','提交当前草稿并消耗页面显示的额度。使用最新 draft_token 和唯一 request_id；重试复用同一 request_id。',
        dict(TAB_ARG,draft_token=TEXT,request_id={'type':'string','minLength':1,'maxLength':128}),['draft_token','request_id']),
    tool('list_render_jobs','列出当前页已加载的真实任务，最新在前。',dict(TAB_ARG,limit={'type':'integer','minimum':1,'maximum':30})),
    tool('get_render_job','查询生成状态与结果原图。页面刷新后可用返回的 time、prompt 作备用定位。',JOB,['job_id']),
    tool('download_render','从指定已完成任务下载一张原图，index 从 0 开始。目标为尚不存在的绝对文件路径。',dict(JOB,
        index={'type':'integer','minimum':0},destination=TEXT),['job_id','destination'])
]}
INTERNAL = {'upload_begin','upload_chunk','upload_finish','upload_abort'}
WIRE = (set(TOOLS) - {'upload_images','download_render'}) | INTERNAL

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
            f=stack.enter_context(p.open('rb')); info=os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or not 0<info.st_size<=64*1024**2:
                raise ValueError('每张图片限 64 MiB')
            mime=image_type(f.read(16));f.seek(0)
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

def locate_job(args):
    ref=load(cache_file('job:'+args['job_id']))
    lookup={'job_id':args['job_id']}
    stamp=ref.get('time') or args.get('job_time')
    prompt=ref.get('prompt') or args.get('job_prompt')
    tried=set()
    def lookup_tabs(ids, criteria):
        for tab in ids:
            if tab is None or (tab,len(criteria)) in tried: continue
            tried.add((tab,len(criteria)))
            try: job=wire('get_render_job',dict(criteria,tab_id=tab))
            except (OSError,ValueError): continue
            if job['id']==lookup['job_id'] or (len(criteria)>1 and (job['time'],job['prompt'])==(stamp,prompt)):
                return dict(job,tab_id=tab)
    preferred=[ref.get('tab_id'),args.get('tab_id')]
    result=lookup_tabs(preferred,lookup)
    if result: return result
    tabs=preferred+[t['tab_id'] for t in wire('open_render_page',{})['pages']]
    result=lookup_tabs(tabs,lookup)
    if not result and stamp and prompt:
        result=lookup_tabs(tabs,dict(lookup,job_time=stamp,job_prompt=prompt))
    if not result: raise ValueError('已检查可连接的渲染页，未找到该任务。请在原页面载入对应日期记录。')
    return result

def download(args):
    dest=Path(args['destination'])
    if not dest.is_absolute() or not dest.parent.is_dir() or dest.exists():
        raise ValueError('目标须为现有目录下尚不存在的绝对文件路径')
    record=locate_job({k:v for k,v in args.items() if k in JOB})
    index=args.get('index',0)
    if record['state']!='complete' or index>=len(record['images']):
        raise ValueError('指定任务尚无该序号的成图')
    url=record['images'][index]
    parsed=urlsplit(url)
    if parsed.scheme!='https' or parsed.netloc!='assets-hs-cdn.jianzhuxuezhang.com':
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
        if WINDOWS:
            tmp.rename(dest)
        else:
            os.link(tmp,dest)
    return {'path':str(dest),'bytes':dest.stat().st_size,'mime':mime,'job_id':record['id'],'index':index,'tab_id':record['tab_id']}


def encode(value):
    return json.dumps(value, ensure_ascii=False).encode()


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
            header = sys.stdin.buffer.read(4)
            if len(header) != 4:
                raise EOFError()
            length, = struct.unpack('<I', header)
            if length > LIMIT:
                raise ValueError('响应过大')
            reply = json.loads(sys.stdin.buffer.read(length))
            if reply['id'] != request['id']:
                raise ValueError('响应不匹配')
            try:
                self.wfile.write(encode(reply) + b'\n')
            except (BrokenPipeError, ConnectionResetError):
                pass
        except (EOFError, BrokenPipeError):
            os._exit(0)


def windows_native():
    import threading
    from multiprocessing.connection import Listener
    from queue import Queue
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
                    response = replies.get()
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
    if name=='submit_render':
        args=dict(args)
        if 'tab_id' not in args:
            tabs=wire('open_render_page',{})['pages']
            if len(tabs)!=1: raise ValueError('请指定提交标签 tab_id')
            args['tab_id']=tabs[0]['tab_id']
        job=wire(name,args)
        ref={k:job.get(k) for k in ('time','prompt')}
        save(cache_file('job:'+job['id']),dict(ref,tab_id=args['tab_id']))
        return dict(job,tab_id=args['tab_id'])
    return wire(name,args)

def wire(name,args):
    ensure_root()
    request = {'id': uuid.uuid4().hex, 'method': name, 'args': args}
    if WINDOWS:
        from multiprocessing.connection import Client
        pipe = load(ROOT/'pipe.json')
        if not pipe:
            raise ValueError('请先在 Edge 加载扩展并打开建筑学长操作页')
        with Client(pipe['address'], family='AF_PIPE', authkey=bytes.fromhex(pipe['key'])) as client:
            client.send_bytes(encode(request))
            if not client.poll(115):
                raise TimeoutError('等待 Edge 响应超时')
            reply = json.loads(client.recv_bytes(LIMIT))
    else:
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(115)
            client.connect(ADDRESS)
            client.sendall(encode(request) + b'\n')
            reply = json.loads(client.makefile('rb').readline(LIMIT))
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
                'serverInfo': {'name': 'jzxz-assistant', 'version': VERSION}, 'capabilities': {'tools': {}}}
    if method == 'ping':
        return {}
    if method == 'tools/list':
        return {'tools':list(TOOLS.values())}
    if method == 'tools/call':
        try:
            result = call(message['params']['name'], message['params'].get('arguments', {}))
            return {'content':[{'type':'text','text':json.dumps(result, ensure_ascii=False)}]}
        except (KeyError, ValueError, OSError, EOFError, subprocess.SubprocessError) as error:
            return {'isError':True,'content':[{'type':'text','text':str(error)}]}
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
