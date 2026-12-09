<#
.SYNOPSIS
  Registers this machine as a self-hosted GitHub Actions runner for the SMS
  repository, so .github/workflows/cd.yml can run `docker compose up` here.

.DESCRIPTION
  CD cannot reach your laptop from GitHub's cloud runners, so the deploy job
  runs on a runner hosted on this machine with the label `docker-host`.
  This script downloads the official runner, configures it against the repo
  and either starts it interactively or installs it as a Windows service.

  Modern runner releases (2.3xx) dropped svc.cmd; running as a service is a
  configure-time flag, `--runasservice`, so installing it needs an elevated
  PowerShell.

  Run it again at any time to refresh an expired/dead runner (--replace).

.EXAMPLE
  # Run for this session only (no elevation needed):
  .\scripts\register-runner.ps1

  # Install as a Windows service so it survives reboots (elevated shell):
  .\scripts\register-runner.ps1 -AsService
#>
param(
  [string]$Repo = "iftikharviram/sms",
  [string]$Label = "docker-host",
  [string]$RunnerDir = "$env:USERPROFILE\sms-actions-runner",
  # Registration token. Leave empty and the script asks the GitHub API for a
  # fresh one using the credentials git already has stored for github.com.
  [string]$Token,
  # Install the runner as a Windows service (requires an elevated shell).
  [switch]$AsService
)

$ErrorActionPreference = "Stop"

function Test-IsElevated {
  $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
  $principal = New-Object Security.Principal.WindowsPrincipal($identity)
  return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Get-GitHubPassword {
  $input = "protocol=https`nhost=github.com`n`n"
  $out = $input | git credential fill 2>$null
  foreach ($line in $out) {
    if ($line -like "password=*") { return $line.Substring(9) }
  }
  throw "No stored github.com credential found. Run 'git credential fill' yourself or pass -Token."
}

if ($AsService -and -not (Test-IsElevated)) {
  throw "-AsService installs a Windows service and therefore needs an elevated PowerShell. Right-click PowerShell -> Run as administrator, then re-run this script."
}

if (-not $Token) {
  Write-Host "Requesting a runner registration token from GitHub..."
  $pat = Get-GitHubPassword
  $headers = @{ Authorization = "Bearer $pat"; Accept = "application/vnd.github+json" }
  $resp = Invoke-RestMethod -Method Post -Headers $headers `
    -Uri "https://api.github.com/repos/$Repo/actions/runners/registration-token"
  $Token = $resp.token
}

$configCmd = Join-Path $RunnerDir "config.cmd"
$alreadyConfigured = Test-Path (Join-Path $RunnerDir ".runner")

if (-not $alreadyConfigured -or -not (Test-Path (Join-Path $RunnerDir "bin"))) {
  Write-Host "Fetching the latest GitHub Actions runner release..."
  $headers = @{ Accept = "application/vnd.github+json" }
  $release = Invoke-RestMethod -Headers $headers `
    -Uri "https://api.github.com/repos/actions/runner/releases/latest"
  $tag = $release.tag_name                       # e.g. v2.338.2
  $version = $tag.TrimStart("v")
  $asset = "actions-runner-win-x64-$version.zip"
  $url = "https://github.com/actions/runner/releases/download/$tag/$asset"

  if (-not (Test-Path $RunnerDir)) { New-Item -ItemType Directory -Path $RunnerDir | Out-Null }
  $zip = Join-Path $RunnerDir $asset

  Write-Host "Downloading $asset ..."
  Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing

  Write-Host "Extracting to $RunnerDir ..."
  Expand-Archive -Path $zip -DestinationPath $RunnerDir -Force
  Remove-Item $zip -Force
}
else {
  Write-Host "Runner already present at $RunnerDir - reconfiguring in place."
}

# An interactive runner must not be alive while the service takes over.
Write-Host "Stopping any running runner processes..."
Get-Process -Name "Runner.Listener", "Runner.Worker" -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 2

$repoUrl = "https://github.com/$Repo"
$name = "$env:COMPUTERNAME-sms-runner"

if ($AsService) {
  Write-Host "Installing the runner as a Windows service (--runasservice)..."
  & $configCmd --unattended --url $repoUrl --token $Token --labels $Label `
    --name $name --replace --runasservice
  if ($LASTEXITCODE -ne 0) { throw "Service configuration failed (exit $LASTEXITCODE)." }
  Write-Host "Runner installed as a service - it now starts with Windows."
}
else {
  Write-Host "Starting the runner for this session..."
  Start-Process -FilePath (Join-Path $RunnerDir "run.cmd") -WorkingDirectory $RunnerDir -WindowStyle Minimized
  Write-Host "Runner started. Re-run with -AsService (elevated) to make it permanent."
}

Write-Host ""
Write-Host "Done. The repo variable DEPLOY_ENABLED must be 'true' for cd.yml to"
Write-Host "deploy on every successful CI run on main (Settings -> Secrets and"
Write-Host "variables -> Actions -> Variables)."
