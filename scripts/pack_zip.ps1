$ErrorActionPreference = "Stop"

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$OutDir = Join-Path $Root "data\exports"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

$Ts = Get-Date -Format "yyyyMMdd_HHmmss"
$ZipPath = Join-Path $OutDir "MusicBox_share_$Ts.zip"

Add-Type -AssemblyName System.IO.Compression.FileSystem
$Zip = [System.IO.Compression.ZipFile]::Open($ZipPath, "Create")
$Count = 0

try {
    Get-ChildItem -Path $Root -Recurse -File | ForEach-Object {
        $rel = $_.FullName.Substring($Root.Length + 1)
        if ($rel -match '(^|\\)(\.git|data|\.venv|node_modules|dist|__pycache__|\.pytest_cache|\.vite)(\\|$)') {
            return
        }
        if ($_.Name -match '^(\.env(\.local)?|.*\.db(-wal|-shm)?|.*\.tsbuildinfo|.*\.zip)$') {
            return
        }
        $entryName = "MusicBox/" + ($rel -replace '\\', '/')
        [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($Zip, $_.FullName, $entryName, "Optimal") | Out-Null
        $Count++
    }
} finally {
    $Zip.Dispose()
}

$SizeKB = [math]::Round((Get-Item $ZipPath).Length / 1KB, 1)
Write-Host "[MusicBox] Packed $Count clean files ($SizeKB KB)."
Write-Host "[MusicBox] Saved to: $ZipPath"

if (-not $env:MUSICBOX_NO_EXPLORER) {
    Start-Process explorer.exe "/select,`"$ZipPath`""
}
