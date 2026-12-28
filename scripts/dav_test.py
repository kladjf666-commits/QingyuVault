"""Run both production WebDAV clients against a new local WsgiDAV directory."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import ssl
import ipaddress
import datetime
from cheroot.wsgi import Server
from cheroot.ssl.builtin import BuiltinSSLAdapter
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from wsgidav.wsgidav_app import WsgiDAVApp
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from nutstore import Account, Dav, exchange, CollectionClient, EncryptedSnapshot, transform, PREFIX
from vault import Vault, Entry

def setup_tls(root,server):
    key=ec.generate_private_key(ec.SECP256R1())
    name=x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME,"Qingyu loopback test")])
    now=datetime.datetime.now(datetime.timezone.utc)
    cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
          .serial_number(x509.random_serial_number()).not_valid_before(now-datetime.timedelta(minutes=5))
          .not_valid_after(now+datetime.timedelta(hours=1))
          .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),False)
          .add_extension(x509.BasicConstraints(ca=True,path_length=0),True)
          .sign(key,hashes.SHA256()))
    pem=root/"test.pem"
    private=root/"test.key"
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()))
    server.ssl_adapter=BuiltinSSLAdapter(str(pem),str(private))
    return str(pem)

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root/"cloud").mkdir()
    app = WsgiDAVApp({"provider_mapping":{"/dav":str(root/"cloud")},
                      "simple_dc":{"user_mapping":{"*":True}},
                      "verbose":0,"logging":{"enable":False}})
    server = Server(("127.0.0.1",0),app)
    cert=setup_tls(root,server)
    server.prepare()
    threading.Thread(target=server.serve,daemon=True).start()
    base = f"https://127.0.0.1:{server.bind_addr[1]}/dav/"
    account = Account("unit","mock")
    remote = Dav(account,CollectionClient(base,retry=False,trust_env=False,auth=("unit","mock"),
                                          verify=ssl.create_default_context(cafile=cert)))
    password = "sample-password-青屿"
    markers=["synthetic-dav-title","synthetic-dav-account","synthetic-dav-password","synthetic-dav-private-note"]
    vault = Vault.new(root/"mock.kdbx",password).change([Entry(*markers)])
    upload=EncryptedSnapshot(vault)
    pushed = exchange(remote,upload)
    assert exchange(remote,master=password).data == vault.data
    assert exchange(remote,upload,pushed.name).action=="same"
    print("webdav4 upload, download and compare OK",flush=True)
    if len(sys.argv)>1:
        legacy=root/"cloud"/"QingyuVault-legacy"
        legacy.mkdir()
        old=legacy/(pushed.name[:-4]+".kdbx")
        old.write_bytes(vault.data)
        env = dict(os.environ,QINGYU_MOCK_DAV=base,QINGYU_MOCK_CERT=cert)
        subprocess.run(sys.argv[1:],cwd="android",env=env,check=True)
        assert old.read_bytes()==vault.data
        assert transform(b"D",upload.secret,pushed.name,(legacy/pushed.name).read_bytes())==vault.data
        print("Android legacy migration verified")
        pulled=exchange(remote,upload,pushed.name)
        assert pulled.action=="pull"
        (root/"result.kdbx").write_bytes(pulled.data)
        session_password=vault.session.get() if vault.session else password
        assert Vault.open(root/"result.kdbx",session_password).entries[0].account=="from Android"
        edited=vault.change([Entry("Other","sample","synthetic")])
        assert exchange(remote,EncryptedSnapshot(edited),pushed.name).action=="conflict"
        print("desktop -> Android -> desktop OK, divergent changes detected")
    current=root/"cloud"/"QingyuVault-main"
    received=list(current.glob("*.pqc"))
    assert not list(current.glob("*.kdbx"))
    assert len(received)==(2 if len(sys.argv)>1 else 1)
    for path in received:
        payload=path.read_bytes()
        assert all(s.encode() not in payload for s in markers+[password,"from Android"])
        assert payload.startswith(PREFIX) and vault.data not in payload
        inner=root/"verified.kdbx"
        inner.write_bytes(transform(b"D",upload.secret,path.name,payload))
        assert Vault.open(inner,password).entries[0].password==markers[2]
        try:
            Vault.open(inner,"not-the-password")
        except Exception:
            pass
        else:
            raise AssertionError("Wrong password accepted")
    print("HTTPS encrypted payload and wrong password checks passed",len(received))
    remote.close()
    server.stop()
