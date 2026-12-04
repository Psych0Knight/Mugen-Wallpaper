<#
============================================================================
 restart_helper.ps1 — Kill Mode Desktop: restart the helper from outside
----------------------------------------------------------------------------
 WHAT IT DOES (plain language)
   Run RESTART_HELPER.bat (KillMode folder) after unzipping an update, or
   whenever the helper seems stuck. It:
     1. stops the running helper (it runs with admin rights, so this asks
        for admin permission once),
     2. starts it again through the \KillMode\HelperNow task (admin rights,
        no further prompts) - or directly if that task isn't installed,
     3. waits until the new helper answers and shows its version.
   Works even when the wallpaper can't reach the helper and the tray is
   hidden. Doesn't touch autostart, settings or anything else.

 OPTIONS
   -Quiet   no "Press Enter" at the end (used by START_HERE.bat)

 VERSION HISTORY
   v1.0  2026-12-01  Initial build (project v1.5).
============================================================================
#>
param([switch]$Quiet)

$ErrorActionPreference = "Continue"
$Root = Split-Path $PSScriptRoot -Parent

$me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    $argList = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    if ($Quiet) { $argList += " -Quiet" }
    try {
        $p = Start-Process powershell -Verb RunAs -ArgumentList $argList -PassThru -Wait
        exit $p.ExitCode
    } catch {
        Write-Host "Admin permission was declined - can't stop the running helper without it." -ForegroundColor Yellow
        if (-not $Quiet) { Read-Host "Press Enter to close" | Out-Null }
        exit 1
    }
}

function Say($msg, $color = "Gray") { Write-Host $msg -ForegroundColor $color }

function Get-Port {
    try { $p = [int]((Get-Content (Join-Path $Root "config\settings.json") -Raw | ConvertFrom-Json).port); if ($p -gt 0) { return $p } } catch { }
    return 47474
}
function Ping-Helper {
    try { return Invoke-RestMethod -Uri "http://127.0.0.1:$(Get-Port)/ping" -TimeoutSec 2 } catch { return $null }
}

Say "Kill Mode - restarting the helper" "Red"

# 1. Stop it
$runtime = Join-Path $Root "runtime"
$procs = @(Get-Process python, pythonw -ErrorAction SilentlyContinue | Where-Object {
    $_.Path -and $_.Path.StartsWith($runtime, [StringComparison]::OrdinalIgnoreCase) })
foreach ($p in $procs) {
    try { Stop-Process -Id $p.Id -Force -ErrorAction Stop; Say "  stopped pid $($p.Id)" "Green" }
    catch { Say "  couldn't stop pid $($p.Id): $_" "Yellow" }
}
if ($procs.Count -eq 0) { Say "  (it wasn't running)" "DarkGray" }
try { schtasks /End /TN "\KillMode\HelperNow" 2>$null | Out-Null } catch { }
try { schtasks /End /TN "\KillMode\Helper" 2>$null | Out-Null } catch { }
Start-Sleep -Seconds 1

# 2. Start it
$started = $false
$task = $null
try { $task = Get-ScheduledTask -TaskPath "\KillMode\" -TaskName "HelperNow" -ErrorAction Stop } catch { }
if ($task) {
    try { Start-ScheduledTask -TaskPath "\KillMode\" -TaskName "HelperNow"; $started = $true } catch { }
}
if (-not $started) {
    $pyw = Join-Path $Root "runtime\python\pythonw.exe"
    if (Test-Path $pyw) {
        Start-Process $pyw -ArgumentList "`"$(Join-Path $Root 'helper\killmode_helper.py')`"" -WorkingDirectory $Root
        $started = $true
    } else {
        Say "  Portable Python missing - run START_HERE.bat." "Red"
    }
}

# 3. Wait for it
$ok = $null
for ($i = 0; $i -lt 24 -and $started; $i++) {
    Start-Sleep -Milliseconds 500
    $ok = Ping-Helper
    if ($ok) { break }
}
if ($ok) {
    Say "`nHelper v$($ok.version) is running." "Green"
    $code = 0
} else {
    Say "`nThe helper didn't answer - send logs\helper.log." "Red"
    $code = 1
}
if (-not $Quiet) { Read-Host "`nPress Enter to close" | Out-Null }
exit $code
