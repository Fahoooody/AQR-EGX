# Registers a per-user Windows Task Scheduler job that runs after the EGX close (Sun-Thu).
# Review before running. Remove with: Unregister-ScheduledTask -TaskName "EGXQuantLabDaily"
param([string]$Time = "17:30", [string]$Mode = "real")
$repo = Split-Path -Parent $PSScriptRoot
$uv = (Get-Command uv).Source
$action = New-ScheduledTaskAction -Execute $uv -Argument "run egxlab --mode $Mode scheduled" -WorkingDirectory $repo
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday,Monday,Tuesday,Wednesday,Thursday -At $Time
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 15)
Register-ScheduledTask -TaskName "EGXQuantLabDaily" -Action $action -Trigger $trigger -Settings $settings -Description "EGX Quant Lab daily report, backup, checkpoint (idempotent)"
# StartWhenAvailable re-runs a missed job after sleep/reboot; the run is idempotent, so retries never duplicate.
