# Exercises Invoke-EgxSchedulerTest against stub ScheduledTask cmdlets (Linux/CI). Prints one JSON line per scenario.
param([string]$Work)
$ErrorActionPreference = "Stop"
$global:Tasks = @{}
$global:Calls = New-Object System.Collections.ArrayList
$global:Scenario = @{}

function Get-ScheduledTask { param([string]$TaskName, $ErrorAction)
    [void]$global:Calls.Add("Get:$TaskName")
    if ($global:Tasks.ContainsKey($TaskName)) { return [pscustomobject]@{ TaskName = $TaskName; State = $global:Tasks[$TaskName].State } }
    if ($ErrorAction -eq 'Stop') { throw "task not found: $TaskName" }
    return $null }
function Get-ScheduledTaskInfo { param([string]$TaskName, $ErrorAction)
    return [pscustomobject]@{ LastTaskResult = $global:Tasks[$TaskName].Result } }
function New-ScheduledTaskAction { param($Execute, $Argument, $WorkingDirectory) [pscustomobject]@{ Execute = $Execute; Argument = $Argument } }
function New-ScheduledTaskTrigger { param([switch]$Once, $At) [pscustomobject]@{ At = $At } }
function Register-ScheduledTask { param($TaskName, $Action, $Trigger, $Description, [switch]$Force, $ErrorAction)
    [void]$global:Calls.Add("Register:$TaskName force=$Force")
    if ($global:Scenario['register_throws']) { throw "Access is denied" }
    if ($global:Tasks.ContainsKey($TaskName)) { throw "exists" }
    $global:Tasks[$TaskName] = @{ State = 'Ready'; Result = 267011; Runs = 0 } }
function Start-ScheduledTask { param($TaskName, $ErrorAction)
    $t = $global:Tasks[$TaskName]; $t.Runs++
    [void]$global:Calls.Add("Start:$TaskName")
    if ($global:Scenario['never_finishes']) { $t.State = 'Running'; $t.Result = 267009 }
    else { $t.State = 'Ready'; $t.Result = $global:Scenario['results'][$t.Runs - 1] } }
function Unregister-ScheduledTask { param($TaskName, $Confirm, $ErrorAction)
    [void]$global:Calls.Add("Unregister:$TaskName"); $global:Tasks.Remove($TaskName) }

. (Join-Path $PSScriptRoot "..\..\scripts\lib\EgxScheduler.ps1")
$uv = Join-Path $PSScriptRoot "stub_uv.ps1"
$env:STUB_UV_LOG = Join-Path $Work "uv.log"

$scenarios = [ordered]@{
    success          = @{ results = @(0, 0); verify = 0 }
    task_fails       = @{ results = @(1, 0); verify = 0 }
    verify_fails     = @{ results = @(0, 0); verify = 1 }
    never_finishes   = @{ never_finishes = $true; verify = 0 }
    register_denied  = @{ register_throws = $true; verify = 0 }
    name_collision   = @{ results = @(0, 0); verify = 0; preexisting = 'EGXQuantLabSelfTest-taken' }
}
foreach ($k in $scenarios.Keys) {
    $global:Tasks = @{}; $global:Calls.Clear(); $global:Scenario = $scenarios[$k]
    $env:STUB_VERIFY_EXIT = "$($global:Scenario['verify'])"; $env:STUB_DEMO_EXIT = "0"
    $nf = { New-EgxSelfTestTaskName }
    if ($global:Scenario['preexisting']) {
        $global:Tasks[$global:Scenario['preexisting']] = @{ State = 'Ready'; Result = 0; Runs = 0; Owner = 'someone-else' }
        $n = $global:Scenario['preexisting']; $nf = [scriptblock]::Create("'$n'")
    }
    $r = Invoke-EgxSchedulerTest -Repo $Work -Work $Work -UvPath $uv -TimeoutSec 1 -PollSec 0.1 -NameFactory $nf
    [pscustomobject]@{ scenario = $k; status = $r.status; problems = @($r.problems); task_name = $r.task_name; unregistered = $r.unregistered
                       calls = @($global:Calls); remaining_tasks = @($global:Tasks.Keys) } | ConvertTo-Json -Compress -Depth 5
}
