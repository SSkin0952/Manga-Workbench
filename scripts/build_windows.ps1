$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $projectRoot
try {
    python -m PyInstaller --noconfirm --clean --windowed --onedir --name MangaWorkbench --paths src --collect-submodules manga_workbench --copy-metadata Pillow --icon src/manga_workbench/desktop/assets/app.ico --add-data 'src/manga_workbench/desktop/assets;manga_workbench/desktop/assets' launcher.pyw
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed' }
    Copy-Item -LiteralPath LICENSE -Destination dist/MangaWorkbench/LICENSE.txt
    Copy-Item -LiteralPath README.md -Destination dist/MangaWorkbench/README.md
    Get-ChildItem -LiteralPath $projectRoot -Filter '*.cmd' -File | Copy-Item -Destination dist/MangaWorkbench
    Compress-Archive -Path dist/MangaWorkbench -DestinationPath dist/MangaWorkbench-windows.zip -Force
} finally { Pop-Location }
