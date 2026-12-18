"""Temporary servers for the optional browser smoke test. No provider network."""
import sys
import tempfile
import threading
import json
from pathlib import Path
from tools import reply_site as site


def fixture(url,key,body):
    msg=[{'strategy':'direct','text':'采访十点。'},{'strategy':'explain','text':'采访九点。'},
         {'strategy':'thanks','text':'谢谢你，采访九点呀！'}]
    return dict(status='completed',output=[dict(type='message',content=[
        dict(type='output_text',text=json.dumps(msg))])])


if __name__=='__main__':
    if sys.argv[1]:
        site.ASSETS=Path(sys.argv[1]).resolve()
    site.reply_service.exchange=fixture
    with tempfile.TemporaryDirectory() as tmp:
        store=site.Store(Path(tmp)/'tmp.db')
        with site.create_server(0,store) as admin,site.create_server(0,store,'x'*38) as guest:
            for srv in (admin,guest):
                threading.Thread(target=srv.serve_forever,daemon=True).start()
            print(admin.server_port,guest.server_port)
            sys.stdin.readline()
