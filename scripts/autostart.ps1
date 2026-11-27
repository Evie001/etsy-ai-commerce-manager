# Starts the app when you sign in to Windows (optional). Everything stays on this computer; nothing is hosted anywhere.
#   powershell -ExecutionPolicy Bypass -File scripts\autostart.ps1           add the shortcut
#   powershell -ExecutionPolicy Bypass -File scripts\autostart.ps1 -Remove   remove it
# The app (and its scheduled research) only runs while this computer is on and you are signed in.
param([switch]$Remove)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$link = Join-Path ([Environment]::GetFolderPath('Startup')) 'Etsy AI Commerce Manager.lnk'
if ($Remove) {
  if (Test-Path $link) { Remove-Item $link; Write-Host '  Removed: the app no longer starts at sign-in.' } else { Write-Host '  Nothing to remove.' }
  exit 0
}
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$s.TargetPath = Join-Path $root 'Start.cmd'
$s.WorkingDirectory = $root
$s.WindowStyle = 7  # minimised
$s.Description = 'Etsy AI Commerce Manager'
$s.Save()
Write-Host "  Added: the app starts when you sign in. Remove with: scripts\autostart.ps1 -Remove"
