# Opens Plumbline (minimised, no browser) when you sign in to Windows.
# To undo: delete the "Plumbline" shortcut from the Startup folder, or run this file with -Remove.
param([switch]$Remove)
$link = Join-Path ([Environment]::GetFolderPath('Startup')) 'Plumbline.lnk'
if ($Remove) { if (Test-Path $link) { Remove-Item $link }; 'Removed'; exit }
$root = Split-Path $PSScriptRoot -Parent
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$s.TargetPath = Join-Path $root 'start.bat'
$s.Arguments = '--no-browser'
$s.WorkingDirectory = $root
$s.WindowStyle = 7
$s.Save()
"Created: $link"
