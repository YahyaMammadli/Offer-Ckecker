param([switch]$Remove)

$root = Split-Path -Parent $PSScriptRoot
$link = Join-Path ([Environment]::GetFolderPath("Startup")) "Offer Checker.lnk"

if ($Remove) {
    if (Test-Path $link) { Remove-Item $link }
    Write-Output "Autostart removed"
    exit
}

$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$shortcut.TargetPath = Join-Path $root ".venv\Scripts\pythonw.exe"
$shortcut.Arguments = "-m offer_checker"
$shortcut.WorkingDirectory = $root
$shortcut.Save()
Write-Output "Offer Checker will start when you sign in to Windows"
