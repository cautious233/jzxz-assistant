import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import install


class Install(unittest.TestCase):
    @unittest.skipIf(install.WINDOWS, 'Windows installer tested in an isolated Edge profile')
    def test_install_twice_and_start(self):
        with tempfile.TemporaryDirectory(prefix='安装 测试 ') as tmp:
            dest = Path(tmp) / 'JZXZ Assistant'
            registry = Path(tmp) / 'hosts/host.json'
            with patch.object(install, 'DEST', dest), patch.object(install, 'REGISTRY', registry), \
                    patch.object(sys, 'argv', ['install.py', '--no-codex', '--no-open']), \
                    patch('builtins.print'):
                install.main()
                install.main()
                host = json.loads(registry.read_text())
                self.assertRegex(host['allowed_origins'][0], r'^chrome-extension://[a-p]{32}/$')
                self.assertTrue(Path(host['path']).stat().st_mode & 0o100)
                subprocess.run(['/bin/sh', '-n', host['path']], check=True)
                req = '{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n'
                reply = subprocess.check_output([sys.executable, str(dest/'assistant.py')], input=req, text=True)
                self.assertEqual(len(json.loads(reply)['result']['tools']), 13)
                registry.write_text('{"path":"other"}')
                with self.assertRaises(SystemExit):
                    install.main()
                self.assertEqual(json.loads(registry.read_text())['path'], 'other')


if __name__ == '__main__':
    unittest.main()
