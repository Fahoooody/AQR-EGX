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

# ---------------------------------------------------------------- ownership record + recovery
# The verifier can be killed (e.g. by the pilot's outer timeout) before its `finally` runs. So before registering, it
# persists an ownership record that lets ANOTHER process find and clean up exactly this run's task and processes:
#   task_name      unique per run (New-EgxSelfTestTaskName)
#   owner_tag    a fresh GUID also written into the task Description; cleanup refuses a same-named task without it
#   process_marker the run's unique isolated home path; it is on the command line of the task action (wrapper), of uv
#                  and of egxlab/python, so the run's processes can be found after the task itself is stopped
# Cleanup = stop the task -> stop the marked processes -> confirm the task is not Running/Queued AND no marked process
# is alive -> unregister -> confirm the task is gone. Anything unconfirmed is a FAIL with recovery commands.
function New-EgxOwnershipRecord {
    param([Parameter(Mandatory)][string]$TaskName, [Parameter(Mandatory)][string]$ProcessMarker, [string]$LogPath = "")
    $tag = [guid]::NewGuid().ToString("N")
    return [ordered]@{ schema = "egx_scheduler_ownership/1"; task_name = $TaskName; owner_tag = $tag
                       description = "EGX Quant Lab temporary self-test owner-tag:$tag"; process_marker = $ProcessMarker
                       invocation_log = $LogPath; verifier_pid = $PID; created_at = (Get-Date).ToUniversalTime().ToString("o")
                       state = "registering"; updated_at = $null; cleanup = $null }
}

function Save-EgxOwnershipRecord {
    param([string]$Path, [Parameter(Mandatory)]$Record)
    if (-not $Path) { return }
    $Record['updated_at'] = (Get-Date).ToUniversalTime().ToString("o")
    $dir = Split-Path -Parent $Path
    if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    $tmp = "$Path.tmp"
    [System.IO.File]::WriteAllText($tmp, (ConvertTo-Json -InputObject $Record -Depth 8), (New-Object System.Text.UTF8Encoding($false)))
    Move-Item -LiteralPath $tmp -Destination $Path -Force       # whole-file replace: a reader never sees half a record
}

function Read-EgxOwnershipRecord {
    param([Parameter(Mandatory)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { return $null }
    $o = Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
    $r = [ordered]@{}
    foreach ($p in $o.PSObject.Properties) { $r[$p.Name] = $p.Value }
    foreach ($k in @("task_name", "owner_tag", "process_marker", "state")) { if (-not $r.Contains($k)) { $r[$k] = $null } }
    return $r
}

# Live processes whose command line contains $Marker (never this process). Windows: Win32_Process via CIM.
function Get-EgxMarkedProcesses {
    param([string]$Marker)
    if (-not $Marker) { return @() }
    $pat = "*" + [System.Management.Automation.WildcardPattern]::Escape($Marker) + "*"
    return @(Get-CimInstance -ClassName Win32_Process -ErrorAction Stop | Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -and $_.CommandLine -like $pat } |
             ForEach-Object { [ordered]@{ pid = [int]$_.ProcessId; name = "$($_.Name)"; command_line = "$($_.CommandLine)" } })
}

function Stop-EgxMarkedProcess {
    param([Parameter(Mandatory)][int]$Id)
    Stop-Process -Id $Id -Force -ErrorAction Stop
}

function Invoke-EgxOwnedTaskCleanup {
    param([Parameter(Mandatory)]$Record, [switch]$ForceStop, [double]$StopTimeoutSec = 30, [double]$PollSec = 1)
    $name = "$($Record['task_name'])"; $tag = "$($Record['owner_tag'])"; $marker = "$($Record['process_marker'])"
    $r = [ordered]@{ task_name = $name; task_found = $false; owner_verified = $false; stop = $null; processes_found = @(); processes_stopped = @()
                     processes_remaining = @(); process_check = "not run"; task_final_state = $null; execution_stopped = $false
                     unregistered = $false; status = "FAIL"; problems = @(); recovery = @() }
    $t = $null
    try { $t = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue } catch { $t = $null }
    if ($t) {
        $r['task_found'] = $true
        $desc = ""; if ($t.PSObject.Properties['Description']) { $desc = "$($t.Description)" }
        if ($tag -and $desc -notlike "*owner-tag:$tag*") {
            $r['problems'] += "a task named '$name' exists but does not carry this run's owner tag; it was NOT touched"
            $r['recovery'] += "Inspect the task '$name' in Task Scheduler yourself; this run does not own it."
            return $r
        }
        $r['owner_verified'] = $true
        if ($ForceStop -or "$($t.State)" -in @('Running', 'Queued')) {
            $r['stop'] = Stop-EgxOwnedTask -TaskName $name -TimeoutSec $StopTimeoutSec -PollSec $PollSec
            if (-not $r['stop']['confirmed']) {
                $detail = if ($r['stop']['error']) { "; $($r['stop']['error'])" } else { "" }
                $r['problems'] += "temporary task '$name' could not be confirmed stopped within $StopTimeoutSec s (state $($r['stop']['final_state']))$detail; unregistering anyway"
            }
        }
    }
    # The task's process tree (uv, egxlab, python) can outlive Stop-ScheduledTask and survives the verifier being killed.
    $procOk = $false
    try {
        $found = @(Get-EgxMarkedProcesses -Marker $marker)
        $r['processes_found'] = @($found | ForEach-Object { [ordered]@{ pid = $_['pid']; name = $_['name'] } })
        foreach ($p in $found) {
            try { Stop-EgxMarkedProcess -Id $p['pid']; $r['processes_stopped'] += $p['pid'] } catch { }
        }
        $deadline = (Get-Date).AddSeconds($StopTimeoutSec)
        while ($true) {
            $left = @(Get-EgxMarkedProcesses -Marker $marker)
            if ($left.Count -eq 0 -or (Get-Date) -ge $deadline) { break }
            Start-Sleep -Milliseconds ([int]($PollSec * 1000))
        }
        $r['processes_remaining'] = @($left | ForEach-Object { [ordered]@{ pid = $_['pid']; name = $_['name']; command_line = $_['command_line'] } })
        $r['process_check'] = "ok"
        $procOk = ($left.Count -eq 0)
        if (-not $procOk) {
            $r['problems'] += "$($left.Count) process(es) of this run still alive after stop: " + (($left | ForEach-Object { "$($_['name']) pid $($_['pid'])" }) -join ", ")
        }
    }
    catch {
        $r['process_check'] = "failed: $($_.Exception.Message)"
        $r['problems'] += "could not list or stop this run's processes ($($_.Exception.Message)); execution not confirmed stopped"
    }
    $taskIdle = $true
    if ($r['task_found']) {
        try {
            $t2 = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
            $r['task_final_state'] = if ($t2) { "$($t2.State)" } else { "Missing" }
            $taskIdle = $r['task_final_state'] -notin @('Running', 'Queued')
        } catch { $taskIdle = $false; $r['task_final_state'] = "unknown" }
    }
    $r['execution_stopped'] = $procOk -and $taskIdle
    if ($r['task_found']) {
        Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue
        $r['unregistered'] = -not [bool](Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue)
        if (-not $r['unregistered']) { $r['problems'] += "temporary task '$name' could not be removed" }
    } else {
        $r['unregistered'] = $true                                   # never registered, or already removed
    }
    if ($r['problems'].Count -gt 0) {
        $m = $marker -replace "'", "''"
        $r['recovery'] += "Stop-ScheduledTask -TaskName '$name'"
        $r['recovery'] += "Get-CimInstance Win32_Process | Where-Object { `$_.CommandLine -like ('*' + [WildcardPattern]::Escape('$m') + '*') } | ForEach-Object { Stop-Process -Id `$_.ProcessId -Force }"
        $r['recovery'] += "Unregister-ScheduledTask -TaskName '$name' -Confirm:`$false"
    } else { $r['status'] = "PASS" }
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
        [scriptblock]$NameFactory = { New-EgxSelfTestTaskName },
        [string]$OwnershipPath = ""        # ownership record for recovery by another process (see Invoke-EgxOwnedTaskCleanup)
    )
    $name = & $NameFactory
    $schedHome = Join-Path $Work "scheduled_task_home"
    $logPath = Join-Path $Work "scheduled_invocations.jsonl"
    $wrapper = Join-Path $script:EgxSchedulerLibDir "egx_scheduled_invocation.ps1"
    $result = [ordered]@{ task_name = $name; status = "FAIL"; problems = @(); runs = @(); invocations = @(); invocation_log = $logPath
                          timed_out = $false; stop = $null; unregistered = $false; cleanup = $null; ownership_path = $OwnershipPath }
    $registered = $false
    $owner = New-EgxOwnershipRecord -TaskName $name -ProcessMarker $schedHome -LogPath $logPath
    try {
        if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
            throw "a scheduled task named '$name' already exists; refusing to overwrite it"
        }
        & $UvPath run egxlab --mode demo --home $schedHome demo --replay 0 --no-strategy | Out-Host
        if ($LASTEXITCODE -ne 0) { throw "building the isolated demo home failed (exit $LASTEXITCODE)" }

        $arg = "-NoProfile -ExecutionPolicy Bypass -File `"$wrapper`" -UvPath `"$UvPath`" -SchedHome `"$schedHome`" -LogPath `"$logPath`""
        $action = New-ScheduledTaskAction -Execute $PowerShellPath -Argument $arg -WorkingDirectory $Repo
        $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddYears(1)   # never fires by itself; started explicitly below
        Save-EgxOwnershipRecord -Path $OwnershipPath -Record $owner           # persisted BEFORE the task exists
        $registered = $true                                                  # from here on, cleanup always runs
        Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Description $owner['description'] -ErrorAction Stop | Out-Null
        $owner['state'] = "registered"; Save-EgxOwnershipRecord -Path $OwnershipPath -Record $owner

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
            # A timed-out (or still running) task is stopped, its processes stopped, and both confirmed stopped BEFORE unregistering.
            $c = Invoke-EgxOwnedTaskCleanup -Record $owner -ForceStop:$result['timed_out'] -StopTimeoutSec $StopTimeoutSec -PollSec ([math]::Min($PollSec, 1))
            $result['cleanup'] = $c; $result['stop'] = $c['stop']; $result['unregistered'] = $c['unregistered']
            foreach ($p in $c['problems']) { $result['problems'] += $p }
            $owner['state'] = if ($c['status'] -eq "PASS") { "removed" } else { "cleanup_incomplete" }
            $owner['cleanup'] = $c
            try { Save-EgxOwnershipRecord -Path $OwnershipPath -Record $owner } catch { $result['problems'] += "ownership record not updated: $($_.Exception.Message)" }
        }
    }
    if ($result['problems'].Count -eq 0) { $result['status'] = "PASS" }
    return $result
}
