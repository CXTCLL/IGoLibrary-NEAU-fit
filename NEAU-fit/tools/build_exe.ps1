# 重新打包 NEAU-fit.exe（需要 Python 3.10+ 与 pyinstaller）
# 用法： powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot          # NEAU-fit/
Set-Location $root
python -m pip install --quiet --upgrade pyinstaller | Out-Null
Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue
python -m PyInstaller --noconfirm --onefile --console --name "NEAU-fit" `
  --paths scripts --paths tools `
  --hidden-import push_session --hidden-import check_install --hidden-import patch_qrcode `
  --distpath dist --workpath build --specpath build neau_fit_cli.py
$exe = Join-Path $root "dist\NEAU-fit.exe"
Get-Item $exe | Select-Object FullName, @{n="MB";e={[math]::Round($_.Length/1MB,2)}}
(Get-FileHash $exe -Algorithm SHA256).Hash