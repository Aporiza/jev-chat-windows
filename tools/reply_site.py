"""Run a single-rater web app on IPv4 loopback. Python 3.9+, standard library."""
import argparse
import json
import threading
import re
import secrets
import sqlite3
from research.reply_store import Store, DEFAULT, UUID
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from core.recommend import learn, _features
from research import reply_service
from research.library import library
from research.reply_service import Problem

ASSETS = Path(__file__).resolve().parents[1]/'research'/'reply_web'
FILES = {'/':('index.html','text/html'),'/site.js':('site.js','text/javascript'),
         '/model_api.js':('model_api.js','text/javascript'),
         '/study.js':('study.js','text/javascript'),
         '/site.css':('site.css','text/css'),'/bird.svg':('bird.svg','image/svg+xml')}


def unique(items):
    obj = dict(items)
    if len(obj)!=len(items):
        raise ValueError
    return obj


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass  # Neither query strings nor input should appear in logs.

    def setup(self):
        super().setup()
        self.connection.settimeout(12)

    def send_bytes(self,status,content_type,data):
        self.send_response(status)
        self.send_header('Content-Type',content_type+'; charset=utf-8')
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Frame-Options','DENY')
        # Only the guest page accepts a tester-supplied HTTPS model origin.
        extra_connections = " https:" if self.server.guest else ""
        self.send_header('Content-Security-Policy',
                         "default-src 'self'; object-src 'none'; base-uri 'none'; "
                         "form-action 'none'; frame-ancestors 'none'; connect-src 'self'" + extra_connections)
        self.end_headers()
        self.wfile.write(data)

    def output(self,data,status=200):
        self.send_bytes(status,'application/json',json.dumps(data,ensure_ascii=False,allow_nan=False).encode())

    def allowed(self):
        host = self.headers.get('Host','')
        if self.server.guest:
            valid = re.fullmatch(r'[a-z0-9-]+\.trycloudflare\.com',host)
            origin = 'https://'+host
        else:
            valid = host == f'127.0.0.1:{self.server.server_port}'
            origin = 'http://'+host
        if (not valid or len(self.headers.get_all('Host',[]))!=1
                or self.headers.get('Origin',origin)!=origin
                or self.headers.get('Sec-Fetch-Site') not in (None,'same-origin','none') and self.path!='/'):
            self.output({'error':'请用正确的评测地址重新打开。'},403)
            return False
        if self.server.guest and self.path.startswith('/api/'):
            token=self.headers.get('X-Jev-Invite','')
            if (not token.isascii() or not secrets.compare_digest(token,self.server.invite) or
                    self.headers.get('Authorization') or self.path not in
                    ('/api/providers','/api/scenarios','/api/learn','/api/prepare','/api/finish','/api/ratings')):
                self.output({'error':'无效邀请或无权操作，请重新打开完整的邀请链接。'},403)
                return False
        return True

    def do_GET(self):
        if not self.allowed():
            return
        if self.path in FILES:
            file,mime = FILES[self.path]
            self.send_bytes(200,mime,(ASSETS/file).read_bytes())
        elif self.path == '/api/records' and not self.server.guest:
            try:
                self.output(self.server.store.list())
            except sqlite3.Error:
                self.output({'error':'无法读取本机记录。'},500)
        elif self.path == '/api/providers':
            if self.server.guest:
                self.output([dict(id=k,name=name,base=base,protocol=protocol)
                             for k,(name,base,protocol) in reply_service.BROWSER_PROVIDERS.items()])
            else:
                self.output([dict(id=k,name=name,base=base) for k,(name,base) in reply_service.PROVIDERS.items()])
        elif self.path == '/api/scenarios':
            self.output([{k:c[k] for k in ('case_id','category','title','dialogue')}
                         for c in library() if c['split']=='dev'])
        else:
            self.output({'error':'没有这个页面。'},404)

    def request_data(self):
        if self.path not in ('/api/reply','/api/models','/api/learn','/api/prepare','/api/finish','/api/ratings','/api/delete'):
            raise Problem(404,'没有这个接口。')
        if self.headers.get_content_type()!='application/json':
            raise Problem(415,'只接受 JSON。')
        try:
            if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length',[]))!=1:
                raise ValueError
            size = int(self.headers['Content-Length'])
            if not 0<size<=65536:
                raise Problem(413,'请求大小超出限制。')
            data = json.loads(self.rfile.read(size).decode(),object_pairs_hook=unique)
            json.dumps(data,ensure_ascii=False,allow_nan=False).encode()
        except (ValueError,RecursionError,UnicodeError):
            raise Problem(400,'请求格式有误。') from None
        auth = self.headers.get('Authorization','')
        if auth and (not auth.startswith('Bearer ') or len(self.headers.get_all('Authorization'))!=1):
            raise Problem(400,'请使用 Bearer 认证。')
        if self.path in ('/api/ratings','/api/delete','/api/prepare','/api/finish'):
            if auth or type(data) is not dict:
                raise Problem(400,'请勿提交密钥。')
            if self.path=='/api/ratings':
                saved=self.server.store.save(data,self.server.guest)
                return dict(id=saved['id'],time=saved['time'],source=saved['source'])
            if self.path=='/api/delete':
                if self.server.guest or set(data)!={'id'} or not isinstance(data['id'],str) or not (
                        data['id']=='all' or UUID.fullmatch(data['id'])):
                    raise Problem(403,'不允许删除。')
                self.server.store.delete(data['id'])
                return {'ok':True}
            completion=None
            if self.path=='/api/finish':
                completion=data.pop('completion',None)
                if completion is None:
                    raise Problem(400,'缺少回复。')
            return reply_service.run(data,'',browser=True,completion=completion)
        if self.path=='/api/learn':
            if not auth and type(data) is dict and set(data)=={'prefs','rewrite'}:
                text=data['rewrite']
                if not isinstance(text,str) or not text.strip() or len(text)>1000:
                    raise Problem(400,'请核对修改后的表达。')
                data=dict(prefs=data['prefs'],features=_features(text),stars=5,tags=['像我说的'])
            if auth or type(data) is not dict or set(data)!={'prefs','features','stars','tags'}:
                raise Problem(400,'只接受评分和风格参数。')
            try:
                return learn(**data)
            except (ValueError,TypeError):
                raise Problem(400,'无效偏好或评分。') from None
        if not self.server.slot.acquire(blocking=False):
            raise Problem(409,'上一条请求还在处理，请稍后再试。')
        try:
            return reply_service.run(data,auth[7:],listing=self.path=='/api/models')
        except Problem:
            raise
        except TimeoutError:
            raise Problem(504,'模型响应超时，请稍后再试。') from None
        except Exception:
            local = isinstance(data,dict) and data.get('provider')=='ollama'
            msg = ('无法连接本机 Ollama，请启动服务并确认模型已安装，或接入云端 API。'
                   if local else '模型服务连接或响应异常，请检查网络与模型兼容性。')
            raise Problem(502,msg) from None
        finally:
            self.server.slot.release()

    def do_POST(self):
        if not self.allowed():
            return
        try:
            self.output(self.request_data())
        except Problem as exc:
            self.output({'error':str(exc)},exc.status)
        except (sqlite3.Error,OSError):
            self.output({'error':'本机写入失败，请保留当前页面并重试。'},503)
        except (ValueError,KeyError,TypeError,RecursionError):
            self.output({'error':'无法处理这份数据。'},400)


def create_server(port,store=None,invite=None):
    server = ThreadingHTTPServer(('127.0.0.1',port),Handler)
    server.slot = threading.Lock()
    server.store=store
    server.guest=invite is not None
    server.invite=invite
    return server


def main():
    parser = argparse.ArgumentParser(description='Jev Lab 单人回复评测')
    parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--open',action='store_true',help='打开默认浏览器')
    parser.add_argument('--invite-file',type=Path,help='启动隔离的访客服务，文件中存放随机邀请令牌')
    parser.add_argument('--database',type=Path,default=DEFAULT)
    args = parser.parse_args()
    invite=None
    if args.invite_file:
        invite=args.invite_file.read_text(encoding='ascii').strip()
        if not re.fullmatch('[A-Za-z0-9_-]{32,80}',invite):
            parser.error('无效邀请文件')
    with create_server(args.port,Store(args.database),invite) as server:
        url = f'http://127.0.0.1:{server.server_port}/'
        print('Jev Lab  '+url+'  按 Ctrl+C 退出',flush=True)
        if args.open and not invite:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__=='__main__':
    main()
