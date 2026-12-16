@echo off
setlocal
cd /d "%~dp0"
pip install -r requirements-build.txt || goto :eof

rem ---- 1) build the app (folder mode: fast start, fewer antivirus false positives than --onefile)
pyinstaller --noconfirm --clean --onedir --windowed --name ProxyForge --uac-admin ^
  --icon assets\logo.ico --add-data "assets;assets" ^
  --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick ^
  --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtMultimedia --exclude-module PySide6.QtCharts ^
  main.py || goto :eof

rem ---- 2) bundle the latest sing-box next to the exe (dist\ProxyForge\core\sing-box.exe) so users never download it
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference='Stop'; [Net.ServicePointManager]::SecurityProtocol='Tls12';" ^
  "$r = Invoke-RestMethod https://api.github.com/repos/SagerNet/sing-box/releases/latest;" ^
  "$a = $r.assets | Where-Object { $_.name -like '*windows-amd64.zip' } | Select-Object -First 1;" ^
  "Invoke-WebRequest $a.browser_download_url -OutFile sb.zip; Expand-Archive sb.zip -DestinationPath sb -Force;" ^
  "New-Item -ItemType Directory -Force dist\ProxyForge\core | Out-Null;" ^
  "$d = Get-ChildItem sb -Recurse -Filter sing-box.exe | Select-Object -First 1;" ^
  "Copy-Item $d.FullName dist\ProxyForge\core\sing-box.exe -Force;" ^
  "Copy-Item (Join-Path $d.DirectoryName 'LICENSE') dist\ProxyForge\core\SING-BOX-LICENSE.txt -ErrorAction SilentlyContinue;" ^
  "Write-Host ('sing-box ' + $r.tag_name + ' bundled')" || goto :eof
del /q sb.zip 2>nul & rmdir /s /q sb 2>nul

rem ---- 3) portable zip
powershell -NoProfile -Command "Compress-Archive -Path dist\ProxyForge\* -DestinationPath dist\ProxyForge-portable.zip -Force"

rem ---- 4) installer (only if Inno Setup is installed)
set "ISCC="
where iscc >nul 2>nul && set "ISCC=iscc"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 7\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 7\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 7\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 7\ISCC.exe"
if not defined ISCC if exist "%LocalAppData%\Programs\Inno Setup 7\ISCC.exe" set "ISCC=%LocalAppData%\Programs\Inno Setup 7\ISCC.exe"
if defined ISCC ("%ISCC%" installer.iss) else echo [skip] Inno Setup not found - install it from jrsoftware.org to build the Setup.exe

echo.
echo Done:
echo   dist\ProxyForge\ProxyForge.exe        (portable folder, core included)
echo   dist\ProxyForge-portable.zip
echo   dist\ProxyForge-Setup.exe             (if Inno Setup is installed)