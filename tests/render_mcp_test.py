import base64
import importlib.util
import json
import io
import struct
import os
import time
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
        self.assertEqual(len(listed),13)
        for args in [{'tab_id':True},{'resolution':'bad'},{'count':0}]:
            with self.assertRaises(ValueError):
                m.validate('prepare_render',args)

    @unittest.skipIf(os.name=='nt','Unix pipe transport only')
    def test_native_frame(self):
        request={'id':'chunk-1','method':'upload_chunk','args':{'data':'A'*(256*1024)}}
        response=m.encode({'id':'chunk-1','result':True})
        reader,writer=os.pipe()
        self.addCleanup(os.close,reader)
        with os.fdopen(writer,'wb') as out:
            out.write(struct.pack('<I',len(response))+response)
        native_out=io.BytesIO()
        relay=object.__new__(m.Relay)
        relay.request=SimpleNamespace(settimeout=lambda _:None)
        relay.rfile=io.BytesIO(m.encode(request)+b'\n')
        relay.wfile=io.BytesIO()
        with patch.object(m.sys,'stdin',SimpleNamespace(fileno=lambda:reader)), patch.object(m.sys,'stdout',SimpleNamespace(buffer=native_out)):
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

    def test_explicit_tab_and_idempotent_submit(self):
        record={'info':'图片生成|Banana3|自动|2K','state':'running','id':'job','prompt':'原提示词','time':'2026-12-11 11:00:00'}
        seen=[]
        def wire(method,args):
            seen.append((method,args.get('tab_id')))
            if method=='get_render_state':return dict(draft_token='t',mode='图片生成',prompt='原提示词',model='Banana3')
            if method=='list_render_jobs':return []
            return record
        with tempfile.TemporaryDirectory() as tmp, patch.object(m,'ROOT',Path(tmp)), patch.object(m,'wire',side_effect=wire):
            m.call('submit_render',{'tab_id':3,'draft_token':'t','request_id':'r'})
            result=m.call('get_render_job',{'tab_id':8,'job_id':'job'})
            self.assertEqual(result['tab_id'],8)
            self.assertEqual(seen[-1],('get_render_job',8))
            m.call('submit_render',{'tab_id':3,'draft_token':'t','request_id':'r'})
            self.assertEqual(seen.count(('submit_render',3)),1)

    def test_download(self):
        img=b'\x89PNG\r\n\x1a\n'+struct.pack('>I4sII',13,b'IHDR',2048,1152)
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
                with self.assertRaisesRegex(ValueError,'原图'):
                    m.call('download_render',dict(args,destination=str(dest.with_suffix('.jpg'))))
    def test_windows_bridge(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(m,'ROOT',Path(tmp)), patch.object(m,'WINDOWS',True), patch('multiprocessing.connection.Client') as client:
            m.save(Path(tmp)/'pipe.json',dict(address='test',key='aa'*32))
            conn=client.return_value.__enter__.return_value
            conn.recv_bytes.side_effect=lambda n:m.encode({'id':json.loads(conn.send_bytes.call_args.args[0])['id'],'result':{'version':m.VERSION}})
            self.assertEqual(m.call('get_settings',{})['version'],m.VERSION)
            self.assertEqual(client.call_args.kwargs['family'],'AF_PIPE')
            conn.poll.return_value=False
            with self.assertRaises(ConnectionError):m.wire('submit_render',{})
            self.assertEqual(conn.send_bytes.call_count,2)

    def test_lost_reply_and_model_match(self):
        jobs=[]
        def fake(method,args):
            if method=='get_render_state': return dict(mode='图片生成',draft_token='d',prompt='test',model='A')
            if method=='list_render_jobs': return jobs
            if method=='submit_render':
                now=time.strftime('%Y-%m-%d %H:%M:%S')
                jobs.extend(dict(time=now,prompt='test',id=model,info='图片生成|'+model+'|自动|2K') for model in ['A','B'])
                raise ConnectionError('dropped')
            self.fail(method)
        with tempfile.TemporaryDirectory() as tmp, patch.object(m,'ROOT',Path(tmp)),patch.object(m,'wire',side_effect=fake):
            args=dict(tab_id=7,draft_token='d',request_id='test')
            with self.assertRaisesRegex(ValueError,'get_render_request'): m.call('submit_render',args)
            self.assertEqual(m.call('get_render_request',{'request_id':'test'})['candidate_job_ids'],['A'])
            self.assertFalse(m.call('submit_render',args)['resubmit'])
            self.assertEqual(len(jobs),2)

    def test_cdn_and_dimensions(self):
        url='https://assets-hs-cdn.jzxz.com/result/a.png'
        self.assertTrue(m.original_url(url))
        for bad in [url.replace('.com/','.com.invalid/'),url.replace('/result/','/upload/'),url+'?x-oss-process=image/resize,w_480']:
            self.assertFalse(m.original_url(bad))
        webp=b'RIFF'+bytes(4)+b'WEBPVP8X'+bytes(8)+(2047).to_bytes(3,'little')+(1151).to_bytes(3,'little')
        jpeg=bytes.fromhex('ffd8 ffe0 0004 0000 ffc0 0011 08 0480 0800')
        for data in (webp,jpeg):self.assertEqual(m.image_size(io.BytesIO(data),m.image_type(data)),(2048,1152))

    def test_read_only_retries(self):
        with patch.object(m,'transact',side_effect=[dict(history_pending=True),[]]) as t,patch('time.sleep'):
            self.assertEqual(m.call('list_render_jobs',dict(tab_id=7)),[])
            self.assertEqual(t.call_count,2)
        for name in ['submit_render','upload_finish','prepare_render','open_render_page']:
            with patch.object(m,'transact',side_effect=ConnectionError) as t:
                with self.assertRaises(ConnectionError):m.wire(name,{})
                self.assertEqual(t.call_count,1)

if __name__=='__main__':unittest.main()
