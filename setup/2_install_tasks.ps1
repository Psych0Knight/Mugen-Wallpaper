<#
============================================================================
 2_install_tasks.ps1 — Kill Mode Desktop: start everything at login
----------------------------------------------------------------------------
 WHAT IT DOES (plain language)
   Creates Task Scheduler entries (folder "\KillMode\"):
     \KillMode\Helper     - at login: the helper, WITH administrator rights,
                            so the Numpad 7+4 hotkey still works while an
                            admin game or app has focus. No UAC prompt at login.
                            It runs with --autostart, so if you've turned
                            autostart off (HUD SYS panel, tray, or
                            STOP_KILLMODE.bat) the helper quits straight away.
                            (Apps it launches still open as normal, non-admin.)
     \KillMode\HelperNow  - no schedule: start_helper.bat uses it to start the
                            helper with admin rights any time, no UAC prompt.
     \KillMode\Windhawk   - at login: portable Windhawk from apps\Windhawk,
                            if it's there.
   Then it turns start-at-login ON (removes AUTOSTART_OFF.txt) and starts
   the helper now.

   Run it again after a Windows reinstall - it's the "hook everything back up"
   step (START_HERE.bat runs it for you when it's needed).
   Use -Remove to delete the tasks.

   Asks for administrator rights once (needed to create admin-level tasks).
   A log of each run goes to logs\setup_tasks.log.

 OPTIONS
   -Remove   delete all three tasks
   -Quiet    no "Press Enter" at the end (used by START_HERE.bat)

 VERSION HISTORY
   v1.0  2026-12-01  Initial build.
   v1.1  2026-12-01  --autostart on the login task (failsafe), the HelperNow
                     task, start-at-login switched on, -Quiet, log file,
                     error trap.
   v1.2  2026-12-01  FIX: HelperNow failed with "Delay:PT-1S". The "no schedule"
                     value -1 arrived as text, and text comparison made "-1"
                     count as >= 0. Now a typed -OnDemand switch instead.
                     Python's messages no longer risk tripping the error trap.
============================================================================
#>
param([switch]$Remove, [switch]$Quiet)

$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent

# ── Re-launch as administrator if needed ────────────────────────────────────
$me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    $argList = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    if ($Remove) { $argList += " -Remove" }
    if ($Quiet) { $argList += " -Quiet" }
    $p = Start-Process powershell -Verb RunAs -ArgumentList $argList -PassThru -Wait
    exit $p.ExitCode
}

function Say($msg, $color = "Gray") { Write-Host $msg -ForegroundColor $color }
function Pause-End { if (-not $Quiet) { Read-Host "`nPress Enter to close" | Out-Null } }

$LogDir = Join-Path $Root "logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
try { Start-Transcript -Path (Join-Path $LogDir "setup_tasks.log") -Force | Out-Null } catch { }

trap {
    Say "`nERROR: $_" "Red"
    try { Stop-Transcript | Out-Null } catch { }
    Pause-End
    exit 1
}

$TaskPath = "\KillMode\"
$User = "$env:USERDOMAIN\$env:USERNAME"
$TaskNames = @("Helper", "HelperNow", "Windhawk")

if ($Remove) {
    foreach ($n in $TaskNames) {
        if (Get-ScheduledTask -TaskPath $TaskPath -TaskName $n -ErrorAction SilentlyContinue) {
            Unregister-ScheduledTask -TaskPath $TaskPath -TaskName $n -Confirm:$false
            Say "Removed $TaskPath$n" "Yellow"
        }
    }
    Say "`nDone. Kill Mode will no longer start at login." "Green"
    try { Stop-Transcript | Out-Null } catch { }
    Pause-End
    exit 0
}

$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -StartWhenAvailable
$principal = New-ScheduledTaskPrincipal -UserId $User -LogonType Interactive -RunLevel Highest

function Register-KM {
    param(
        [string]$Name,
        [string]$Exe,
        [string]$Arguments,
        [string]$WorkDir,
        [int]$DelaySeconds = 0,
        [switch]$OnDemand
    )
    $action = New-ScheduledTaskAction -Execute $Exe -Argument $Arguments -WorkingDirectory $WorkDir
    if (-not $OnDemand) {
        $trigger = New-ScheduledTaskTrigger -AtLogOn -User $User
        $trigger.Delay = "PT${delaySeconds}S"
        Register-ScheduledTask -TaskPath $TaskPath -TaskName $name -Action $action -Trigger $trigger `
            -Principal $principal -Settings $settings -Force | Out-Null
        Say "Registered $TaskPath$name (at login, after $delaySeconds s)" "Green"
    } else {
        # No trigger: only runs when asked (start_helper.bat).
        Register-ScheduledTask -TaskPath $TaskPath -TaskName $name -Action $action `
            -Principal $principal -Settings $settings -Force | Out-Null
        Say "Registered $TaskPath$name (on demand)" "Green"
    }
}

# ── Helper ──────────────────────────────────────────────────────────────────
$pyw = Join-Path $Root "runtime\python\pythonw.exe"
$py  = Join-Path $Root "runtime\python\python.exe"
$script = Join-Path $Root "helper\killmode_helper.py"
if (-not (Test-Path $pyw)) {
    Say "Portable Python not found at $pyw - run setup\1_get_runtime.bat first (or START_HERE.bat)." "Red"
    try { Stop-Transcript | Out-Null } catch { }
    Pause-End
    exit 1
}
Register-KM -Name "Helper"    -Exe $pyw -Arguments "`"$script`" --autostart" -WorkDir $Root -DelaySeconds 8
Register-KM -Name "HelperNow" -Exe $pyw -Arguments "`"$script`""             -WorkDir $Root -OnDemand

# ── Windhawk (portable) ─────────────────────────────────────────────────────
$wh = Join-Path $Root "apps\Windhawk\windhawk.exe"
if (Test-Path $wh) {
    Register-KM -Name "Windhawk" -Exe $wh -Arguments "-tray-only" -WorkDir (Split-Path $wh -Parent) -DelaySeconds 5
} else {
    Say "Windhawk portable not found at $wh - skipped (see theme\windhawk\README.md)." "Yellow"
}

# ── Start-at-login ON (clears the failsafe switch) ──────────────────────────
# cmd /c merges Python's log lines into normal output, so Windows PowerShell
# doesn't mistake them for errors.
$ErrorActionPreference = "Continue"
cmd /c "`"$py`" `"$script`" --autostart-on 2>&1" | ForEach-Object { Say "  $_" }
$autoCode = $LASTEXITCODE
$ErrorActionPreference = "Stop"
if ($autoCode -ne 0) { Say "  (start-at-login setting reported a problem - see logs\helper.log)" "Yellow" }

# ── Start the helper right now ──────────────────────────────────────────────
Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $pyw } |
    Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 800
Start-ScheduledTask -TaskPath $TaskPath -TaskName "HelperNow"
Say "`nHelper started (red eye in the tray, HELPER ONLINE on the wallpaper)." "Green"
try { Stop-Transcript | Out-Null } catch { }
Pause-End
exit 0
