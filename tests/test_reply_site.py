"""No outbound requests or real credentials."""
import http.client
import json
import threading
import unittest
from unittest.mock import patch

from tools import reply_site as site
from research import reply_service as service


class TestSite(unittest.TestCase):
    def setUp(self):
        server = site.create_server(0)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, args=(.02,), daemon=True).start()
        self.port = server.server_port
        self.body = dict(provider='deepseek', model='sample', message='晚上好呀')
        self.headers = {'Content-Type':'application/json','Authorization':'Bearer TEST_KEY_NEVER_LOG'}

    def call(self, body=None, path='/api/reply', headers=None, method='POST'):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=3)
        self.addCleanup(conn.close)
        if isinstance(body, dict):
            body = json.dumps(body).encode()
        conn.request(method,path,body,headers or self.headers)
        response = conn.getresponse()
        raw = response.read().decode()
        self.assertNotIn('TEST_KEY_NEVER_LOG',raw)
        self.assertEqual(response.getheader('Cache-Control'),'no-store')
        return response.status,raw

    @patch('research.reply_service.exchange')
    def test_browser_targets_never_become_local_proxies(self,send):
        for provider in ('custom_chat','custom_responses','custom_gemini','custom_anthropic','gemini','anthropic'):
            self.assertEqual(self.call(dict(self.body,provider=provider))[0],400)
        status,raw=self.call(path='/api/providers',method='GET')
        self.assertNotIn('custom_chat',raw)
        send.assert_not_called()

    @patch('research.reply_service.exchange')
    def test_cloud_chat(self, send):
        send.return_value = {'choices':[{'message':{'content':'晚上好！'}}],
                             'usage':{'prompt_tokens':42,'completion_tokens':3}}
        status,raw = self.call(self.body)
        self.assertEqual(status,200)
        data=json.loads(raw)
        self.assertEqual(data['reply'],'晚上好！')
        self.assertEqual(data['input_tokens'],42)
        url,key,body=send.call_args.args
        self.assertEqual(url,'https://api.deepseek.com/chat/completions')
        self.assertEqual(key,'TEST_KEY_NEVER_LOG')
        self.assertEqual(body['messages'][-1]['content'],'晚上好呀')
        self.assertNotIn(key,json.dumps(body))
        self.assertEqual(send.call_count,1)

    @patch('research.reply_service.exchange')
    def test_local_and_models(self,send):
        send.return_value = {'models':[{'name':'qwen3:8b'}, {'name':'remote:cloud'}]}
        local={'Content-Type':'application/json'}
        status,raw=self.call({'provider':'ollama'},'/api/models',local)
        self.assertEqual(status,200)
        self.assertEqual(json.loads(raw)['models'],['qwen3:8b'])
        send.return_value = {'message':{'content':'<think>internal</think>周五见！'}}
        status,raw=self.call(dict(self.body,provider='ollama',model='qwen3:8b'),headers=local)
        self.assertEqual(status,200)
        self.assertEqual(json.loads(raw)['reply'],'周五见！')
        url,key,body=send.call_args.args
        self.assertEqual(url,'http://127.0.0.1:11434/api/chat')
        self.assertFalse(key)
        self.assertFalse(body['think'])

    @patch('research.reply_service.exchange')
    def test_guards(self,send):
        for body in [dict(self.body,url='https://example.org'),dict(self.body,message=' '),
                     dict(self.body,provider='other'),dict(self.body,model='bad\nvalue'),
                     dict(self.body,api_key='TEST_KEY_NEVER_LOG'),dict(self.body,message='x'*4001),
                     dict(self.body,provider='ollama'),b'{"a":1,"a":2}',b'notJSON',b'null']:
            self.assertEqual(self.call(body)[0],400)
        for extra,status in [({'Origin':'https://example.org'},403),
                             ({'Host':'malicious.example'},403),
                             ({'Content-Type':'text/plain'},415),
                             ({'Authorization':''},400)]:
            self.assertEqual(self.call(self.body,headers={**self.headers,**extra})[0],status)
        self.assertEqual(self.call(b'x'*66000)[0],413)
        self.assertEqual(self.call(self.body,'/api/reply?key=TEST_KEY_NEVER_LOG')[0],404)
        send.assert_not_called()

    @patch('research.reply_service.exchange')
    def test_response_scrubbed(self,send):
        for value in ['TEST_KEY_NEVER_LOG', '', '<think>incomplete',None]:
            send.return_value={'choices':[{'message':{'content':value}}]}
            self.assertEqual(self.call(self.body)[0],502)
        send.side_effect=OSError('TEST_KEY_NEVER_LOG')
        self.assertEqual(self.call(self.body)[0],502)

    def test_assets(self):
        for url in ['/', '/site.css','/site.js','/bird.svg','/api/providers','/api/scenarios']:
            status,raw=self.call(path=url,method='GET')
            self.assertEqual(status,200)
            if url=='/api/scenarios':
                cases=json.loads(raw)
                self.assertEqual(len(cases),30)
                self.assertTrue(all(set(c)=={'case_id','category','title','dialogue'} for c in cases))
        self.assertEqual(self.call(path='/../core/providers.py',method='GET')[0],404)

    @patch('research.reply_service.exchange')
    def test_decision_and_content(self, send):
        request=dict(self.body,mode='assist',message='对方：下午两点到四点能替我守展台吗；我：三点半我得去接讲师；对方：能帮我顶到几点？')
        status,raw=self.call(request)
        self.assertEqual(status,200)
        self.assertEqual(json.loads(raw)['decision']['deadline'],930)
        send.assert_not_called()
        self.assertFalse(json.loads(self.call(dict(request,intent='wait'))[1])['called'])
        self.assertFalse(json.loads(self.call(dict(request,message='暂时别再联系我了'))[1])['called'])
        send.assert_not_called()
        send.return_value={'choices':[{'message':{'content':'["我能顶到16:00","我能顶到15:20"]'}}]}
        status,raw=self.call(dict(request,intent='accept',reserve=10,
                                   prefs=dict(brief=0.75,warm=0,formal=0)))
        self.assertEqual(status,200)
        r=json.loads(raw)
        self.assertEqual(r['reply'],'我能顶到15:20')
        self.assertEqual(len(r['blocked']),1)
        self.assertTrue(r['called'])
        self.assertNotIn('0.75',str(send.call_args))
        self.assertIn('15:20',str(send.call_args))
        self.assertEqual(send.call_count,1)

    @patch('research.reply_service.exchange')
    def test_feedback(self,send):
        d=dict(prefs=None,features=dict(brief=-.5,warm=0,formal=.1),stars=2,tags=['太啰嗦'])
        status,raw=self.call(d,'/api/learn',{'Content-Type':'application/json'})
        self.assertEqual(status,200)
        self.assertGreater(json.loads(raw)['brief'],0)
        self.assertEqual(self.call(dict(d,stars=8),'/api/learn',{'Content-Type':'application/json'})[0],400)
        send.assert_not_called()

    @patch('research.reply_service.exchange')
    def test_openai_responses(self,send):
        send.return_value={'output':[{'type':'reasoning'},{'type':'message','content':[
            {'type':'output_text','text':'明天见！'}]}],'status':'completed',
                           'usage':{'input_tokens':11,'output_tokens':5}}
        status,raw=self.call(dict(self.body,provider='openai',model='gpt-example'))
        self.assertEqual(status,200)
        url,key,body=send.call_args.args
        self.assertEqual(url,'https://api.openai.com/v1/responses')
        self.assertEqual(key,'TEST_KEY_NEVER_LOG')
        self.assertIs(body['store'],False)
        self.assertEqual(body['input'],self.body['message'])
        self.assertEqual(json.loads(raw)['reply'],'明天见！')
        self.assertEqual(json.loads(raw)['output_tokens'],5)
        send.return_value['status']='incomplete'
        self.assertEqual(self.call(dict(self.body,provider='openai'))[0],502)
        send.return_value={'data':[{'id':'gpt-example'}]}
        self.assertEqual(json.loads(self.call({'provider':'openai'},'/api/models')[1])['models'],['gpt-example'])

class GuestTest(unittest.TestCase):
    def test_isolated_collection(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from research.reply_store import Store
        from uuid import uuid4
        with TemporaryDirectory() as tmp, patch('research.reply_service.exchange') as send:
            store=Store(Path(tmp)/'test.sqlite3')
            server=site.create_server(0,store,'x'*38)
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            threading.Thread(target=server.serve_forever,args=(.02,),daemon=True).start()
            def request(path,data=None,**extra):
                conn=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=3)
                headers={'Content-Type':'application/json','Host':'sample.trycloudflare.com',
                         'Origin':'https://sample.trycloudflare.com','X-Jev-Invite':'x'*38,**extra}
                conn.request('GET' if data is None else 'POST',path,json.dumps(data) if data else None,headers)
                resp=conn.getresponse()
                raw=resp.read()
                conn.close()
                return resp.status, json.loads(raw)
            self.assertEqual(request('/api/providers',**{'X-Jev-Invite':'bad'})[0],403)
            self.assertEqual(request('/api/records')[0],403)
            self.assertEqual(request('/api/delete',{'id':'all'})[0],403)
            self.assertEqual(request('/api/reply',{'message':'hello'})[0],403)
            self.assertEqual(request('/api/providers',Authorization='Bearer DUMMY')[0],403)
            catalog={d['id']:d for d in request('/api/providers')[1]}
            self.assertTrue({'deepseek','openai','anthropic','gemini','custom_chat','custom_responses',
                             'custom_anthropic','custom_gemini','dashscope','moonshot','zhipu',
                             'siliconflow','openrouter'} <= set(catalog))
            self.assertNotIn('ollama',catalog)
            self.assertEqual(catalog['deepseek']['base'],'https://api.deepseek.com')
            data=dict(provider='openai',model='gpt-test',message='早上好',mode='assist')
            payload=request('/api/prepare',data)[1]['request']
            self.assertFalse(payload['store'])
            out=request('/api/finish',dict(data,completion=dict(answer='["早安呀","早呀"]',
                        latency_ms=100,input_tokens=50,output_tokens=12)))[1]
            self.assertIn(out['reply'],['早安呀','早呀'])
            row=dict(data,id=str(uuid4()),participant=str(uuid4()),version='single-v1',reply=out['reply'],
                     tags=['自然得体'],note='语气合适',score=4,action='reply',called=True,latency_ms=100,
                     input_tokens=50,output_tokens=12,candidates=2,blocked=0,personalized=False,
                     feedback_used=False,intent='',case_id='',reserve=None)
            code,receipt=request('/api/ratings',row)
            self.assertEqual(code,200)
            self.assertEqual(set(receipt),{'id','time','source'})
            self.assertEqual(store.list()[0]['note'],'语气合适')
            for name,definition in catalog.items():
                with self.subTest(provider=name):
                    d=dict(data,provider=name,model='org/model-id:01')
                    payload=request('/api/prepare',d)[1]['request']
                    self.assertNotIn('base',payload)
                    if definition['protocol']=='responses':
                        self.assertIs(payload['store'],False)
                    elif definition['protocol']=='gemini':
                        self.assertEqual(payload['contents'][0]['parts'][0]['text'],'早上好')
                    elif definition['protocol']=='anthropic':
                        self.assertEqual(payload['messages'][0]['role'],'user')
                        self.assertIn('system',payload)
                    else:
                        self.assertEqual(payload['messages'][0]['role'],'system')
                    completed=request('/api/finish',dict(d,completion=dict(answer='["你好"]',
                        latency_ms=80,input_tokens=18,output_tokens=2)))[1]
                    self.assertEqual(completed['reply'],'你好')
                    self.assertEqual(completed['provider'],name)
                    self.assertEqual(request('/api/ratings',dict(row,id=str(uuid4()),provider=name))[0],200)
            for invalid in [dict(data,provider='ollama'),dict(data,url='https://example.org'),
                            dict(data,base='https://example.org'),dict(data,api_key='FAKE')]:
                self.assertEqual(request('/api/prepare',invalid)[0],400)
            self.assertEqual(request('/api/ratings',dict(row,id=str(uuid4()),provider='ollama'))[0],400)
            send.assert_not_called()
