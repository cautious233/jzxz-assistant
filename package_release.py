"""Build all desktop release archives with a verified official Python runtime."""
import hashlib
import io
from pathlib import Path
import sys
from zipfile import ZipFile, ZIP_DEFLATED

RUNTIME_SHA256 = '76f238f606250c87c6beac75dccd35ee99070a13490555936abb6cb64ecce3d0'
embedded = Path(sys.argv[1]).read_bytes()
if hashlib.sha256(embedded).hexdigest() != RUNTIME_SHA256:
    sys.exit('需要官方 python-3.13.12-embed-amd64.zip，请检查 SHA-256')
out = Path('dist')
out.mkdir(exist_ok=True)
files = ['README.md', 'install.py', 'mcp/assistant.py']
files += ['extension/'+name for name in ('manifest.json','bridge.js','content.js','render.js','popup.js','popup.html')]
checksums = []
for target in ('windows-x64', 'macos', 'linux'):
    archive = out / ('jzxz-assistant-'+target+'.zip')
    with ZipFile(archive,'w',ZIP_DEFLATED) as bundle:
        for name in files:
            bundle.write(name, 'jzxz-assistant/'+name)
        if target == 'windows-x64':
            bundle.write('install.cmd','jzxz-assistant/install.cmd')
            bundle.write('mcp/NativeHost.cs','jzxz-assistant/mcp/NativeHost.cs')
            with ZipFile(io.BytesIO(embedded)) as runtime:
                for name in runtime.namelist():
                    bundle.writestr('jzxz-assistant/runtime/'+name, runtime.read(name))
        else:
            bundle.write('install.command','jzxz-assistant/install.command')
    checksums.append(hashlib.sha256(archive.read_bytes()).hexdigest()+'  '+archive.name)
(out/'SHA256SUMS').write_text('\n'.join(checksums)+'\n')
