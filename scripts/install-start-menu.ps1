# Adds Hush to your Start menu (for your Windows account only; no admin needed).
# Run from the Hush folder:  powershell -ExecutionPolicy Bypass -File scripts\install-start-menu.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$pythonw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $pythonw) { throw 'pythonw.exe was not found. Install Python 3.10+ from python.org first.' }
$programs = [Environment]::GetFolderPath('Programs')
$lnk = Join-Path $programs 'Hush.lnk'
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$s.TargetPath = $pythonw
$s.Arguments = '-m hush'
$s.WorkingDirectory = $root
$s.IconLocation = (Join-Path $root 'hush\assets\hush.ico') + ',0'
$s.Description = 'Black out every screen while automations keep running'
$s.Save()
Write-Host "Added Hush to the Start menu: $lnk"
