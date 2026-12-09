<#
.SYNOPSIS
  Starts the SMS GitHub Actions runner (and Docker Desktop) at logon, so CD
  can deploy without anyone having to open anything by hand.

.DESCRIPTION
  Installed as a shortcut in the user's Startup folder by
  scripts/install-runner-autostart.ps1.

  Why logon and not a Windows service: Docker Desktop has AutoStart=False and
  its backend service is DEMAND_START, so `docker compose` cannot work until
  Docker Desktop is running - which only happens once you sign in. A service
  that starts at boot would beat Docker to the punch and every deploy would
  fail. Starting at logon means both are up together.

  Guards, in order:
    1. exits if Runner.Listener is already running (manual start, or a
       previous logon that never logged off),
    2. exits if the runner is installed as a Windows service - the service
       owns it, and a second instance would fight over the same runner name,
    3. starts Docker Desktop if it is not already running,
    4. otherwise starts run.cmd minimised.
#>
$ErrorActionPreference = 'SilentlyContinue'

$runnerRoot = Join-Path $env:USERPROFILE 'sms-actions-runner'

# 1. Already running?
if (Get-Process -Name 'Runner.Listener' -ErrorAction SilentlyContinue) { exit 0 }

# 2. A Windows service already owns this runner?
$service = Get-CimInstance -ClassName Win32_Service -ErrorAction SilentlyContinue |
    Where-Object { $_.PathName -like "*$runnerRoot*" }
if ($service) { exit 0 }

# 3. Docker Desktop must be up before any deploy can succeed.
if (-not (Get-Process -Name 'Docker Desktop' -ErrorAction SilentlyContinue)) {
    $docker = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
    if (Test-Path $docker) { Start-Process -FilePath $docker }
}

# 4. Start the runner.
if (Test-Path (Join-Path $runnerRoot 'run.cmd')) {
    Start-Process -FilePath (Join-Path $runnerRoot 'run.cmd') `
        -WorkingDirectory $runnerRoot -WindowStyle Minimized
}
