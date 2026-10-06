# Test double for scripts/lib/EgxScheduler.ps1 in pilot tests: dot-sources the REAL library (so the real ownership-record and
# cleanup logic runs), then overrides the ScheduledTasks cmdlets and the process helpers with stubs backed by a JSON state file
# ($env:STUB_SCHED_STATE): { "tasks": { "<name>": { "State": "Running", "Description": "...", "IgnoreStop": false } },
#                           "procs": [ { "pid": 4001, "name": "python.exe", "command_line": "...", "unkillable": false } ],
#                           "calls": [ ... ] }
. (Join-Path $PSScriptRoot "..\..\scripts\lib\EgxScheduler.ps1")

function Get-StubState {
    if (-not $env:STUB_SCHED_STATE -or -not (Test-Path -LiteralPath $env:STUB_SCHED_STATE)) { return @{ tasks = @{}; procs = @(); calls = @() } }
    $o = Get-Content -LiteralPath $env:STUB_SCHED_STATE -Raw | ConvertFrom-Json
    $tasks = @{}; foreach ($p in $o.tasks.PSObject.Properties) { $tasks[$p.Name] = @{ State = "$($p.Value.State)"; Description = "$($p.Value.Description)"; IgnoreStop = [bool]$p.Value.IgnoreStop } }
    $procs = @(); foreach ($p in @($o.procs)) { if ($p) { $procs += @{ pid = [int]$p.pid; name = "$($p.name)"; command_line = "$($p.command_line)"; unkillable = [bool]$p.unkillable } } }
    return @{ tasks = $tasks; procs = $procs; calls = @($o.calls) } }
function Set-StubState { param($S, [string]$Call)
    $S.calls = @($S.calls) + $Call
    if ($env:STUB_SCHED_STATE) { ConvertTo-Json -InputObject $S -Depth 6 | Set-Content -LiteralPath $env:STUB_SCHED_STATE -Encoding UTF8 } }

function Get-ScheduledTask { param([string]$TaskName, $ErrorAction)
    $s = Get-StubState
    if ($s.tasks.ContainsKey($TaskName)) { $t = $s.tasks[$TaskName]; return [pscustomobject]@{ TaskName = $TaskName; State = $t.State; Description = $t.Description } }
    if ($ErrorAction -eq 'Stop') { throw "task not found: $TaskName" }
    return $null }
function Stop-ScheduledTask { param([string]$TaskName, $ErrorAction)
    $s = Get-StubState
    if ($s.tasks.ContainsKey($TaskName) -and -not $s.tasks[$TaskName].IgnoreStop) { $s.tasks[$TaskName].State = 'Ready' }
    Set-StubState $s "Stop:$TaskName" }
function Unregister-ScheduledTask { param([string]$TaskName, $Confirm, $ErrorAction)
    $s = Get-StubState; [void]$s.tasks.Remove($TaskName); Set-StubState $s "Unregister:$TaskName" }
function Get-EgxMarkedProcesses { param([string]$Marker)
    if (-not $Marker) { return @() }
    return @((Get-StubState).procs | Where-Object { $_['command_line'] -like "*$Marker*" }) }
function Stop-EgxMarkedProcess { param([int]$Id)
    $s = Get-StubState
    $p = @($s.procs | Where-Object { $_['pid'] -eq $Id })
    if ($p.Count -and $p[0]['unkillable']) { Set-StubState $s "KillDenied:$Id"; throw "Access is denied" }
    $s.procs = @($s.procs | Where-Object { $_['pid'] -ne $Id }); Set-StubState $s "Kill:$Id" }
