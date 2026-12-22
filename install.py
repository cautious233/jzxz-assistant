#!/usr/bin/env python3
"""Install the Edge extension files and native bridge for the current desktop user."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
import sys
import tempfile

SOURCE = Path(__file__).resolve().parent
SYSTEM = platform.system()
WINDOWS = SYSTEM == 'Windows'
if WINDOWS:
    SUPPORT = Path(os.environ['LOCALAPPDATA'])
elif SYSTEM == 'Linux':
    SUPPORT = Path(os.environ.get('XDG_CONFIG_HOME', Path.home()/'.config'))
else:
    SUPPORT = Path.home() / 'Library/Application Support'
DEST = SUPPORT / 'JZXZ Assistant'
HOST = 'com.jzxz.assistant'
EDGE = 'microsoft-edge' if SYSTEM == 'Linux' else 'Microsoft Edge'
REGISTRY = (DEST if WINDOWS else SUPPORT / EDGE / 'NativeMessagingHosts') / (HOST + '.json')
REG_KEY = r'Software\Microsoft\Edge\NativeMessagingHosts' + '\\' + HOST


def write(path, data, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        file.write(data)
        if not WINDOWS:
            os.fchmod(file.fileno(), mode)
    os.replace(file.name, path)


def install_windows(host):
    runtime = SOURCE/'runtime'
    if not (runtime/'python.exe').is_file():
        sys.exit('请从 Releases 下载并解压 Windows x64 完整包')
    compiler = Path(os.environ['SystemRoot'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    shutil.copytree(runtime, DEST/'runtime', dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns('__pycache__'),
                    copy_function=copy_changed)
    with tempfile.TemporaryDirectory(dir=DEST) as folder:
        exe = Path(folder)/'native-host.exe'
        subprocess.run([str(compiler), '/nologo', '/target:exe', '/out:'+str(exe),
                        str(SOURCE/'mcp/NativeHost.cs')], check=True)
        try:
            os.replace(exe, host)
        except PermissionError:
            sys.exit('请停用建筑学长助手后重新安装，再启用扩展。')


def copy_changed(src, dest):
    if not Path(dest).exists() or Path(src).read_bytes() != Path(dest).read_bytes():
        shutil.copy2(src, dest)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--no-open', action='store_true', help='不打开安装目录和 Edge')
    parser.add_argument('--no-codex', action='store_true', help='仅安装文件及 Edge 本机连接')
    parser.add_argument('--check', action='store_true', help='只读验证 Edge 和 MCP 的连接')
    args = parser.parse_args()
    if SYSTEM not in ('Windows','Darwin','Linux') or sys.version_info < (3, 9):
        sys.exit('需要 Windows、macOS 或 Linux 和 Python 3.9 或更新版本')
    if not WINDOWS and os.getuid() == 0:
        sys.exit('请使用当前用户运行，无需 sudo')
    client = DEST / 'assistant.py'
    python = str(DEST/'runtime/python.exe') if WINDOWS else sys.executable
    if args.check:
        if not client.is_file():
            sys.exit('请先运行安装程序')
        request = {'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'get_settings'}}
        try:
            result = subprocess.run([python, str(client)], input=json.dumps(request)+'\n',
                                    encoding='utf-8', capture_output=True, check=True, timeout=95)
        except subprocess.TimeoutExpired:
            sys.exit('连接超时，请在 Edge 中重新加载扩展并打开操作页')
        reply = json.loads(result.stdout)['result']
        message = reply['content'][0]['text']
        if reply.get('isError'):
            sys.exit('连接失败，请检查 Edge 扩展并打开建筑学长操作页。'+message)
        settings = json.loads(message)
        if settings.get('render_protocol') != 2 or settings.get('version') != settings.get('server_version') or settings.get('version') != json.loads((DEST/'extension/manifest.json').read_text())['version']:
            sys.exit('运行中的扩展版本不匹配，请在 Edge 重新加载扩展。')
        print(message)
        return
    codex = shutil.which('codex')
    if not args.no_codex and not codex:
        print('未检测到 Codex CLI，请使用下方 MCP 配置接入客户端。')
        args.no_codex = True
    host = DEST / ('native-host.exe' if WINDOWS else 'native-host')
    if WINDOWS:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_KEY) as key:
                if Path(winreg.QueryValueEx(key, '')[0]) != REGISTRY:
                    sys.exit('已有其他 Edge 本机连接配置，请先核对。')
        except FileNotFoundError:
            pass
    if REGISTRY.exists() and json.loads(REGISTRY.read_text()).get('path') != str(host):
        sys.exit('检测到其他安装的本机连接，已停止。请先按 README 迁移旧版。')
    if not args.no_codex:
        current = subprocess.run([codex,'mcp','get','jzxz-assistant','--json'], capture_output=True, text=True)
        if current.returncode == 0 and str(client) not in json.loads(current.stdout)['transport'].get('args',[]):
            sys.exit('已有其他同名 MCP 配置，请先按 README 迁移。')
    extension = SOURCE / 'extension'
    manifest = json.loads((extension/'manifest.json').read_text())
    digest = hashlib.sha256(base64.b64decode(manifest['key'], validate=True)).hexdigest()[:32]
    extension_id = digest.translate(str.maketrans('0123456789abcdef','abcdefghijklmnop'))
    if WINDOWS:
        install_windows(host)
    for name in ['content.js','render.js','bridge.js','popup.html','popup.js','manifest.json']:
        write(DEST/'extension'/name, (extension/name).read_bytes())
    write(client, (SOURCE/'mcp/assistant.py').read_bytes())
    if not WINDOWS:
        launcher = '#!/bin/sh\nexec ' + shlex.join([sys.executable,str(client),'--native']) + '\n'
        write(host, launcher.encode(), 0o755)
    config = {'name':HOST,'description':'JZXZ Assistant','path':str(host),'type':'stdio',
              'allowed_origins':['chrome-extension://'+extension_id+'/']}
    write(REGISTRY, json.dumps(config, indent=2).encode())
    if WINDOWS:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_KEY) as key:
            winreg.SetValueEx(key, '', 0, winreg.REG_SZ, str(REGISTRY))
    if not args.no_codex:
        subprocess.run([codex,'mcp','add','jzxz-assistant','--',python,str(client)],check=True)
    print('扩展 ID', extension_id)
    print('加载解压缩的扩展时选择', DEST/'extension')
    print('其他 MCP 客户端配置', json.dumps({'mcpServers':{'jzxz-assistant':{'command':python,'args':[str(client)]}}},ensure_ascii=False))
    if args.no_open:
        return
    if WINDOWS:
        os.startfile(str(DEST/'extension'))
        os.startfile('microsoft-edge:edge://extensions/')
    elif SYSTEM == 'Linux':
        subprocess.Popen(['xdg-open',str(DEST/'extension')])
        subprocess.Popen(['microsoft-edge','edge://extensions/'])
    else:
        subprocess.run(['open','-R',str(DEST/'extension')],check=True)
        subprocess.run(['open','-a','Microsoft Edge','edge://extensions/'],check=True)


if __name__ == '__main__':
    main()
