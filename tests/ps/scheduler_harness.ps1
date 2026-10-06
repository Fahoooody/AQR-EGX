# Exercises Invoke-EgxSchedulerTest against stub ScheduledTask cmdlets (Linux/CI). Prints one JSON line per scenario.
# The stub task is a small state machine advanced one step per Get-ScheduledTaskInfo / Get-ScheduledTask poll:
#   Ready --(start_delay polls, still reporting the PREVIOUS run's result)--> Running --(run_polls)--> Ready
# It writes the same start/end log lines as scripts/lib/egx_scheduled_invocation.ps1.
param([string]$Work)
$ErrorActionPreference = "Stop"
$global:Tasks = @{}
$global:Calls = New-Object System.Collections.ArrayList
$global:Scenario = @{}
$global:LastAction = $null

function Get-RunCfg { param([int]$N)
    $cfg = @{ result = 0; exit = 0; start_delay = 0; run_polls = 1; never_starts = $false; no_lastrun_update = $false }
    $runs = $global:Scenario['runs']
    if ($runs -and $runs.Count -ge $N) { foreach ($k in $runs[$N - 1].Keys) { $cfg[$k] = $runs[$N - 1][$k] } }
    return $cfg }
function Add-StubEvent { param($Task, [string]$Event, $ExitCode)
    $o = [ordered]@{ event = $Event; invocation = $Task.Guid; at = (Get-Date).ToUniversalTime().ToString("o") }
    if ($null -ne $ExitCode) { $o['exit'] = $ExitCode }
    [System.IO.File]::AppendAllText($Task.LogPath, (($o | ConvertTo-Json -Compress) + "`n"))
    [void]$global:Calls.Add("Event:${Event}:$($Task.Guid)") }
function Step-Task { param([string]$TaskName)    # advance the simulated task by one poll
    $t = $global:Tasks[$TaskName]
    switch ($t.Phase) {
        'delayed' {
            if ($t.Countdown -gt 0) { $t.Countdown--; if ($t.Result -eq 0 -and $t.Runs -ge 2) { $global:StaleSnapshots++ } }
            else {
                $t.Guid = if ($global:Scenario['reuse_guid']) { 'fixed-guid' } else { [guid]::NewGuid().ToString() }
                Add-StubEvent $t 'start' $null
                $t.State = 'Running'; $t.Result = 267009
                if (-not $t.Cfg.no_lastrun_update) { $t.LastRunTime = Get-Date }
                $t.Phase = 'running'; $t.Countdown = $t.Cfg.run_polls }
        }
        'never' { if ($t.Result -eq 0 -and $t.Runs -ge 2) { $global:StaleSnapshots++ } }
        'running' {
            if ($t.Countdown -lt 0) { }                                  # runs forever
            elseif ($t.Countdown -gt 0) { $t.Countdown-- }
            else { Add-StubEvent $t 'end' $t.Cfg.exit; $t.State = 'Ready'; $t.Result = $t.Cfg.result; $t.Phase = 'done' }
        }
        'stopping' {
            if ($t.Countdown -gt 0) { $t.Countdown-- }
            else { $t.State = 'Ready'; $t.Result = 267014; $t.Phase = 'stopped' }   # 0x41306 terminated by user; no end line
        }
    } }

function Get-ScheduledTask { param([string]$TaskName, $ErrorAction)
    if ($global:Tasks.ContainsKey($TaskName)) {
        Step-Task $TaskName
        $s = $global:Tasks[$TaskName].State
        [void]$global:Calls.Add("Get:$TaskName state=$s")
        return [pscustomobject]@{ TaskName = $TaskName; State = $s; Description = $global:Tasks[$TaskName]['Description'] } }
    [void]$global:Calls.Add("Get:$TaskName missing")
    if ($ErrorAction -eq 'Stop') { throw "task not found: $TaskName" }
    return $null }
function Get-ScheduledTaskInfo { param([string]$TaskName, $ErrorAction)
    Step-Task $TaskName
    $t = $global:Tasks[$TaskName]
    return [pscustomobject]@{ LastTaskResult = $t.Result; LastRunTime = $t.LastRunTime } }
function New-ScheduledTaskAction { param($Execute, $Argument, $WorkingDirectory)
    $global:LastAction = [pscustomobject]@{ Execute = $Execute; Argument = $Argument }; $global:LastAction }
function New-ScheduledTaskTrigger { param([switch]$Once, $At) [pscustomobject]@{ At = $At } }
function Register-ScheduledTask { param($TaskName, $Action, $Trigger, $Description, [switch]$Force, $ErrorAction)
    [void]$global:Calls.Add("Register:$TaskName force=$Force")
    if ($global:Scenario['register_throws']) { throw "Access is denied" }
    if ($global:Tasks.ContainsKey($TaskName)) { throw "exists" }
    $log = [regex]::Match($Action.Argument, '-LogPath "([^"]+)"').Groups[1].Value
    $global:Tasks[$TaskName] = @{ State = 'Ready'; Result = 267011; LastRunTime = [datetime]'1999-11-30'; Runs = 0; Phase = 'idle'; Countdown = 0
                                  Cfg = $null; Guid = $null; LogPath = $log; Description = $Description } }
function Start-ScheduledTask { param($TaskName, $ErrorAction)
    $t = $global:Tasks[$TaskName]; $t.Runs++
    [void]$global:Calls.Add("Start:$TaskName")
    $t.Cfg = Get-RunCfg $t.Runs
    if ($t.Runs -ge 2) { $t.LastRunTime = (Get-Date).AddMinutes(-10) }    # the previous run began long ago
    if ($t.Cfg.never_starts) { $t.Phase = 'never' } else { $t.Phase = 'delayed'; $t.Countdown = $t.Cfg.start_delay } }
function Stop-ScheduledTask { param($TaskName, $ErrorAction)
    [void]$global:Calls.Add("Stop:$TaskName")
    $t = $global:Tasks[$TaskName]
    if ($global:Scenario['stop_never']) { return }                         # task ignores the stop request
    if ($t.State -eq 'Running') { $t.Phase = 'stopping'; $t.Countdown = [int]$global:Scenario['stop_polls'] } }
function Unregister-ScheduledTask { param($TaskName, $Confirm, $ErrorAction)
    [void]$global:Calls.Add("Unregister:$TaskName"); $global:Tasks.Remove($TaskName) }

. (Join-Path $PSScriptRoot "..\..\scripts\lib\EgxScheduler.ps1")
# Process stubs (defined AFTER the library so they override it): $global:Procs = marked processes of the run.
$global:Procs = @()
function Get-EgxMarkedProcesses { param([string]$Marker)
    [void]$global:Calls.Add("Procs:$(@($global:Procs).Count)")
    return @($global:Procs | Where-Object { $Marker -and $_['command_line'] -like "*$Marker*" }) }
function Stop-EgxMarkedProcess { param([int]$Id)
    [void]$global:Calls.Add("Kill:$Id")
    if ($global:Scenario['unkillable']) { throw "Access is denied" }
    $global:Procs = @($global:Procs | Where-Object { $_['pid'] -ne $Id }) }
$uv = Join-Path $PSScriptRoot "stub_uv.ps1"
$env:STUB_UV_LOG = Join-Path $Work "uv.log"
$wrapperScript = Join-Path $PSScriptRoot "..\..\scripts\lib\egx_scheduled_invocation.ps1"

$scenarios = [ordered]@{
    success            = @{ verify = 0 }
    task_fails         = @{ runs = @(@{ result = 1; exit = 1 }); verify = 0 }
    verify_fails       = @{ verify = 1 }
    never_finishes     = @{ runs = @(@{ run_polls = -1 }); stop_polls = 2; verify = 0 }               # timeout -> Stop -> confirmed -> Unregister
    stop_unconfirmed   = @{ runs = @(@{ run_polls = -1 }); stop_never = $true; verify = 0 }           # cannot be stopped: FAIL, still unregistered
    delayed_start      = @{ runs = @(@{ start_delay = 2 }, @{ start_delay = 4 }); verify = 0 }       # stale previous result visible for 4 polls
    second_never_starts = @{ runs = @(@{}, @{ never_starts = $true }); verify = 0 }
    stale_lastruntime  = @{ runs = @(@{}, @{ no_lastrun_update = $true }); verify = 0 }
    reused_invocation  = @{ reuse_guid = $true; verify = 0 }
    register_denied    = @{ register_throws = $true; verify = 0 }
    name_collision     = @{ verify = 0; preexisting = 'EGXQuantLabSelfTest-taken' }
    orphan_process     = @{ runs = @(@{ run_polls = -1 }); stop_polls = 1; verify = 0; procs = 2 }    # task stops, children survive -> killed
    unkillable_process = @{ runs = @(@{ run_polls = -1 }); stop_polls = 1; verify = 0; procs = 1; unkillable = $true }
}
foreach ($k in $scenarios.Keys) {
    $global:Tasks = @{}; $global:Calls.Clear(); $global:Scenario = $scenarios[$k]; $global:LastAction = $null; $global:StaleSnapshots = 0
    $home_ = Join-Path $Work "scheduled_task_home"
    $global:Procs = @(1..([int]$global:Scenario['procs']) | Where-Object { $_ -gt 0 } | ForEach-Object {
        @{ pid = 4000 + $_; name = "python.exe"; command_line = "python -m egxlab --home $home_ scheduled" } })
    $own = Join-Path $Work "ownership_$k.json"; Remove-Item -LiteralPath $own -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath (Join-Path $Work "scheduled_invocations.jsonl") -ErrorAction SilentlyContinue
    $env:STUB_VERIFY_EXIT = "$($global:Scenario['verify'])"; $env:STUB_DEMO_EXIT = "0"
    $nf = { New-EgxSelfTestTaskName }
    if ($global:Scenario['preexisting']) {
        $global:Tasks[$global:Scenario['preexisting']] = @{ State = 'Ready'; Result = 0; Runs = 0; Phase = 'idle'; Owner = 'someone-else' }
        $n = $global:Scenario['preexisting']; $nf = [scriptblock]::Create("'$n'")
    }
    $r = Invoke-EgxSchedulerTest -Repo $Work -Work $Work -UvPath $uv -TimeoutSec 1 -PollSec 0.1 -StopTimeoutSec 1 -NameFactory $nf -OwnershipPath $own
    $ownRec = $null; if (Test-Path $own) { $ownRec = Get-Content -LiteralPath $own -Raw | ConvertFrom-Json }
    $logLines = @(); $lp = Join-Path $Work "scheduled_invocations.jsonl"
    if (Test-Path $lp) { $logLines = @(Get-Content -LiteralPath $lp) }
    [pscustomobject]@{ scenario = $k; status = $r['status']; problems = @($r['problems']); task_name = $r['task_name']; unregistered = $r['unregistered']
                       runs = @($r['runs'] | ForEach-Object { [pscustomobject]$_ }); invocations = @($r['invocations']); stop = $r['stop']; timed_out = $r['timed_out']
                       stale_snapshots = $global:StaleSnapshots; log_lines = $logLines
                       action_execute = if ($global:LastAction) { $global:LastAction.Execute } else { $null }
                       action_argument = if ($global:LastAction) { $global:LastAction.Argument } else { $null }
                       calls = @($global:Calls); remaining_tasks = @($global:Tasks.Keys); cleanup = $r['cleanup']; ownership = $ownRec
                       remaining_procs = @($global:Procs | ForEach-Object { $_['pid'] }) } | ConvertTo-Json -Compress -Depth 8
}

# --- Why the old logic was wrong: it accepted the previous run's LastTaskResult=0 before the new invocation began. ---
function Wait-OldLogic {   # the pre-fix Wait-EgxTaskCompletion, verbatim
    param([string]$TaskName, [int]$TimeoutSec = 600, [double]$PollSec = 5)
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ($true) {
        $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
        $info = Get-ScheduledTaskInfo -TaskName $TaskName -ErrorAction Stop
        $busy = ($task.State -in @('Running', 'Queued')) -or ($info.LastTaskResult -in @(267009, 267011))
        if (-not $busy) { return [ordered]@{ completed = $true; last_task_result = [int64]$info.LastTaskResult; state = "$($task.State)" } }
        if ((Get-Date) -ge $deadline) { return [ordered]@{ completed = $false; last_task_result = [int64]$info.LastTaskResult; state = "$($task.State)" } }
        Start-Sleep -Milliseconds ([int]($PollSec * 1000))
    }
}
$global:Tasks = @{}; $global:Calls.Clear(); $global:Scenario = @{ runs = @(@{}, @{ start_delay = 5 }) }
$oldLog = Join-Path $Work "old_logic.jsonl"; Remove-Item -LiteralPath $oldLog -ErrorAction SilentlyContinue
Register-ScheduledTask -TaskName 'old-logic' -Action ([pscustomobject]@{ Argument = "-LogPath `"$oldLog`"" }) -Trigger $null -Description '' | Out-Null
foreach ($n in 1, 2) {
    Start-ScheduledTask -TaskName 'old-logic'
    if ($n -eq 1) { while ($global:Tasks['old-logic'].Phase -ne 'done') { Get-ScheduledTaskInfo -TaskName 'old-logic' | Out-Null } }
}
$old = Wait-OldLogic -TaskName 'old-logic' -TimeoutSec 1 -PollSec 0.05
[pscustomobject]@{ scenario = 'old_logic_accepts_stale'; old_completed = $old['completed']; old_last_task_result = $old['last_task_result']
                   second_invocation_started = ($global:Tasks['old-logic'].Phase -ne 'delayed') } | ConvertTo-Json -Compress

# --- The real wrapper script, run in a child pwsh against the stub uv. ---
$pwsh = (Get-Process -Id $PID).Path
foreach ($case in @(@{ n = 'wrapper_exit0'; code = 0 }, @{ n = 'wrapper_exit3'; code = 3 })) {
    $log = Join-Path $Work "$($case.n).jsonl"; Remove-Item -LiteralPath $log -ErrorAction SilentlyContinue
    $env:STUB_SCHEDULED_EXIT = "$($case.code)"
    & $pwsh -NoProfile -File $wrapperScript -UvPath $uv -SchedHome (Join-Path $Work "wrapper_home") -LogPath $log | Out-Null
    $code = $LASTEXITCODE
    [pscustomobject]@{ scenario = $case.n; exit = $code; log_lines = @(Get-Content -LiteralPath $log) } | ConvertTo-Json -Compress
}
$env:STUB_SCHEDULED_EXIT = "0"
