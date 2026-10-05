# EGX Quant Lab - Task Scheduler verification (dot-source this file).
# Runs the real `egxlab scheduled` command through Windows Task Scheduler in an isolated demo home, verifies the stored
# report, checks that a rerun is idempotent, and always stops (if needed) and removes the temporary task.
#
# Identifying an invocation: the task action is scripts/lib/egx_scheduled_invocation.ps1, which appends a "start" and an
# "end" JSON line (with a fresh GUID) to an invocation log in the isolated work dir. A run only counts once a NEW start
# line appears after the pre-start log position AND Get-ScheduledTaskInfo.LastRunTime has advanced; it only completes with
# the matching end line plus a terminal task state. A stale LastTaskResult of the previous run is never accepted.
Set-StrictMode -Version Latest

$script:EgxSchedulerLibDir = $PSScriptRoot

function New-EgxSelfTestTaskName {
    "EGXQuantLabSelfTest-" + [guid]::NewGuid().ToString("N").Substring(0, 12)
}

function ConvertTo-EgxIsoString {
    param($Value)
    if ($Value -is [datetime]) { return $Value.ToUniversalTime().ToString("o") }   # ConvertFrom-Json on pwsh 7 parses ISO dates
    return "$Value"
}

# Returns the parsed events of the invocation log (in file order). Tolerates a missing file, a file the wrapper is
# appending to right now, and a half-written last line. Callers wrap the call in @().
function Read-EgxInvocationLog {
    param([Parameter(Mandatory)][string]$Path)
    $events = New-Object System.Collections.ArrayList
    $text = $null
    $fs = $null
    try {
        $fs = New-Object System.IO.FileStream($Path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
        $sr = New-Object System.IO.StreamReader($fs, [System.Text.Encoding]::UTF8)
        $text = $sr.ReadToEnd()
    }
    catch { return @() }
    finally { if ($fs) { $fs.Dispose() } }
    foreach ($line in ($text -split "`r?`n")) {
        if ([string]::IsNullOrWhiteSpace($line)) { continue }
        try { $o = $line | ConvertFrom-Json } catch { continue }
        if ($null -eq $o -or -not $o.PSObject.Properties['event'] -or -not $o.PSObject.Properties['invocation']) { continue }
        $exitCode = $null
        if ($o.PSObject.Properties['exit']) { $exitCode = [int]$o.exit }
        $at = $null
        if ($o.PSObject.Properties['at']) { $at = ConvertTo-EgxIsoString $o.at }
        [void]$events.Add([ordered]@{ event = "$($o.event)"; invocation = "$($o.invocation)"; exit = $exitCode; at = $at })
    }
    return @($events)
}

# Waits (bounded) for a NEW invocation: a start line after $BaselineCount existing events AND LastRunTime advanced past
# $Since (compared at whole-second resolution, because Task Scheduler stores LastRunTime without fractions).
function Wait-EgxInvocationStart {
    param(
        [Parameter(Mandatory)][string]$TaskName, [Parameter(Mandatory)][string]$LogPath,
        [Parameter(Mandatory)][int]$BaselineCount, [Parameter(Mandatory)][datetime]$Since,
        [int]$TimeoutSec = 600, [double]$PollSec = 5
    )
    $minRunTime = $Since.AddTicks(-($Since.Ticks % [TimeSpan]::TicksPerSecond))
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    $polls = 0
    while ($true) {
        $polls++
        $events = @(Read-EgxInvocationLog -Path $LogPath)
        $newStarts = @($events | Select-Object -Skip $BaselineCount | Where-Object { $_['event'] -eq 'start' })
        $info = Get-ScheduledTaskInfo -TaskName $TaskName -ErrorAction Stop
        $lastRun = [datetime]$info.LastRunTime
        $advanced = $lastRun -ge $minRunTime
        if ($newStarts.Count -ge 1 -and $advanced) {
            return [ordered]@{ started = $true; invocation = $newStarts[0]['invocation']; start_at = $newStarts[0]['at']; polls = $polls
                               last_run_time = $lastRun.ToString("o"); last_task_result = [int64]$info.LastTaskResult; reason = $null }
        }
        if ((Get-Date) -ge $deadline) {
            $reason = if ($newStarts.Count -eq 0) { "no new start line in the invocation log" } else { "a new start line was logged but LastRunTime did not advance" }
            return [ordered]@{ started = $false; invocation = $null; start_at = $null; polls = $polls
                               last_run_time = $lastRun.ToString("o"); last_task_result = [int64]$info.LastTaskResult
                               reason = "$reason; the task still reports LastTaskResult $([int64]$info.LastTaskResult) / LastRunTime $($lastRun.ToString('s')), which belong to the previous run and were not accepted" }
        }
        Start-Sleep -Milliseconds ([int]($PollSec * 1000))
    }
}

# Waits (bounded) for the end line of one specific invocation (searched after $BaselineCount) AND a terminal task state.
function Wait-EgxInvocationEnd {
    param(
        [Parameter(Mandatory)][string]$TaskName, [Parameter(Mandatory)][string]$LogPath, [Parameter(Mandatory)][string]$Invocation,
        [int]$BaselineCount = 0, [int]$TimeoutSec = 600, [double]$PollSec = 5
    )
    # 267009 = 0x41301 (task is running), 267011 = 0x41303 (task has not yet run)
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ($true) {
        $events = @(Read-EgxInvocationLog -Path $LogPath)
        $end = @($events | Select-Object -Skip $BaselineCount | Where-Object { $_['event'] -eq 'end' -and $_['invocation'] -eq $Invocation }) | Select-Object -First 1
        $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
        $info = Get-ScheduledTaskInfo -TaskName $TaskName -ErrorAction Stop
        $terminal = -not (("$($task.State)" -in @('Running', 'Queued')) -or ($info.LastTaskResult -in @(267009, 267011)))
        $done = ($null -ne $end) -and $terminal
        if ($done -or (Get-Date) -ge $deadline) {
            $endExit = $null; $endAt = $null
            if ($null -ne $end) { $endExit = $end['exit']; $endAt = $end['at'] }
            return [ordered]@{ completed = $done; has_end_line = ($null -ne $end); invocation_exit = $endExit; end_at = $endAt
                               last_task_result = [int64]$info.LastTaskResult; state = "$($task.State)" }
        }
        Start-Sleep -Milliseconds ([int]($PollSec * 1000))
    }
}

# Stops the task this module registered and polls (bounded) until it is no longer Running/Queued.
function Stop-EgxOwnedTask {
    param([Parameter(Mandatory)][string]$TaskName, [double]$TimeoutSec = 30, [double]$PollSec = 1)
    $r = [ordered]@{ requested = $false; confirmed = $false; final_state = $null; error = $null }
    try { Stop-ScheduledTask -TaskName $TaskName -ErrorAction Stop; $r['requested'] = $true }
    catch { $r['error'] = $_.Exception.Message }
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ($true) {
        $t = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        if (-not $t) { $r['final_state'] = 'Missing'; $r['confirmed'] = $true; break }
        $r['final_state'] = "$($t.State)"
        if ($r['final_state'] -notin @('Running', 'Queued')) { $r['confirmed'] = $true; break }
        if ((Get-Date) -ge $deadline) { break }
        Start-Sleep -Milliseconds ([int]($PollSec * 1000))
    }
    return $r
}

function Invoke-EgxSchedulerTest {
    param(
        [Parameter(Mandatory)][string]$Repo,
        [Parameter(Mandatory)][string]$Work,
        [Parameter(Mandatory)][string]$UvPath,
        [int]$TimeoutSec = 600,
        [double]$PollSec = 5,
        [double]$StopTimeoutSec = 30,
        [string]$PowerShellPath = "powershell.exe",
        [scriptblock]$NameFactory = { New-EgxSelfTestTaskName }
    )
    $name = & $NameFactory
    $schedHome = Join-Path $Work "scheduled_task_home"
    $logPath = Join-Path $Work "scheduled_invocations.jsonl"
    $wrapper = Join-Path $script:EgxSchedulerLibDir "egx_scheduled_invocation.ps1"
    $result = [ordered]@{ task_name = $name; status = "FAIL"; problems = @(); runs = @(); invocations = @(); invocation_log = $logPath
                          timed_out = $false; stop = $null; unregistered = $false }
    $registered = $false
    try {
        if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
            throw "a scheduled task named '$name' already exists; refusing to overwrite it"
        }
        & $UvPath run egxlab --mode demo --home $schedHome demo --replay 0 --no-strategy | Out-Host
        if ($LASTEXITCODE -ne 0) { throw "building the isolated demo home failed (exit $LASTEXITCODE)" }

        $arg = "-NoProfile -ExecutionPolicy Bypass -File `"$wrapper`" -UvPath `"$UvPath`" -SchedHome `"$schedHome`" -LogPath `"$logPath`""
        $action = New-ScheduledTaskAction -Execute $PowerShellPath -Argument $arg -WorkingDirectory $Repo
        $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddYears(1)   # never fires by itself; started explicitly below
        Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Description "EGX Quant Lab temporary self-test" -ErrorAction Stop | Out-Null
        $registered = $true

        $previous = $null
        foreach ($i in 1, 2) {            # 1 = first run writes the report, 2 = rerun must be idempotent
            $baseline = @(Read-EgxInvocationLog -Path $logPath).Count
            $since = Get-Date
            Start-ScheduledTask -TaskName $name -ErrorAction Stop
            $run = [ordered]@{ run = $i; started = $false; invocation = $null; since = $since.ToUniversalTime().ToString("o"); start_at = $null
                               end_at = $null; start_wait_sec = $null; run_sec = $null; start_polls = $null; last_run_time = $null
                               completed = $false; invocation_exit = $null; last_task_result = $null; verify_exit = $null; verify = $null }
            $result['runs'] += $run

            $s = Wait-EgxInvocationStart -TaskName $name -LogPath $logPath -BaselineCount $baseline -Since $since -TimeoutSec $TimeoutSec -PollSec $PollSec
            $run['start_wait_sec'] = [math]::Round(((Get-Date) - $since).TotalSeconds, 2)
            $run['start_polls'] = $s['polls']; $run['last_run_time'] = $s['last_run_time']
            if (-not $s['started']) {
                $result['timed_out'] = $true
                $result['problems'] += "run ${i}: no new task invocation started within $TimeoutSec s ($($s['reason']))"
                break
            }
            $run['started'] = $true; $run['invocation'] = $s['invocation']; $run['start_at'] = $s['start_at']
            $result['invocations'] += $s['invocation']
            if ($null -ne $previous -and $previous -eq $s['invocation']) {
                $result['problems'] += "run ${i}: invocation id $($s['invocation']) is the same as the previous run's; this is not a new invocation"
            }
            $previous = $s['invocation']

            $ranFrom = Get-Date
            $w = Wait-EgxInvocationEnd -TaskName $name -LogPath $logPath -Invocation $s['invocation'] -BaselineCount $baseline -TimeoutSec $TimeoutSec -PollSec $PollSec
            $run['run_sec'] = [math]::Round(((Get-Date) - $ranFrom).TotalSeconds, 2)
            $run['completed'] = $w['completed']; $run['end_at'] = $w['end_at']; $run['invocation_exit'] = $w['invocation_exit']
            $run['last_task_result'] = $w['last_task_result']
            if (-not $w['completed']) {
                $result['timed_out'] = $true
                $result['problems'] += "run ${i}: task did not finish within $TimeoutSec s (state $($w['state']), end line logged: $($w['has_end_line']))"
                break
            }
            $verifyOut = & $UvPath run egxlab --mode demo --home $schedHome verify-scheduled --expect-reports 1 | Out-String
            $verifyExit = $LASTEXITCODE
            $run['verify_exit'] = $verifyExit; $run['verify'] = $verifyOut.Trim()
            if ($w['last_task_result'] -ne 0) { $result['problems'] += "run ${i}: task exit code $($w['last_task_result'])" }
            if ($w['invocation_exit'] -ne 0) { $result['problems'] += "run ${i}: invocation exit code $($w['invocation_exit'])" }
            if ($verifyExit -ne 0) { $result['problems'] += "run ${i}: stored report/backup verification failed" }
        }
    }
    catch {
        $result['problems'] += $_.Exception.Message
    }
    finally {
        if ($registered) {
            # A timed-out (or otherwise still running) task must be stopped and confirmed stopped BEFORE it is unregistered.
            $state = $null
            try { $t = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue; if ($t) { $state = "$($t.State)" } } catch { }
            if ($result['timed_out'] -or $state -in @('Running', 'Queued')) {
                $stop = Stop-EgxOwnedTask -TaskName $name -TimeoutSec $StopTimeoutSec -PollSec ([math]::Min($PollSec, 1))
                $result['stop'] = $stop
                if (-not $stop['confirmed']) {
                    $detail = if ($stop['error']) { "; $($stop['error'])" } else { "" }
                    $result['problems'] += "temporary task '$name' could not be confirmed stopped within $StopTimeoutSec s (state $($stop['final_state']))$detail; unregistering anyway"
                }
            }
            Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue
            $result['unregistered'] = -not [bool](Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue)
            if (-not $result['unregistered']) { $result['problems'] += "temporary task '$name' could not be removed" }
        }
    }
    if ($result['problems'].Count -eq 0) { $result['status'] = "PASS" }
    return $result
}
