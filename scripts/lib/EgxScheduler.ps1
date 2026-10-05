# EGX Quant Lab - Task Scheduler verification (dot-source this file).
# Runs the real `egxlab scheduled` command through Windows Task Scheduler in an isolated demo home,
# verifies the stored report, checks that a rerun is idempotent, and always removes the temporary task.
Set-StrictMode -Version Latest

function New-EgxSelfTestTaskName {
    "EGXQuantLabSelfTest-" + [guid]::NewGuid().ToString("N").Substring(0, 12)
}

function Wait-EgxTaskCompletion {
    param([Parameter(Mandatory)][string]$TaskName, [int]$TimeoutSec = 600, [double]$PollSec = 5)
    # 267009 = 0x41301 (task is running), 267011 = 0x41303 (task has not yet run)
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

function Invoke-EgxSchedulerTest {
    param(
        [Parameter(Mandatory)][string]$Repo,
        [Parameter(Mandatory)][string]$Work,
        [Parameter(Mandatory)][string]$UvPath,
        [int]$TimeoutSec = 600,
        [double]$PollSec = 5,
        [scriptblock]$NameFactory = { New-EgxSelfTestTaskName }
    )
    $name = & $NameFactory
    $schedHome = Join-Path $Work "scheduled_task_home"
    $result = [ordered]@{ task_name = $name; status = "FAIL"; problems = @(); runs = @(); unregistered = $false }
    $registered = $false
    try {
        if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
            throw "a scheduled task named '$name' already exists; refusing to overwrite it"
        }
        & $UvPath run egxlab --mode demo --home $schedHome demo --replay 0 --no-strategy | Out-Host
        if ($LASTEXITCODE -ne 0) { throw "building the isolated demo home failed (exit $LASTEXITCODE)" }

        $action = New-ScheduledTaskAction -Execute $UvPath -Argument "run egxlab --mode demo --home `"$schedHome`" scheduled" -WorkingDirectory $Repo
        $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddYears(1)   # never fires by itself; started explicitly below
        Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Description "EGX Quant Lab temporary self-test" -ErrorAction Stop | Out-Null
        $registered = $true

        foreach ($i in 1, 2) {            # 1 = first run writes the report, 2 = rerun must be idempotent
            Start-ScheduledTask -TaskName $name -ErrorAction Stop
            $w = Wait-EgxTaskCompletion -TaskName $name -TimeoutSec $TimeoutSec -PollSec $PollSec
            $verifyOut = & $UvPath run egxlab --mode demo --home $schedHome verify-scheduled --expect-reports 1 | Out-String
            $verifyExit = $LASTEXITCODE
            $result.runs += [ordered]@{ run = $i; completed = $w.completed; last_task_result = $w.last_task_result; verify_exit = $verifyExit; verify = $verifyOut.Trim() }
            if (-not $w.completed) { $result.problems += "run ${i}: task did not finish within $TimeoutSec s (state $($w.state))" ; break }
            if ($w.last_task_result -ne 0) { $result.problems += "run ${i}: task exit code $($w.last_task_result)" }
            if ($verifyExit -ne 0) { $result.problems += "run ${i}: stored report/backup verification failed" }
        }
    }
    catch {
        $result.problems += $_.Exception.Message
    }
    finally {
        if ($registered) {
            Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue
            $result.unregistered = -not [bool](Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue)
            if (-not $result.unregistered) { $result.problems += "temporary task '$name' could not be removed" }
        }
    }
    if ($result.problems.Count -eq 0) { $result.status = "PASS" }
    return $result
}
