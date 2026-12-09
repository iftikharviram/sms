<#
.SYNOPSIS
  Puts the runner autostart script into your Startup folder, so the GitHub
  Actions runner and Docker Desktop come up when you sign in.

.DESCRIPTION
  Creates:
    %APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\SMS Actions Runner.lnk
  which runs scripts/runner-autostart.ps1 hidden at logon.

  No elevation required. Safe to run repeatedly (the shortcut is overwritten).

.EXAMPLE
  .\scripts\install-runner-autostart.ps1
  .\scripts\install-runner-autostart.ps1 -Uninstall
#>
param(
  [switch]$Uninstall
)

$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $PSScriptRoot
$script = Join-Path $repoRoot 'scripts\runner-autostart.ps1'
$startup = [Environment]::GetFolderPath('Startup')
$linkPath = Join-Path $startup 'SMS Actions Runner.lnk'

if (-not (Test-Path $script)) { throw "Autostart script not found: $script" }

if ($Uninstall) {
    if (Test-Path $linkPath) {
        Remove-Item $linkPath -Force
        Write-Host "Removed $linkPath"
    }
    else {
        Write-Host "Nothing to remove - shortcut was not present."
    }
    exit 0
}

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($linkPath)
$shortcut.TargetPath = 'powershell.exe'
$shortcut.Arguments = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`""
$shortcut.WorkingDirectory = $repoRoot
$shortcut.Description = 'Starts the GitHub Actions runner and Docker Desktop at logon'
$shortcut.Save()

Write-Host "Created: $linkPath"
Write-Host "  -> runs $script at every logon"
Write-Host ""
Write-Host "To undo: .\scripts\install-runner-autostart.ps1 -Uninstall"
Write-Host "To make it a real Windows service instead (elevated shell):"
Write-Host "  .\scripts\register-runner.ps1 -AsService"
