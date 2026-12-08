<#
.SYNOPSIS
  Registers this machine as a self-hosted GitHub Actions runner for the SMS
  repository, so .github/workflows/cd.yml can run `docker compose up` here.

.DESCRIPTION
  CD cannot reach your laptop from GitHub's cloud runners, so the deploy job
  runs on a runner hosted on this machine with the label `docker-host`.
  This script downloads the official runner, configures it against the repo
  and starts it.

  Run it again at any time to refresh an expired/dead runner (--replace).

.EXAMPLE
  # Start a runner for this session only:
  .\scripts\register-runner.ps1

  # Install it as a Windows service so it survives reboots (needs an
  # elevated PowerShell):
  .\scripts\register-runner.ps1 -InstallService
#>
param(
  [string]$Repo = "iftikharviram/sms",
  [string]$Label = "docker-host",
  [string]$RunnerDir = "$env:USERPROFILE\sms-actions-runner",
  # Registration token. Leave empty and the script asks the GitHub API for a
  # fresh one using the credentials git already has stored for github.com.
  [string]$Token,
  [switch]$InstallService
)

$ErrorActionPreference = "Stop"

function Get-GitHubPassword {
  $input = "protocol=https`nhost=github.com`n`n"
  $out = $input | git credential fill 2>$null
  foreach ($line in $out) {
    if ($line -like "password=*") { return $line.Substring(9) }
  }
  throw "No stored github.com credential found. Run 'git credential fill' yourself or pass -Token."
}

if (-not $Token) {
  Write-Host "Requesting a runner registration token from GitHub..."
  $pat = Get-GitHubPassword
  $headers = @{ Authorization = "Bearer $pat"; Accept = "application/vnd.github+json" }
  $resp = Invoke-RestMethod -Method Post -Headers $headers `
    -Uri "https://api.github.com/repos/$Repo/actions/runners/registration-token"
  $Token = $resp.token
}

Write-Host "Fetching the latest GitHub Actions runner release..."
$headers = @{ Accept = "application/vnd.github+json" }
$release = Invoke-RestMethod -Headers $headers `
  -Uri "https://api.github.com/repos/actions/runner/releases/latest"
$tag = $release.tag_name                       # e.g. v2.330.0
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

$env:RUNNER_ALLOW_RUNASROOT = "1"
$repoUrl = "https://github.com/$Repo"

Write-Host "Configuring the runner against $repoUrl ..."
& (Join-Path $RunnerDir "config.cmd") `
  --url $repoUrl --token $Token --labels $Label `
  --name "$env:COMPUTERNAME-sms-runner" --unattended --replace
if ($LASTEXITCODE -ne 0) { throw "Runner configuration failed (exit $LASTEXITCODE)." }

if ($InstallService) {
  Write-Host "Installing the runner as a Windows service..."
  & (Join-Path $RunnerDir "svc.cmd") install
  & (Join-Path $RunnerDir "svc.cmd") start
  Write-Host "Runner installed as a service - it now starts with Windows."
}
else {
  Write-Host "Starting the runner for this session..."
  Start-Process -FilePath (Join-Path $RunnerDir "run.cmd") -WorkingDirectory $RunnerDir -WindowStyle Minimized
  Write-Host "Runner started. Re-run with -InstallService (elevated) to make it permanent."
}

Write-Host ""
Write-Host "Done. In the repo settings, set the variable DEPLOY_ENABLED=true"
Write-Host "(Settings -> Secrets and variables -> Actions -> Variables) to let"
Write-Host "cd.yml deploy on every push to main."
