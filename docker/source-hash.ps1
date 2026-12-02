# Prints one SHA-256 fingerprint of everything that goes into the Docker image.
# START_DOCKER.bat rebuilds the image only when this fingerprint differs from the image label
# "vigilia.source_hash". CRLF is normalized to LF in text files, so a git checkout and a ZIP copy of the
# same code give the same fingerprint.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$inputs = @('Dockerfile', '.dockerignore', 'docker', 'backend\app', 'backend\requirements.txt',
            'external_antifraud_b', 'frontend\src', 'frontend\public', 'frontend\index.html',
            'frontend\package.json', 'frontend\package-lock.json', 'frontend\vite.config.ts',
            'frontend\tailwind.config.js', 'frontend\postcss.config.js', 'frontend\tsconfig.json')
$textExt = @('.py', '.ts', '.tsx', '.js', '.json', '.css', '.html', '.txt', '.md', '.sh', '.ps1', '.cjs', '.mjs', '')
$skip = '\\(__pycache__|node_modules|dist|\.venv)\\'

$files = foreach ($p in $inputs) {
    if (Test-Path $p -PathType Leaf) { Get-Item $p }
    elseif (Test-Path $p -PathType Container) { Get-ChildItem $p -Recurse -File }
}
$files = $files | Where-Object { $_.FullName -notmatch $skip -and $_.Extension -ne '.pyc' } |
    Sort-Object { $_.FullName.Substring($root.Length).ToLowerInvariant() }

$sha = [System.Security.Cryptography.SHA256]::Create()
$sb = New-Object System.Text.StringBuilder
foreach ($f in $files) {
    $bytes = [System.IO.File]::ReadAllBytes($f.FullName)
    if ($textExt -contains $f.Extension.ToLowerInvariant()) {
        $text = [System.Text.Encoding]::UTF8.GetString($bytes).Replace("`r`n", "`n")
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($text)
    }
    $h = [System.BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-', '')
    $rel = $f.FullName.Substring($root.Length).TrimStart('\').Replace('\', '/')
    [void]$sb.Append("$rel $h`n")
}
$total = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($sb.ToString()))
[System.BitConverter]::ToString($total).Replace('-', '').Substring(0, 16).ToLowerInvariant()
