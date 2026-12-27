import base64
import tempfile
from pathlib import Path
from unittest import TestCase, mock
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.exceptions import InvalidSignature
import release_info as r
from updates import install


class SignedUpdate(TestCase):
    def setUp(self):
        self.key=Ed25519PrivateKey.generate()
        override=mock.patch.object(r,"PUBLIC_KEY",self.key.public_key().public_bytes_raw().hex())
        override.start()
        self.addCleanup(override.stop)
        self.binary=b"MZ"+b"demo"*256

    def signed(self,version="900.0.0"):
        m=r.metadata(self.binary,version)
        return r.payload(dict(m,signature=base64.b64encode(self.key.sign(r.payload(m))).decode()))

    def test_invalid(self):
        raw=self.signed()
        self.assertRaises(InvalidSignature,r.verify_manifest,raw.replace(b"900.",b"901."))
        self.assertRaises(ValueError,r.verify_binary,raw,self.binary+b"!")
        self.assertRaises(ValueError,r.verify_binary,self.signed(r.VERSION),self.binary)
        self.assertRaises(ValueError,r.verify_binary,self.signed("0.1.0"),self.binary)
        self.assertRaises(ValueError,r.verify_manifest,self.signed("../app"))
        self.assertRaises(ValueError,r.verify_manifest,b"a"*5000)

    def test_install(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"青屿.exe"
            path.write_bytes(b"old")
            data=path.with_suffix(".kdbx")
            data.write_bytes(b"unchanged")
            self.assertRaises(ValueError,install,path,self.signed(),b"bad")
            self.assertEqual(path.read_bytes(),b"old")
            install(path,self.signed(),self.binary)
            self.assertEqual(path.read_bytes(),self.binary)
            self.assertEqual(next(Path(d).glob("*.bak")).read_bytes(),b"old")
            self.assertEqual(data.read_bytes(),b"unchanged")

