import tempfile
import unittest
from pathlib import Path
from nutstore import Account, EncryptedSnapshot, CollectionClient, SyncError, exchange, revision, tips, transform, publish, PREFIX
from unittest.mock import patch
from vault import Vault, sync_secret


class Memory:
    def __init__(self):
        self.files={}
    def list(self,create):
        return list(self.files)
    def put(self,name,data):
        assert name not in self.files
        assert name.endswith(".pqc") and data.startswith(PREFIX)
        self.files[name]=data
    def get(self,name):
        return self.files[name]


class ExchangeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global A,B,C,D
        tmp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.vault=Vault.new(Path(tmp.name)/"sync.kdbx","unit-password")
        versions=[]
        for i in range(4):
            cls.vault=cls.vault.change(add_group=str(i))
            versions.append(EncryptedSnapshot(cls.vault))
        A,B,C,D=versions

    def setUp(self):
        self.store=Memory()
        self.base=exchange(self.store,A).name

    def test_offline_edits(self):
        new=exchange(self.store,B,self.base)
        self.assertEqual(exchange(self.store,A,self.base).data,B.data)
        self.assertEqual(exchange(self.store,B,new.name).action,"same")
        conflict=exchange(self.store,C,self.base)
        self.assertEqual(conflict.action,"conflict")
        self.assertEqual(len(self.store.files),2)
        self.assertEqual(exchange(self.store,C,self.base,take=conflict.heads).data,B.data)
        exchange(self.store,D,new.name)
        with self.assertRaises(SyncError):
            exchange(self.store,C,self.base,force=conflict.heads)

    def test_two_devices_publish_concurrently(self):
        n1=exchange(self.store,B,self.base).name
        n2=revision(C.data,[self.base])
        publish(self.store,C.secret,n2,C.data)
        result=exchange(self.store,B,n1,automatic=True)
        self.assertEqual(result.action,"conflict")
        merged=exchange(self.store,B,n1,force=result.heads)
        self.assertEqual(transform(b"D",C.secret,n2,self.store.get(n2)),C.data)
        self.assertEqual(tips(self.store.files),(merged.name,))
        self.assertEqual(exchange(self.store,C,n2).data,B.data)

    def test_remote_damage(self):
        latest=exchange(self.store,B,self.base).name
        self.store.files[latest]=D.data
        with self.assertRaises(SyncError):
            exchange(self.store,A,self.base)
        del self.store.files[self.base]
        with self.assertRaises(SyncError):
            exchange(self.store,A,self.base)
        self.store.files.clear()
        with self.assertRaises(SyncError):
            exchange(self.store,A,self.base,automatic=True)
        self.assertEqual(len(self.store.files),0)

    def test_boundaries(self):
        self.assertRaises(SyncError,CollectionClient,"http://127.0.0.1/dav/")
        for name in ["../test","x/y","  ","test?x"]:
            self.assertRaises(SyncError,Account,"user","app",name)
        self.assertRaises(SyncError,exchange,self.store,b"plaintext")
        self.assertRaises(SyncError,exchange,self.store,A.data)
        self.assertRaises(SyncError,tips,["unrelated.kdbx"])
        self.assertEqual(len(self.store.files),1)

    def test_one_password_and_tampering(self):
        wire=self.store.get(self.base)
        self.assertTrue(wire.startswith(PREFIX))
        self.assertIn(b"-> mlkem768x25519 ",wire)
        self.assertNotIn(A.data,wire)
        self.assertNotIn(A.secret,wire)
        self.assertNotIn(b"AGE-SECRET-KEY",wire)
        self.assertEqual(exchange(self.store,master="unit-password").data,A.data)
        for password in ("","wrong"):
            self.assertRaises(SyncError,exchange,self.store,master=password)
        other=revision(B.data,[self.base])
        self.assertRaises(SyncError,transform,b"D",A.secret,other,wire)
        for offset in (0,10,30,50,128,256,-1):
            changed=bytearray(wire)
            changed[offset]^=1
            self.store.files[self.base]=bytes(changed)
            self.assertRaises(SyncError,exchange,self.store,master="unit-password")

    def test_no_fallback(self):
        with patch("nutstore.HELPER",Path("missing-pq-tool")):
            self.assertRaises(SyncError,exchange,self.store,B,self.base)
        self.assertRaises(SyncError,exchange,self.store,B,self.base,active=lambda:False)
        self.store.files[self.base]=A.data
        self.assertRaises(SyncError,exchange,self.store,A,self.base)
        self.assertEqual(len(self.store.files),1)

    def test_upgrade_keeps_original_and_resumes(self):
        store=Memory()
        old=self.base[:-4]+".kdbx"
        child=revision(B.data,[self.base])
        store.files={old:A.data,child[:-4]+".kdbx":B.data}
        self.assertRaises(SyncError,exchange,store,A,old,automatic=True)
        self.assertRaises(SyncError,exchange,store,master="wrong")
        self.assertEqual(len(store.files),2)
        store.files[self.base]=self.store.files[self.base]
        self.assertEqual(exchange(store,A,old).data,B.data)
        self.assertEqual(len(store.files),4)
        self.assertEqual(store.files[old],A.data)
        self.assertEqual(exchange(store,master="unit-password").data,B.data)
        del store.files[child]
        self.assertRaises(SyncError,exchange,store,B,child)

    def test_rotation(self):
        with tempfile.TemporaryDirectory() as folder:
            v=Vault.new(Path(folder)/"rotation.kdbx","old-password")
            store=Memory()
            first=exchange(store,EncryptedSnapshot(v))
            changed=v.rekey("old-password","new-password")
            exchange(store,EncryptedSnapshot(changed),first.name)
            self.assertEqual(exchange(store,master="new-password").data,changed.data)
            self.assertRaises(SyncError,exchange,store,master="old-password")
            self.assertIsNone(v._sync_secret)
            self.assertEqual(transform(b"D",sync_secret("old-password"),first.name,store.get(first.name)),v.data)

    def test_unverified_input(self):
        from copy import copy
        v=copy(self.vault)
        data=v.data
        for bad in (b"plaintext", data[:32], data+b"unprotected", data[:-60]+b"x"*60):
            v.data=bad
            self.assertRaises(SyncError,EncryptedSnapshot,v)
        self.assertRaises(SyncError,EncryptedSnapshot,data)


@unittest.skipUnless(__import__("sys").platform=="win32","Windows Credential Manager")
class ApplyTests(unittest.TestCase):
    def test_session_is_cleared_on_lock_and_rotation(self):
        with tempfile.TemporaryDirectory() as d:
            v=Vault.new(Path(d)/"unit.kdbx","测试-a-long-password")
            self.assertEqual(v.session.get(),"测试-a-long-password")
            session=v.session
            v=v.change(add_group="example")
            self.assertIs(session,v.session)
            v=v.rekey("测试-a-long-password","second-test-password")
            self.assertIsNone(session.get())
            self.assertEqual(v.session.get(),"second-test-password")
            v.end_session()
            self.assertIsNone(v.session.get())
            self.assertIsNone(v._sync_secret)

    def test_conflict_backup_and_wrong_master(self):
        from cloud_ui import verify,replace_with_backup
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"synthetic.kdbx"
            old=Vault.new(path,"unit-password")
            new=old.change(add_group="demo")
            with self.assertRaises(SyncError):
                verify(new.data,path,"wrong")
            with self.assertRaises(SyncError):
                replace_with_backup(old,new)
            backup=replace_with_backup(new,old)
            self.assertEqual(backup.read_bytes(),new.data)
            self.assertEqual(path.read_bytes(),old.data)
