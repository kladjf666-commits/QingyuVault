"""Build static pages from a public release inventory and explicitly selected artwork."""
from pathlib import Path
import json, re, shutil, sys
from html import escape

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/"site"
OUT=ROOT/"build"/"web"
OUT.mkdir(exist_ok=True,parents=True)
repo="https://github.com/kladjf666-commits/QingyuVault"
releases=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
tags={}
assets={}
packages={
  "QingyuVault-windows-x64.exe":("win","Windows","Windows x64 · 便携版","EXE"),
  "QingyuVault-android.apk":("android","Android","Android 8.0 及以上","APK"),
  "QingyuVault-macOS-arm64.zip":("arm","macOS","Apple 芯片 · macOS 14+","ZIP"),
  "QingyuVault-macOS-x86_64.zip":("intel","macOS","Intel 芯片 · macOS 14+","ZIP"),
}
for r in releases:
    tag=r["tag_name"]
    if r["draft"] or not re.fullmatch(r"(v|preview-)\d+\.\d+\.\d+",tag):
        continue
    version=tag.removeprefix("preview-").removeprefix("v")
    rank=(not r["prerelease"],tuple(map(int,version.split("."))))
    date=escape(r["published_at"][:10])
    tags[tag]=(rank,version,date)
    for asset in r["assets"]:
        filename=asset["name"]
        if filename not in packages or asset["state"]!="uploaded":
            continue
        code,platform,device,ext=packages[filename]
        digest=asset.get("digest") or ""
        if not re.fullmatch("sha256:[a-f0-9]{64}",digest):
            raise ValueError(f"Missing digest {tag}/{filename}")
        if code not in assets or rank>assets[code][0]:
            assets[code]=(rank,version,date,tag,filename,digest[7:],f"{asset['size']/1048576:.1f} MB")

def download(code):
    *_,tag,filename,sha,size=assets[code]
    return f"{repo}/releases/download/{tag}/{filename}"

def package(code,platform,device,ext):
    rank,version,date,tag,filename,sha,size=assets[code]
    label="稳定版" if rank[0] else "预览版"
    return f"""<article class="package" id="{code}">
      <div class="osicon"><svg><use href="#{code if code in ('win','android') else 'mac'}-icon"/></svg></div>
      <div class="os"><h3>{platform} <small>{label}</small></h3><p>{device}</p></div>
      <div class="tag"><a href="{repo}/releases/tag/{tag}">v{version} ↗</a><p>{date}</p></div>
      <a class="btn" download href="{download(code)}" aria-label="下载 {device} {ext}"><svg><use href="#down"/></svg> 下载 {ext}<small>{size}</small></a>
      <details><summary>校验 SHA-256</summary><div><code>{sha}</code><button type="button" class="copy">复制</button></div></details>
    </article>"""

notes={
    "v1.4.0":"Windows 和 Android 新增坚果云后量子同步，主密码自动解锁同步密钥。迁移前请先备份并升级全部设备。",
    "v1.3.2":"修复 Windows 闲置锁定后搜图进度丢失的问题。解锁后自动恢复搜索和已选图标。",
    "v1.3.1":"加强同步前的密文检查。两端都会拒绝未通过验证的文件及夹带的明文。",
    "v1.3.0":"Windows 与 Android 接入坚果云，支持解锁和保存时同步，检测到冲突会暂停并保留版本。",
    "preview-1.2.0":"首次发布 Android 和 macOS 预览版，支持与 Windows 共用 KDBX 4 加密库。",
    "v1.2.0":"发布 Windows 便携版，提供可选的签名更新、记事本导入和离线图标匹配。",
}
changes=""
for tag,(rank,version,date) in sorted(tags.items(),key=lambda kv:(kv[1][2],kv[1][0][1],kv[1][0][0]),reverse=True):
    changes+=f"""<article><time>{date}</time><div><h3>v{version} {'' if rank[0] else '预览版'}</h3>
    <p>{notes.get(tag,'在 GitHub 查看本次更新内容和安装包。')}</p></div><a href="{repo}/releases/tag/{tag}">发布说明 ↗</a></article>"""
tokens={"REPO":repo,"WIN":download("win"),"VERSION":assets["win"][1],
        "PACKAGES":"".join(package(*p) for p in packages.values()),"CHANGES":changes}
for name in ["index","releases"]:
    content=(SRC/"frame.html").read_text(encoding="utf8")
    content=content.replace("@BODY@",(SRC/(name+".html")).read_text(encoding="utf8"))
    content=content.replace("@TITLE@", "青屿密码库 · 你的密码，由你保管" if name=="index" else "下载与版本记录 · 青屿密码库")
    for marker,value in tokens.items():
        content=content.replace("@"+marker+"@",value)
    assert not re.search(r"@[A-Z]+@",content)
    (OUT/(name+".html")).write_text(content,encoding="utf8")
for source in [SRC/"app.css",SRC/"app.js",SRC/"icon.svg",ROOT/"dial-flat.png",ROOT/"docs"/"current-library.png",ROOT/"docs"/"nutstore.png"]:
    shutil.copyfile(source,OUT/source.name)
print("Built",len(packages),"packages,",len(tags),"releases")
