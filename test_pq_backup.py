import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pq_backup as pq
from vault import Entry, Vault


class TestPQBackup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.master = secrets.token_urlsafe(24)
        cls.phrase = "独立口令 " + secrets.token_urlsafe(24)
        cls.source = cls.root / "test.kdbx"
        cls.vault = Vault.new(cls.source, cls.master)
        cls.vault = cls.vault.change([Entry("示例", "sample", "synthetic")])
        cls.original = cls.source.read_bytes()
        pub, cls.private = pq.generate(cls.root, cls.phrase)
        cls.public = pq.read_public(pub)
        cls.backup = cls.root / "备份.kdbx.age"
        pq.backup(cls.vault, cls.public, cls.backup)

    def test_roundtrip(self):
        key = self.private.read_bytes()
        self.assertTrue(key.startswith(pq.KEY_HEADER))
        self.assertNotIn(b"AGE-SECRET-KEY", key)
        self.assertNotIn(self.phrase.encode(), key)
        envelope = self.backup.read_bytes()
        self.assertTrue(envelope.startswith(pq.AGE_HEADER))
        self.assertNotIn(self.original, envelope)
        path = self.root / "恢复.kdbx"
        pq.restore(self.backup, self.private, self.phrase, self.master, path)
        self.assertEqual(self.original, path.read_bytes())
        self.assertEqual(Vault.open(path, self.master).entries[0].title, "示例")
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_no_overwrite(self):
        with self.assertRaises(FileExistsError):
            pq.backup(self.vault, self.public, self.source)
        with self.assertRaises(FileExistsError):
            pq.restore(self.backup, self.private, self.phrase, self.master, self.source)
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_invalid_inputs_leave_no_output(self):
        dest = self.root / "invalid.kdbx"
        other = pq.generate(self.root, self.phrase)[1]
        damaged = self.root / "damaged.kdbx.age"
        damaged.write_bytes(self.backup.read_bytes()[:-1])
        for scenario, source, private, phrase, master in (
            ("wrong key", self.backup, other, self.phrase, self.master),
            ("bad passphrase", self.backup, self.private, "wrong", self.master),
            ("bad master", self.backup, self.private, self.phrase, "wrong"),
            ("truncated", damaged, self.private, self.phrase, self.master),
            ("plain kdbx", self.source, self.private, self.phrase, self.master),
        ):
            with self.subTest(scenario):
                with self.assertRaises(pq.BackupError):
                    pq.restore(source, private, phrase, master, dest)
                self.assertFalse(dest.exists())

    def test_reject_invalid_recipients_and_plaintext(self):
        dest = self.root / "invalid.age"
        for public in ("age1classic", self.public + "\n" + self.public, "age1pq1" + "a" * 1952):
            with self.assertRaises(pq.BackupError):
                pq.backup(self.vault, public, dest)
        with patch.object(self.vault, "data", b"synthetic plaintext"):
            with self.assertRaises(pq.BackupError):
                pq.backup(self.vault, self.public, dest)
        with self.assertRaises(pq.BackupError):
            pq.generate(self.root, "short")
        self.assertFalse(dest.exists())

    def test_component_missing_fails_closed(self):
        dest = self.root / "no-helper.age"
        with patch.object(pq, "HELPER", self.root / "missing"):
            with self.assertRaises(pq.BackupError):
                pq.backup(self.vault, self.public, dest)
        self.assertFalse(dest.exists())
