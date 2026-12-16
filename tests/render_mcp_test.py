import base64
import importlib.util
import json
import io
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

module_path=Path(__file__).resolve().parents[1]/'mcp/assistant.py'
spec=importlib.util.spec_from_file_location('assistant', module_path)
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class Workflow(unittest.TestCase):
    def test_tools_and_types(self):
        listed=m.dispatch({'method':'tools/list'})['tools']
        self.assertEqual(len(listed),10)
        for args in [{'tab_id':True},{'resolution':'bad'},{'count':0}]:
            with self.assertRaises(ValueError):
                m.validate('prepare_render',args)

    def test_native_frame(self):
        request={'id':'chunk-1','method':'upload_chunk','args':{'data':'A'*(256*1024)}}
        response=m.encode({'id':'chunk-1','result':True})
        native_in=io.BytesIO(struct.pack('<I',len(response))+response)
        native_out=io.BytesIO()
        relay=object.__new__(m.Relay)
        relay.request=SimpleNamespace(settimeout=lambda _:None)
        relay.rfile=io.BytesIO(m.encode(request)+b'\n')
        relay.wfile=io.BytesIO()
        with patch.object(m.sys,'stdin',SimpleNamespace(buffer=native_in)), patch.object(m.sys,'stdout',SimpleNamespace(buffer=native_out)):
            relay.handle()
        raw=native_out.getvalue()
        self.assertEqual(struct.unpack('<I',raw[:4])[0],len(raw)-4)
        self.assertEqual(json.loads(raw[4:]),request)
        self.assertTrue(json.loads(relay.wfile.getvalue())['result'])

    def test_chunk_order_and_abort(self):
        img=b'\x89PNG\r\n\x1a\n'+b'A'*(600*1024)
        seen=[]
        images=[]
        def wire(method,args):
            if method=='get_render_state': return {'images':list(images)}
            if method=='upload_chunk':
                self.assertLess(len(m.encode(args)),1024**2)
                self.assertEqual(args['offset'],sum(map(len,seen)))
                seen.append(base64.b64decode(args['data']))
            if method=='upload_finish':
                images.append({'name':'底图.png','url':'https://example/a'})
                raise TimeoutError('reply lost')
            return True
        with tempfile.TemporaryDirectory() as tmp, patch.object(m,'ROOT',Path(tmp)):
            p=Path(tmp)/'底图.png'
            p.write_bytes(img)
            with patch.object(m,'wire',side_effect=wire):
                for _ in range(2):
                    self.assertEqual(len(m.call('upload_images',{'paths':[str(p)],'tab_id':9})['images']),1)
            self.assertEqual(b''.join(seen),img)
            p.write_text('不是图片')
            with self.assertRaises(ValueError):
                m.call('upload_images',{'paths':[str(p)],'tab_id':9})

    def test_submit_tab_precedes_requested_tab(self):
        record={'id':'job','prompt':'原提示词','time':'2026-12-11 11:00:00'}
        seen=[]
        def wire(method,args):
            seen.append((method,args.get('tab_id')))
            return record
        with tempfile.TemporaryDirectory() as tmp, patch.object(m,'ROOT',Path(tmp)), patch.object(m,'wire',side_effect=wire):
            m.call('submit_render',{'tab_id':3,'draft_token':'t','request_id':'r'})
            result=m.call('get_render_job',{'tab_id':8,'job_id':'job'})
            self.assertEqual(result['tab_id'],3)
            self.assertEqual(seen,[('submit_render',3),('get_render_job',3)])

    def test_download(self):
        img=b'\x89PNG\r\n\x1a\n'+b'content'
        def curl(cmd,**kw):
            Path(cmd[cmd.index('--output')+1]).write_bytes(img)
            return SimpleNamespace(returncode=0,stderr=b'')
        with tempfile.TemporaryDirectory() as tmp, patch.object(m,'ROOT',Path(tmp)):
            dest=Path(tmp)/'2k.png'
            args={'destination':str(dest),'job_id':'x','tab_id':1}
            job={'state':'complete','id':'x','images':['https://assets-hs-cdn.jianzhuxuezhang.com/gpt_img/1.png']}
            with patch.object(m,'wire',return_value=job),patch.object(m.subprocess,'run',side_effect=curl):
                m.call('download_render',args)
                self.assertEqual(dest.read_bytes(),img)
                with self.assertRaises(ValueError):m.call('download_render',args)
            with patch.object(m,'wire',return_value=dict(job,images=['https://other.invalid/img'])):
                with self.assertRaisesRegex(ValueError,'CDN'):
                    m.call('download_render',dict(args,destination=str(dest.with_suffix('.jpg'))))
if __name__=='__main__':unittest.main()
