# Removes the Hush Start-menu shortcut. Your settings stay in %APPDATA%\Hush.
$lnk = Join-Path ([Environment]::GetFolderPath('Programs')) 'Hush.lnk'
if (Test-Path $lnk) { Remove-Item $lnk; Write-Host "Removed $lnk" } else { Write-Host 'Hush was not in the Start menu.' }
