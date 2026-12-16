#!/usr/bin/env python3
"""Install the Edge extension files and native bridge for the current Mac user."""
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
SUPPORT = Path.home() / 'Library/Application Support'
DEST = SUPPORT / 'JZXZ Assistant'
HOST = 'com.jzxz.assistant'
REGISTRY = SUPPORT / 'Microsoft Edge/NativeMessagingHosts' / (HOST + '.json')


def write(path, data, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        file.write(data)
        os.fchmod(file.fileno(), mode)
    os.replace(file.name, path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--no-open', action='store_true', help='不打开 Finder 和 Edge')
    parser.add_argument('--no-codex', action='store_true', help='仅安装文件及 Edge 本机连接')
    parser.add_argument('--check', action='store_true', help='只读验证 Edge 和 MCP 的连接')
    args = parser.parse_args()
    if platform.system() != 'Darwin' or sys.version_info < (3, 9):
        sys.exit('需要 macOS 和 Python 3.9 或更新版本')
    if os.getuid() == 0:
        sys.exit('请使用当前用户运行，无需 sudo')
    client = DEST / 'assistant.py'
    if args.check:
        request = {'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'get_settings'}}
        result = subprocess.run([sys.executable, str(client)], input=json.dumps(request)+'\n',
                                text=True, capture_output=True, check=True, timeout=15)
        reply = json.loads(result.stdout)['result']
        message = reply['content'][0]['text']
        if reply.get('isError'):
            sys.exit('连接失败，请检查 Edge 扩展并打开建筑学长操作页。'+message)
        settings = json.loads(message)
        if settings.get('render_protocol') != 1 or settings.get('version') != json.loads((DEST/'extension/manifest.json').read_text())['version']:
            sys.exit('运行中的扩展版本不匹配，请在 Edge 重新加载扩展。')
        print(message)
        return
    codex = shutil.which('codex')
    if not args.no_codex and not codex:
        sys.exit('未找到 codex 命令。其他客户端请使用 --no-codex')
    host = DEST / 'native-host'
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
    for name in ['content.js','render.js','bridge.js','popup.html','popup.js','manifest.json']:
        write(DEST/'extension'/name, (extension/name).read_bytes())
    write(client, (SOURCE/'mcp/assistant.py').read_bytes())
    launcher = '#!/bin/sh\nexec ' + shlex.join([sys.executable,str(client),'--native']) + '\n'
    write(host, launcher.encode(), 0o755)
    config = {'name':HOST,'description':'JZXZ Assistant','path':str(host),'type':'stdio',
              'allowed_origins':['chrome-extension://'+extension_id+'/']}
    write(REGISTRY, json.dumps(config, indent=2).encode())
    if not args.no_codex:
        subprocess.run([codex,'mcp','add','jzxz-assistant','--',sys.executable,str(client)],check=True)
    print('扩展 ID', extension_id)
    print('加载解压缩的扩展时选择', DEST/'extension')
    print('其他 MCP 客户端配置', json.dumps({'mcpServers':{'jzxz-assistant':{'command':sys.executable,'args':[str(client)]}}},ensure_ascii=False))
    if not args.no_open:
        subprocess.run(['open','-R',str(DEST/'extension')],check=True)
        subprocess.run(['open','-a','Microsoft Edge','edge://extensions/'],check=True)


if __name__ == '__main__':
    main()
