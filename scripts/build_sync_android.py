"""Compile the same age sync core for Android JNI and host JVM tests."""
import os
from pathlib import Path
import subprocess
import sys

repo = Path(__file__).resolve().parents[1]
os.chdir(repo / "pqhelper")
build = ["go", "build", "-mod=readonly", "-trimpath", "-buildvcs=false"]
exe = ".exe" if os.name == "nt" else ""
subprocess.run(build + ["-o", "../build/qingyu-age" + exe, "."], check=True)
sdk = Path(os.environ.get("ANDROID_HOME") or os.environ["ANDROID_SDK_ROOT"])
ndk = Path(os.environ.get("QINGYU_NDK", sdk / "ndk/29.0.14206865"))
host = {"win32":"windows", "darwin":"darwin"}.get(sys.platform, "linux")
clang = ndk / f"toolchains/llvm/prebuilt/{host}-x86_64/bin/clang{exe}"
if not clang.is_file():
    sys.exit("Install NDK 29.0.14206865 or set QINGYU_NDK")
for abi, arch, target in [
    ("arm64-v8a", "arm64", "aarch64-linux-android"),
    ("x86_64", "amd64", "x86_64-linux-android"),
    ("armeabi-v7a", "arm", "armv7a-linux-androideabi"),
    ("x86", "386", "i686-linux-android"),
]:
    out = repo / "android/app/build/generated/sync" / abi / "libqingyupq.so"
    out.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, GOOS="android", GOARCH=arch, CGO_ENABLED="1",
               CC=f'"{clang.as_posix()}" --target={target}26')
    subprocess.run(build + ["-buildmode=c-shared", "-ldflags=-s -w",
                            "-o", str(out), "."], env=env, check=True)
    out.with_suffix(".h").unlink(missing_ok=True)
    print(abi, out.stat().st_size, flush=True)
