"""Generate and verify synthetic fixtures for the Android unit tests."""
import os
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from vault import Entry, Vault

folder=Path(os.environ["QINGYU_TEST_DIR"])
folder.mkdir(parents=True,exist_ok=True)
password="sample-password-青屿"
if sys.argv[1]=="create":
    v=Vault.new(folder/"desktop.kdbx",password)
    import json
    BRANDS=json.loads((Path(__file__).resolve().parents[1]/"brands.json").read_text(encoding="utf8"))
    import base64
    v.change([Entry("示例","demo-1","demo-secret",category="演示",favorite=True,
                    brand=base64.b64decode(BRANDS["google"][2])),
              Entry("测试笔记",notes="first\nsecond",private=True)])
else:
    v=Vault.open(folder/"android.kdbx",password)
    assert len(v.entries)==2
    assert next(e.password for e in v.entries if e.favorite)=="fictional"
    assert next(e.notes for e in v.entries if e.private)=="line1\nline2"
    v=Vault.open(folder/"edited.kdbx",password)
    e=next(e for e in v.entries if e.favorite)
    assert e.account=="edited-on-android" and e.password=="demo-secret" and e.category=="演示" and e.brand
    assert next(e.notes for e in v.entries if e.private)=="first\nsecond"
    print("KDBX 4 desktop / Android round trip passed")
