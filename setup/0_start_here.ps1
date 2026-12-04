<#
============================================================================
 0_start_here.ps1 — Kill Mode Desktop: one-click setup + start
----------------------------------------------------------------------------
 WHAT IT DOES (plain language)
   Double-click START_HERE.bat in the KillMode folder. This script checks
   every setup step and only does the ones that aren't done yet, so it's
   safe to run as often as you like (first install, after a Windows
   reinstall, or just "make sure everything's on"):

     1. Portable Python      runtime\python            (setup\1_get_runtime)
        + the helper self-test
     2. Voice                packages + Whisper model  (setup\4_get_voice)
     3. SHADOW's voice lines theme\voice\*.wav         (tools\render_shadow_lines.py,
                                                        uses py -3.11 (with Kokoro) once)
     4. Start at login       Task Scheduler            (setup\2_install_tasks)
        - also notices if the failsafe turned autostart OFF and asks
     5. Windows theme        ASKS first                (setup\3_apply_theme)
     6. Wallpaper            builds KillMode_Wallpaper.zip, finds Lively
                             (offers its installer from installers\), opens
                             Lively + the zip and walks you through putting
                             it on both screens (one time), then asks
     7. Helper running?      starts it if not, and checks it answers

   Steps that need administrator rights (4 and 5) each show one Windows
   "allow changes?" prompt - only when that step actually has work to do.
   At the end you get a summary, also saved to logs\setup_report.txt
   (attach that file to a bug report if anything says FAILED).

 OPTIONS (add after START_HERE.bat)
   -Theme        apply the Windows theme without asking
   -NoTheme      don't ask about the Windows theme
   -Wallpaper    go through the wallpaper step again (even if done before)
   -Voice        install the voice commands (experimental, ~630 MB, off by default)
   -SkipVoice    don't install voice / render SHADOW's lines this time

 VERSION HISTORY
   v1.0  2026-12-01  Initial build (project v1.3).
   v1.5  2026-12-03  (project v3.0) Voice is opt-in: steps 2 and 3 only run with
                     -Voice (or if voice is already installed). Most people
                     never download the ~630 MB speech model.
   v1.4  2026-12-01  Step 7 restarts the helper when the running version doesn't
                     match the files (an update was unzipped but the old helper
                     kept running - the v1.4 test).
   v1.3  2026-12-01  Wallpaper step is now guided (drag the zip into Lively, pick
                     each screen) and only marked done when you confirm it - the
                     Lively command line just opened the window on a test PC.
   v1.2  2026-12-01  FIX: finds Lively wherever it's installed (D:\Lively Wallpaper,
                     install record, running process). Self-test judged by its
                     exit code (its log lines were being shown as errors).
   v1.1  2026-12-01  FIX: child steps' messages were swallowed (now run straight
                     in this window via Start-Process -NoNewWindow), the report
                     is written the same way on an early stop, and each step's
                     own log file is named in the summary.
============================================================================
#>
param([switch]$Theme, [switch]$NoTheme, [switch]$Wallpaper, [switch]$SkipVoice, [switch]$Voice)

$ErrorActionPreference = "Continue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Root      = Split-Path $PSScriptRoot -Parent
$Setup     = $PSScriptRoot
$Py        = Join-Path $Root "runtime\python\python.exe"
$Pyw       = Join-Path $Root "runtime\python\pythonw.exe"
$HelperPy  = Join-Path $Root "helper\killmode_helper.py"
$ConfigDir = Join-Path $Root "config"
$LogDir    = Join-Path $Root "logs"
$StateFile = Join-Path $ConfigDir "setup_state.json"
$FlagFile  = Join-Path $Root "AUTOSTART_OFF.txt"
$Marker    = Join-Path $Setup "backup\theme_applied.txt"
$TaskPath  = "\KillMode\"

New-Item -ItemType Directory -Force -Path $ConfigDir, $LogDir | Out-Null

# ── little helpers ──────────────────────────────────────────────────────────
function Say($msg, $color = "Gray") { Write-Host $msg -ForegroundColor $color }
function Step($n, $title) { Write-Host ""; Write-Host "[$n/7] $title" -ForegroundColor Red; Write-Host ("-" * 60) -ForegroundColor DarkRed }

$Report = New-Object System.Collections.ArrayList
function Note($step, $status, $detail) {
    [void]$Report.Add([pscustomobject]@{ Step = $step; Status = $status; Detail = $detail })
    $color = switch ($status) { "OK" { "Green" } "DONE" { "Green" } "SKIPPED" { "DarkGray" } "WARN" { "Yellow" } default { "Red" } }
    Say "  -> $status  $detail" $color
}

function Ask($question, [bool]$default) {
    $hint = if ($default) { "[Y/n]" } else { "[y/N]" }
    $a = Read-Host "  $question $hint"
    if ([string]::IsNullOrWhiteSpace($a)) { return $default }
    return $a.Trim().ToLower().StartsWith("y")
}

function Run-Child($scriptName, [string]$extra = "") {
    # Runs a setup script in this same window (its messages show here) and
    # returns its exit code. Start-Process keeps its output out of this
    # script's own output, so nothing gets swallowed or mixed into the result.
    $path = Join-Path $Setup $scriptName
    $argList = "-NoProfile -ExecutionPolicy Bypass -File `"$path`" $extra"
    try {
        $p = Start-Process powershell -ArgumentList $argList -NoNewWindow -Wait -PassThru
        return $p.ExitCode
    } catch {
        Say "  Couldn't start $scriptName : $_" "Red"
        return 98
    }
}

function Write-Report {
    $lines = @("Kill Mode setup report - $(Get-Date -Format 'yyyy-MM-dd HH:mm')", "Folder: $Root", "")
    $lines += $Report | ForEach-Object { "{0,-16} {1,-8} {2}" -f $_.Step, $_.Status, $_.Detail }
    $lines | Set-Content (Join-Path $LogDir "setup_report.txt") -Encoding UTF8
}

function Run-Elevated($scriptName, [string]$extra = "") {
    # Runs a setup script with admin rights (one UAC prompt) and waits for it.
    $path = Join-Path $Setup $scriptName
    $argList = "-NoProfile -ExecutionPolicy Bypass -File `"$path`" -Quiet $extra"
    try {
        $p = Start-Process powershell -Verb RunAs -ArgumentList $argList -Wait -PassThru
        return $p.ExitCode
    } catch {
        Say "  The admin prompt was declined or failed: $_" "Yellow"
        return 99
    }
}

function Load-State {
    if (Test-Path $StateFile) {
        try { return (Get-Content $StateFile -Raw | ConvertFrom-Json) } catch { }
    }
    return [pscustomobject]@{ wallpaper_applied = $false }
}
function Save-State($st) { try { $st | ConvertTo-Json | Set-Content $StateFile -Encoding UTF8 } catch { } }

function Get-Port {
    $f = Join-Path $ConfigDir "settings.json"
    try { $p = [int]((Get-Content $f -Raw | ConvertFrom-Json).port); if ($p -gt 0) { return $p } } catch { }
    return 47474
}

function Helper-Answers {
    try {
        $r = Invoke-RestMethod -Uri "http://127.0.0.1:$(Get-Port)/ping" -TimeoutSec 2
        return [bool]$r.ok
    } catch { return $false }
}

function Get-KMTask($name) {
    try { return Get-ScheduledTask -TaskPath $TaskPath -TaskName $name -ErrorAction Stop } catch { return $null }
}

function Find-Lively {
    # Lively can be installed anywhere (e.g. D:\Lively Wallpaper). Check the
    # usual folders, then Lively's install record, then a running Lively.
    $cands = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Lively Wallpaper\Lively.exe"),
        (Join-Path $env:ProgramFiles "Lively Wallpaper\Lively.exe"),
        "D:\Lively Wallpaper\Lively.exe"
    )
    if (${env:ProgramFiles(x86)}) { $cands += (Join-Path ${env:ProgramFiles(x86)} "Lively Wallpaper\Lively.exe") }
    foreach ($c in $cands) { if ($c -and (Test-Path $c)) { return $c } }
    $keys = @("HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*",
              "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*",
              "HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*")
    foreach ($k in $keys) {
        $entries = Get-ItemProperty $k -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like "*Lively Wallpaper*" }
        foreach ($e in $entries) {
            if ($e.InstallLocation) {
                $c = Join-Path ($e.InstallLocation.Trim('"')) "Lively.exe"
                if (Test-Path $c) { return $c }
            }
            if ($e.DisplayIcon) {
                $c = ($e.DisplayIcon -split ",")[0].Trim('"')
                if ($c -like "*Lively.exe" -and (Test-Path $c)) { return $c }
            }
        }
    }
    $p = Get-Process Lively -ErrorAction SilentlyContinue | Where-Object { $_.Path } | Select-Object -First 1
    if ($p) { return $p.Path }
    return $null
}

$state = Load-State

Clear-Host
Say "============================================================" "DarkRed"
Say "  KILL MODE DESKTOP  -  setup + start" "Red"
Say "  Folder: $Root" "Gray"
Say "  Only the steps that still need doing will run." "Gray"
Say "============================================================" "DarkRed"

# ════════════════════════════════════════════════════════════════════════════
# 1. PORTABLE PYTHON + SELF-TEST
# ════════════════════════════════════════════════════════════════════════════
Step 1 "Portable Python (runtime\python)"
$runtimeOk = $false
if (Test-Path $Py) {
    & $Py -c "import psutil, pynvml, win32api, wmi, pystray, PIL" 2>$null
    $runtimeOk = ($LASTEXITCODE -eq 0)
}
if ($runtimeOk) {
    Note "Python" "OK" "already installed"
} else {
    Say "  Not installed yet - downloading (about 11 MB + packages)..."
    $code = Run-Child "1_get_runtime.ps1"
    if ($code -eq 0 -and (Test-Path $Py)) { Note "Python" "DONE" "installed into runtime\python" }
    else {
        Note "Python" "FAILED" "exit $code - details in logs\setup_runtime.log"
        Say "`nNothing else can work without it - stopping here." "Red"
        Say "Send me logs\setup_runtime.log and logs\setup_report.txt." "Yellow"
        Write-Report
        Read-Host "`nPress Enter to close" | Out-Null
        exit 1
    }
}
Say "  Running the self-test..."
# cmd /c merges Python's log lines into normal output, so Windows PowerShell
# doesn't wrap them as red "NativeCommandError" text.
$testOut = cmd /c "`"$Py`" `"$HelperPy`" --test 2>&1" | Out-String
$testCode = $LASTEXITCODE
$testOut | Set-Content (Join-Path $LogDir "self_test.txt")
if ($testCode -eq 0) { Note "Self-test" "OK" "all checks passed" }
else {
    Say $testOut "Yellow"
    Note "Self-test" "FAILED" "details in logs\self_test.txt"
}

# ════════════════════════════════════════════════════════════════════════════
# 2. VOICE
# ════════════════════════════════════════════════════════════════════════════
Step 2 "Voice (Whisper model + packages)"
if ($SkipVoice) {
    Note "Voice" "SKIPPED" "-SkipVoice"
} else {
    $model = "small.en"
    try { $model = (Get-Content (Join-Path $ConfigDir "settings.json") -Raw | ConvertFrom-Json).voice_model } catch { }
    if (-not $model) { $model = "small.en" }
    $modelBin = Join-Path $Root "runtime\models\faster-whisper-$model\model.bin"
    & $Py -c "import faster_whisper, sounddevice, rapidfuzz, jellyfish" 2>$null
    $voicePkgs = ($LASTEXITCODE -eq 0)
    if ($voicePkgs -and (Test-Path $modelBin)) {
        Note "Voice" "OK" "Whisper $model already installed"
    } elseif (-not $Voice) {
        Note "Voice" "SKIPPED" "experimental, off by default - START_HERE.bat -Voice to install (~630 MB)"
    } else {
        Say "  Installing voice (about 150 MB of packages + the $model model, ~480 MB). This takes a while..."
        $code = Run-Child "4_get_voice.ps1" "-Model $model"
        if ($code -eq 0) { Note "Voice" "DONE" "Whisper $model installed" }
        else { Note "Voice" "WARN" "voice install failed - everything else still works (see above)" }
    }
}

# ════════════════════════════════════════════════════════════════════════════
# 3. SHADOW'S VOICE LINES
# ════════════════════════════════════════════════════════════════════════════
Step 3 "SHADOW's spoken replies (theme\voice)"
$wavs = @(Get-ChildItem (Join-Path $Root "theme\voice") -Recurse -Filter *.wav -ErrorAction SilentlyContinue)
if ($wavs.Count -gt 0) {
    Note "SHADOW lines" "OK" "$($wavs.Count) lines already recorded"
} elseif ($SkipVoice -or -not $Voice) {
    Note "SHADOW lines" "SKIPPED" "voice not installed (START_HERE.bat -Voice)"
} else {
    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    $canRender = $false
    if ($pyLauncher) {
        & py -3.11 -c "import kokoro, pedalboard" 2>$null
        $canRender = ($LASTEXITCODE -eq 0)
    }
    if ($canRender) {
        Say "  Recording SHADOW's lines with a Python 3.11 with Kokoro + pedalboard (one time, a minute or two)..."
        & py -3.11 (Join-Path $Root "tools\render_shadow_lines.py")
        $wavs = @(Get-ChildItem (Join-Path $Root "theme\voice") -Recurse -Filter *.wav -ErrorAction SilentlyContinue)
        if ($wavs.Count -gt 0) { Note "SHADOW lines" "DONE" "$($wavs.Count) lines recorded" }
        else { Note "SHADOW lines" "WARN" "render ran but made no files - see above" }
    } else {
        Note "SHADOW lines" "SKIPPED" "needs py -3.11 with Kokoro (a Python 3.11 with Kokoro + pedalboard). Voice works, just silent replies."
    }
}

# ════════════════════════════════════════════════════════════════════════════
# 4. START AT LOGIN (Task Scheduler)
# ════════════════════════════════════════════════════════════════════════════
Step 4 "Start at login (Task Scheduler)"
$autostartOff = Test-Path $FlagFile
try {
    $s = Get-Content (Join-Path $ConfigDir "settings.json") -Raw | ConvertFrom-Json
    if ($s.start_at_login -eq $false) { $autostartOff = $true }
} catch { }

$tHelper = Get-KMTask "Helper"
$tNow    = Get-KMTask "HelperNow"
$tWh     = Get-KMTask "Windhawk"
$whExe   = Join-Path $Root "apps\Windhawk\windhawk.exe"

$why = @()
if (-not $tHelper) { $why += "login task missing" }
else {
    $act = $tHelper.Actions | Select-Object -First 1
    if ($act.Execute -ne $Pyw) { $why += "login task points somewhere else (folder moved / reinstall)" }
    if ($act.Arguments -notmatch "--autostart") { $why += "login task is the old version" }
    if ($tHelper.State -eq "Disabled") { $why += "login task is disabled" }
}
if (-not $tNow) { $why += "start-now task missing" }
if ((Test-Path $whExe) -and -not $tWh) { $why += "Windhawk found but its login task is missing" }

$doTasks = $why.Count -gt 0
if ($autostartOff) {
    Say "  Autostart is currently OFF (the failsafe / emergency stop turned it off)." "Yellow"
    if (Ask "Turn Kill Mode back on at login?" $true) { $doTasks = $true }
    else {
        $doTasks = $false
        Note "Start at login" "SKIPPED" "left OFF as you chose"
    }
}
if ($doTasks) {
    if ($why.Count) { Say ("  Needed because: " + ($why -join "; ")) }
    Say "  Windows will ask for permission (admin) - click Yes."
    $code = Run-Elevated "2_install_tasks.ps1"
    if ($code -eq 0) { Note "Start at login" "DONE" "tasks installed, autostart ON, helper started" }
    else { Note "Start at login" "FAILED" "exit $code - details in logs\setup_tasks.log" }
} elseif (-not $autostartOff) {
    Note "Start at login" "OK" "tasks already installed"
}

# ════════════════════════════════════════════════════════════════════════════
# 5. WINDOWS THEME
# ════════════════════════════════════════════════════════════════════════════
Step 5 "Windows theme (colours, cursors, sounds, lock screen, icons, taskbar)"
if (Test-Path $Marker) {
    Note "Windows theme" "OK" "already applied (undo: setup\3_apply_theme.bat -Restore)"
} elseif ($NoTheme) {
    Note "Windows theme" "SKIPPED" "-NoTheme"
} else {
    $apply = $Theme
    if (-not $apply) {
        Say "  This changes Windows itself: dark mode, red accent, cursors, sounds,"
        Say "  lock-screen picture, hides desktop icons, sets the taskbar to auto-hide."
        Say "  Your current settings are saved first; -Restore puts them back."
        Say "  Recommended: N for the very first test run, Y once the base works." "Yellow"
        $apply = Ask "Apply the Windows theme now?" $false
    }
    if ($apply) {
        Say "  Windows will ask for permission (admin) - click Yes."
        $code = Run-Elevated "3_apply_theme.ps1"
        if ($code -eq 0) { Note "Windows theme" "DONE" "applied (sign out/in if colours look half-done)" }
        else { Note "Windows theme" "FAILED" "exit $code - details in logs\setup_theme.log" }
    } else {
        Note "Windows theme" "SKIPPED" "not now - run START_HERE.bat -Theme later"
    }
}

# ════════════════════════════════════════════════════════════════════════════
# 6. WALLPAPER (Lively)
# ════════════════════════════════════════════════════════════════════════════
Step 6 "Wallpaper (Lively)"
$zip = Join-Path $Root "KillMode_Wallpaper.zip"
try {
    Compress-Archive -Path (Join-Path $Root "wallpaper\*") -DestinationPath $zip -Force
    Say "  Built KillMode_Wallpaper.zip"
} catch { Say "  Couldn't build the zip: $_" "Yellow" }

$lively = Find-Lively
if (-not $lively) {
    Say "  Lively (installer version) isn't installed." "Yellow"
    $inst = Get-ChildItem (Join-Path $Root "installers") -Filter "*lively*.exe" -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($inst) {
        if (Ask "Run the Lively installer from installers\ ($($inst.Name)) now?" $true) {
            Start-Process $inst.FullName -Wait
            $lively = Find-Lively
        }
    } else {
        Say "  No Lively installer in installers\. Download the INSTALLER version (not the"
        Say "  Microsoft Store one - the Store version can't be controlled by scripts),"
        Say "  save it into installers\, then run START_HERE.bat again."
        if (Ask "Open Lively's download page now?" $true) {
            Start-Process "https://github.com/rocksdanister/lively/releases/latest"
        }
    }
}
if (-not $lively) {
    Note "Wallpaper" "WARN" "Lively not installed yet - wallpaper zip is ready"
} elseif ($state.wallpaper_applied -and -not $Wallpaper) {
    Note "Wallpaper" "OK" "set before (use START_HERE.bat -Wallpaper to go through it again)"
} else {
    # Lively's command line can't add a new wallpaper from a folder (tested on
    # a test PC: it only opened the window), so this is a guided one-time step.
    if (-not (Get-Process Lively -ErrorAction SilentlyContinue)) {
        Say "  Starting Lively..."
        Start-Process $lively
        for ($i = 0; $i -lt 30 -and -not (Get-Process Lively -ErrorAction SilentlyContinue); $i++) { Start-Sleep -Milliseconds 500 }
    } else {
        Start-Process $lively   # brings its window up
    }
    Start-Sleep -Seconds 2
    Start-Process explorer.exe -ArgumentList "/select,`"$zip`""
    Say ""
    Say "  ONE-TIME STEP (Lively remembers it after this):" "Yellow"
    Say "   1. Drag KillMode_Wallpaper.zip (the Explorer window that just opened)"
    Say "      into Lively's window. 'Kill Mode' appears in the library."
    Say "   2. Click the screen icon (top right of Lively): layout = Per screen,"
    Say "      then pick screen 1 (the 1080p) and click Kill Mode."
    Say "   3. Pick screen 2 (the Dell) and click Kill Mode again."
    Say "   4. Lively > Settings > Start with Windows = On."
    Say "  Closing Lively's window only hides it to the tray - that's normal, leave it running."
    Say ""
    if (Ask "Is Kill Mode showing on both screens now?" $true) {
        $state | Add-Member -NotePropertyName wallpaper_applied -NotePropertyValue $true -Force
        Save-State $state
        Note "Wallpaper" "DONE" "on both screens"
    } else {
        Note "Wallpaper" "WARN" "not on yet - run START_HERE.bat -Wallpaper to go through it again"
    }
}

# ════════════════════════════════════════════════════════════════════════════
# 7. HELPER RUNNING?
# ════════════════════════════════════════════════════════════════════════════
Step 7 "Helper"
# Version on disk (helper\km_config.py) vs the running helper's /ping answer.
$diskVer = ""
try {
    $m = Select-String -Path (Join-Path $Root "helper\km_config.py") -Pattern 'APP_VERSION\s*=\s*"([^"]+)"' | Select-Object -First 1
    if ($m) { $diskVer = $m.Matches[0].Groups[1].Value }
} catch { }
$runVer = ""
try { $runVer = [string](Invoke-RestMethod -Uri "http://127.0.0.1:$(Get-Port)/ping" -TimeoutSec 2).version } catch { }
if ($runVer -and $diskVer -and $runVer -ne $diskVer) {
    Say "  The running helper is v$runVer but the files are v$diskVer - restarting it (admin prompt)..." "Yellow"
    $code = Run-Elevated "restart_helper.ps1"
    if ($code -eq 0) { Note "Helper" "DONE" "restarted: v$runVer -> v$diskVer" }
    else { Note "Helper" "FAILED" "restart failed - run RESTART_HELPER.bat" }
} elseif (Helper-Answers) {
    Note "Helper" "OK" "v$runVer running and answering on port $(Get-Port)"
} else {
    Say "  Starting the helper..."
    $started = $false
    if (Get-KMTask "HelperNow") {
        schtasks /Run /TN "\KillMode\HelperNow" | Out-Null
        $started = ($LASTEXITCODE -eq 0)
    }
    if (-not $started) {
        Start-Process $Pyw -ArgumentList "`"$HelperPy`"" -WorkingDirectory $Root
        Say "  (started without admin rights - the hotkey won't work over admin apps until step 4 is done)" "Yellow"
    }
    $ok = $false
    for ($i = 0; $i -lt 20; $i++) { Start-Sleep -Milliseconds 750; if (Helper-Answers) { $ok = $true; break } }
    if ($ok) { Note "Helper" "DONE" "started and answering" }
    else { Note "Helper" "FAILED" "didn't answer - send logs\helper.log" }
}

# ════════════════════════════════════════════════════════════════════════════
# SUMMARY
# ════════════════════════════════════════════════════════════════════════════
Write-Host ""
Say "============================================================" "DarkRed"
Say "  SUMMARY" "Red"
Say "============================================================" "DarkRed"
foreach ($r in $Report) {
    $color = switch ($r.Status) { "OK" { "Green" } "DONE" { "Green" } "SKIPPED" { "DarkGray" } "WARN" { "Yellow" } default { "Red" } }
    Write-Host ("  {0,-16} {1,-8} {2}" -f $r.Step, $r.Status, $r.Detail) -ForegroundColor $color
}
Write-Report

Write-Host ""
Say "Using it:  tap Numpad 7+4 = change mode, hold 7+4 = talk." "Gray"
Say "Settings + off switch:  the SYS button bottom-left of the main screen." "Gray"
Say "Something wrong?  STOP_KILLMODE.bat turns everything off." "Gray"
Say "Report saved to logs\setup_report.txt" "DarkGray"
Read-Host "`nPress Enter to close" | Out-Null
