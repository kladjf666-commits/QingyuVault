import tempfile
import unittest
from pathlib import Path
from nutstore import Account, EncryptedSnapshot, CollectionClient, SyncError, exchange, revision, tips, matches
from vault import Vault


class Memory:
    def __init__(self):
        self.files={}
    def list(self,create):
        return list(self.files)
    def put(self,name,data):
        assert name not in self.files
        self.files[name]=data.data
    def get(self,name):
        data=self.files[name]
        if not matches(name,data):
            raise SyncError("corrupt")
        return data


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
        self.store.put(n2,C)
        result=exchange(self.store,B,n1,automatic=True)
        self.assertEqual(result.action,"conflict")
        merged=exchange(self.store,B,n1,force=result.heads)
        self.assertEqual(self.store.get(n2),C.data)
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
