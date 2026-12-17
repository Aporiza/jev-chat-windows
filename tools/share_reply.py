"""Host a temporary invited evaluator page, with a separate local-only dashboard."""
import argparse
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import threading

from research.reply_store import Store,DEFAULT
from tools.reply_site import create_server


def serve():
    parser=argparse.ArgumentParser()
    parser.add_argument('--link-file', type=Path,default=DEFAULT.parent/'invitation.txt')
    args=parser.parse_args()
    cloudflared=shutil.which('cloudflared')
    if not cloudflared:
        parser.error('请先安装 Cloudflare 官方 cloudflared 命令行工具。')
    store=Store()
    token=secrets.token_urlsafe(32)
    try:
        admin=create_server(8765,store)
    except OSError:
        parser.error('8765 端口已被占用。若现有邀请仍在运行，请继续使用原链接。')
    with admin,create_server(0,store,token) as guest:
        for server in (admin,guest):
            threading.Thread(target=server.serve_forever,daemon=True).start()
        print('本机管理页 http://127.0.0.1:8765/ ，按 Ctrl+C 关闭本次分享。',flush=True)
        process=subprocess.Popen([cloudflared,'tunnel','--no-autoupdate','--protocol','http2',
                                  '--url',f'http://127.0.0.1:{guest.server_port}'],
                                 stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        try:
            for line in process.stdout:
                match=re.search(r'https://[a-z0-9-]+\.trycloudflare\.com\b',line)
                if match:
                    url=match[0]+'/#'+token
                    print('请分享完整的访客链接（仅本次启动有效）\n'+url,flush=True)
                    args.link_file.parent.mkdir(parents=True,exist_ok=True)
                    tmp=args.link_file.with_name('.invite-'+secrets.token_hex(8))
                    with open(tmp,'x',encoding='utf-8',opener=lambda p,f:os.open(p,f,0o600)) as f:
                        f.write(url+'\n')
                    tmp.replace(args.link_file)
                elif ' ERR ' in line or 'Registered tunnel connection' in line:
                    print(line.rstrip(),flush=True)
            if process.wait():
                raise SystemExit('隧道已停止，请检查网络后重新启动。')
        except KeyboardInterrupt:
            pass
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            guest.shutdown()
            admin.shutdown()


if __name__=='__main__':
    serve()
