$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$env:PYTHONUTF8 = '1'
& go -C pqhelper build -mod=readonly -trimpath -buildvcs=false -o ../build/qingyu-age.exe .
if ($LASTEXITCODE -ne 0) { throw "age helper build failed" }
& $python -m PyInstaller --distpath build\release --onefile --windowed --runtime-tmpdir . --noupx --noconfirm --icon qingyu.ico --name "青屿密码库-新版" --add-binary "build/qingyu-age.exe:." --add-data "docs/age-LICENSES.txt:." --add-data "brands.json:." --add-data "dial-flat.png:." --collect-data pykeepass --copy-metadata pykeepass --collect-submodules win32ctypes --collect-data certifi --exclude-module numpy --exclude-module tkinter --exclude-module matplotlib --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick app.py *> build.log
if ($LASTEXITCODE -ne 0) { Get-Content build.log -Tail 18; throw "Build failed" }
$exe = Join-Path $PSScriptRoot 'build\release\青屿密码库-新版.exe'
& $python -c "import subprocess,pathlib,sys; exe=pathlib.Path(sys.argv[1]); subprocess.run([str(exe),'--self-test'],cwd=exe.parent,timeout=90,creationflags=subprocess.CREATE_NO_WINDOW,check=True)" $exe
if ($LASTEXITCODE -ne 0) { throw "Packaged self-test failed" }
New-Item -ItemType Directory -Path 'dist' -Force | Out-Null
Copy-Item -LiteralPath $exe -Destination 'dist\青屿密码库-新版.exe' -Force
Get-Item $exe | Select-Object Name,Length
"Packaged self-test passed"

