"""Run both production WebDAV clients against a new local WsgiDAV directory."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from cheroot.wsgi import Server

from wsgidav.wsgidav_app import WsgiDAVApp
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from nutstore import Account, Dav, exchange, CollectionClient
from vault import Vault, Entry

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root/"cloud").mkdir()
    app = WsgiDAVApp({"provider_mapping":{"/dav":str(root/"cloud")},
                      "simple_dc":{"user_mapping":{"*":True}},
                      "verbose":0,"logging":{"enable":False}})
    server = Server(("127.0.0.1",0),app)
    server.prepare()
    threading.Thread(target=server.serve,daemon=True).start()
    base = f"http://127.0.0.1:{server.bind_addr[1]}/dav/"
    account = Account("unit","mock")
    remote = Dav(account,CollectionClient(base,retry=False,trust_env=False,auth=("unit","mock")))
    password = "sample-password-青屿"
    vault = Vault.new(root/"mock.kdbx",password).change([Entry("Test","unit","synthetic")])
    pushed = exchange(remote,vault.data)
    assert exchange(remote).data == vault.data
    assert exchange(remote,vault.data,pushed.name).action=="same"
    print("webdav4 upload, download and compare OK",flush=True)
    if len(sys.argv)>1:
        env = dict(os.environ,QINGYU_MOCK_DAV=base)
        subprocess.run(sys.argv[1:],cwd="android",env=env,check=True)
        pulled=exchange(remote,vault.data,pushed.name)
        assert pulled.action=="pull"
        (root/"result.kdbx").write_bytes(pulled.data)
        assert Vault.open(root/"result.kdbx",password).entries[0].account=="from Android"
        edited=vault.change([Entry("Other","sample","synthetic")])
        assert exchange(remote,edited.data,pushed.name).action=="conflict"
        print("desktop -> Android -> desktop OK, divergent changes detected")
    remote.close()
    server.stop()
