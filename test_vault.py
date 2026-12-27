from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from importer import combine, decode, draft, parse
from vault import Changed, Entry, ROOT, Vault, classify, generate, write_file


class ImportTests(unittest.TestCase):
    def test_code_groups(self):
        text = ("谷歌账号备用码（example@example.org）\n1234 5678\n4321 1234\n"
                "新的账号：example\n新的密码：mock\n"
                "GitHub recovery codes\nabc12-cdef3\n\n1234 5678\n其他文字")
        note,login,other,orphan,unknown = parse(text)
        self.assertTrue(note.reason and note.entry.private)
        self.assertNotIn("@",note.entry.title)
        self.assertFalse(note.entry.matches("1234"))
        self.assertTrue(note.entry.matches("谷歌"))
        self.assertEqual(len(note.lines),3)
        self.assertFalse(login.entry.private)
        self.assertEqual(login.entry.account,"example")
        self.assertTrue(other.entry.private)
        self.assertFalse(orphan.entry.private)
        self.assertEqual(unknown.lines[0].raw,"其他文字")
        self.assertEqual([x.raw for d in parse(text) for x in d.lines],list(filter(None,text.splitlines())))

    def test_formats(self):
        text = """加速器密码：sampleA

永久卡卡号: SAMPLE-CARD

电脑密码：sampleB

爱奇艺账号： demo01
爱奇艺密码： A:B=C! 
B站帐号: user2
B站密码: fake

facebook账号： demo03
facebook密码： fake

谷歌账号：main
谷歌密码：mock
谷歌主账号：main01
谷歌密码：mock2

谷歌日区账号：region01
谷歌密码：mock3
谷歌美区账号：region02
谷歌密码：mock4

无法识别的一行
"""
        for enc in ("utf-8-sig","utf-8","utf-16","gb18030"):
            drafts = parse(decode(text.encode(enc)))
            self.assertEqual(len(drafts),11)
            self.assertEqual(sum(bool(d.reason) for d in drafts),4)
            self.assertEqual(drafts[3].entry.password,"A:B=C! ")
            self.assertEqual(drafts[8].entry.title,"谷歌日区")
            self.assertEqual(drafts[9].entry.account,"region02")
            self.assertEqual([l.raw for d in drafts for l in d.lines],[l for l in text.splitlines() if l.strip()])

    def test_boundaries(self):
        for text in ["甲账号:a\n乙密码:b","谷歌账号:a\n\n谷歌密码:b","谷歌日区账号:a\n谷歌美区密码:b"]:
            a,b=parse(text)
            self.assertTrue(a.reason and b.reason)
            full=combine(a,b)
            self.assertEqual(full.entry.account,"a")
            self.assertEqual(full.entry.password,"b")
            self.assertTrue(full.reason)
        a,b=parse("甲密码:a\n乙密码:b")
        self.assertRaises(ValueError,combine,a,b)

    def test_search(self):
        e=Entry("甲","User@example.org","password-mock","测试",category="个人")
        self.assertTrue(e.matches("个人 USER 测试"))
        self.assertFalse(e.matches("password-mock"))
        self.assertEqual(classify("个人邮箱",["个人"]),"个人")
        self.assertEqual(classify("Steam"),"游戏")
        self.assertEqual(classify("电脑"),"设备与网络")
        self.assertEqual(classify("不识别"),ROOT)
        self.assertEqual(len(generate()),20)


class StorageTests(unittest.TestCase):
    def test_storage(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"库.kdbx"
            first="测试主密码#123456"
            new="另一个新的测试口令#55"
            v=Vault.new(path,first)
            items=[Entry("同名","demo","unique_fictional_password","备注",category="自定义组",favorite=True),
                   Entry("同名","demo","另一个")]
            v=v.change(items)
            raw=path.read_bytes()
            self.assertNotIn(items[0].password.encode(),raw)
            self.assertNotIn(items[0].category.encode(),raw)
            self.assertRaises(Exception,Vault.open,path,"wrong")
            self.assertRaises(FileExistsError,write_file,path,raw)
            copy=path.with_name("backup.kdbx")
            write_file(copy,raw)
            self.assertEqual(Vault.open(copy,first).entries,v.entries)
            path.write_bytes(raw[:-12]+b"damaged")
            self.assertRaises(Exception,Vault.open,path,first)
            self.assertRaises(Changed,v.change,[Entry("new","test")])
            self.assertEqual(path.read_bytes(),raw[:-12]+b"damaged")
            path.write_bytes(raw)
            edited=replace(items[0],account="new",category="新分类")
            v=v.change([edited])
            v=v.change([replace(edited,trash=True)])
            self.assertEqual(sum(i.trash for i in v.entries),1)
            v=v.change([edited])
            v=v.rekey(first,new)
            self.assertRaises(Exception,Vault.open,path,first)
            self.assertEqual(Vault.open(path,new).entries,v.entries)
            self.assertTrue(any(i.account=="new" and i.favorite and not i.trash for i in v.entries))
            self.assertEqual(len(v.entries),2)


if __name__=="__main__":
    unittest.main()

