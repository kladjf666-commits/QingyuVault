import tempfile
import unittest
from pathlib import Path
from nutstore import Account, MAGIC, SyncError, exchange, revision, tips, matches
from vault import Vault


class Memory:
    def __init__(self):
        self.files={}
    def list(self,create):
        return list(self.files)
    def put(self,name,data):
        assert name not in self.files
        self.files[name]=data
    def get(self,name):
        data=self.files[name]
        if not matches(name,data):
            raise SyncError("corrupt")
        return data


A,B,C,D=[MAGIC+bytes([i])*64 for i in range(4)]


class ExchangeTests(unittest.TestCase):
    def setUp(self):
        self.store=Memory()
        self.base=exchange(self.store,A).name

    def test_offline_edits(self):
        new=exchange(self.store,B,self.base)
        self.assertEqual(exchange(self.store,A,self.base).data,B)
        self.assertEqual(exchange(self.store,B,new.name).action,"same")
        conflict=exchange(self.store,C,self.base)
        self.assertEqual(conflict.action,"conflict")
        self.assertEqual(len(self.store.files),2)
        self.assertEqual(exchange(self.store,C,self.base,take=conflict.heads).data,B)
        exchange(self.store,D,new.name)
        with self.assertRaises(SyncError):
            exchange(self.store,C,self.base,force=conflict.heads)

    def test_two_devices_publish_concurrently(self):
        n1=exchange(self.store,B,self.base).name
        n2=revision(C,[self.base])
        self.store.put(n2,C)
        result=exchange(self.store,B,n1,automatic=True)
        self.assertEqual(result.action,"conflict")
        merged=exchange(self.store,B,n1,force=result.heads)
        self.assertEqual(self.store.get(n2),C)
        self.assertEqual(tips(self.store.files),(merged.name,))
        self.assertEqual(exchange(self.store,C,n2).data,B)

    def test_remote_damage(self):
        latest=exchange(self.store,B,self.base).name
        self.store.files[latest]=D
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
        for name in ["../test","x/y","  ","test?x"]:
            self.assertRaises(SyncError,Account,"user","app",name)
        self.assertRaises(SyncError,exchange,self.store,b"plaintext")
        self.assertRaises(SyncError,tips,["unrelated.kdbx"])
        self.assertEqual(len(self.store.files),1)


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
