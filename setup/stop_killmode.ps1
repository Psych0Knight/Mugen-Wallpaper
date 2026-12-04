<#
============================================================================
 stop_killmode.ps1 — Kill Mode Desktop: the emergency off switch
----------------------------------------------------------------------------
 WHAT IT DOES (plain language)
   Run STOP_KILLMODE.bat (KillMode folder) if Kill Mode is misbehaving and
   you can't reach the HUD's SYS panel. It works even if the helper or
   Python is broken, because it only uses Windows' own tools:

     1. creates AUTOSTART_OFF.txt     -> the helper refuses to start at login
     2. settings.json start_at_login = false
     3. disables the \KillMode\Helper and \KillMode\Windhawk login tasks
     4. stops the helper
     5. closes the Lively wallpaper on every screen (if Lively is running)
     6. stops Windhawk and restarts Explorer, so the normal taskbar returns
        (open File Explorer windows close - nothing else does)
     7. shows the taskbar again (the helper normally does this when it stops)

   Nothing is deleted or uninstalled. Your theme, settings, apps and the
   Windows look stay as they are. To turn everything back on: START_HERE.bat
   (it notices autostart is off and asks).

 OPTIONS
   -KeepWindhawk   leave Windhawk running and its login task on
   -Quiet          no "Press Enter" at the end

   Asks for administrator rights once (the helper runs as admin, so stopping
   it and changing its task needs admin too).

 VERSION HISTORY
   v1.0  2026-12-01  Initial build (project v1.3).
   v1.1  2026-12-01  Finds Lively wherever it's installed (e.g. D:\Lively Wallpaper).
   v1.2  2026-12-02  Step 7: shows the taskbar again (taskbar lock, project v1.9).
============================================================================
#>
param([switch]$KeepWindhawk, [switch]$Quiet)

$ErrorActionPreference = "Continue"
$Root = Split-Path $PSScriptRoot -Parent

# ── Re-launch as administrator if needed ────────────────────────────────────
$me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    $argList = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    if ($KeepWindhawk) { $argList += " -KeepWindhawk" }
    if ($Quiet) { $argList += " -Quiet" }
    try {
        $p = Start-Process powershell -Verb RunAs -ArgumentList $argList -PassThru -Wait
        exit $p.ExitCode
    } catch {
        Write-Host "Admin permission was declined - doing what's possible without it." -ForegroundColor Yellow
    }
}

function Say($msg, $color = "Gray") { Write-Host $msg -ForegroundColor $color }
$Admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)

Say "============================================================" "DarkRed"
Say "  KILL MODE - EMERGENCY STOP" "Red"
Say "============================================================" "DarkRed"

# 1. The switch file
$flag = Join-Path $Root "AUTOSTART_OFF.txt"
@"
Kill Mode autostart is OFF.

While this file exists, Kill Mode will NOT start when you sign in to Windows.
Starting it by hand (start_helper.bat) still works.

To turn autostart back on, do any ONE of these:
  - HUD: SYS button -> START AT LOGIN -> ON
  - run START_HERE.bat and answer Y when it asks
  - delete this file and run setup\2_install_tasks.bat
"@ | Set-Content -Path $flag -Encoding UTF8
Say "[1] AUTOSTART_OFF.txt created - Kill Mode won't start at login." "Green"

# 2. The setting
$settings = Join-Path $Root "config\settings.json"
if (Test-Path $settings) {
    try {
        $j = Get-Content $settings -Raw | ConvertFrom-Json
        $j | Add-Member -NotePropertyName start_at_login -NotePropertyValue $false -Force
        $j | ConvertTo-Json -Depth 6 | Set-Content $settings -Encoding UTF8
        Say "[2] settings.json: start_at_login = false" "Green"
    } catch {
        Say "[2] settings.json couldn't be edited ($_) - the switch file covers it." "Yellow"
    }
} else {
    Say "[2] no settings.json yet - nothing to change." "DarkGray"
}

# 3. Login tasks
$names = @("Helper")
if (-not $KeepWindhawk) { $names += "Windhawk" }
foreach ($n in $names) {
    $t = $null
    try { $t = Get-ScheduledTask -TaskPath "\KillMode\" -TaskName $n -ErrorAction Stop } catch { }
    if ($null -eq $t) { Say "[3] task \KillMode\$n not installed - fine." "DarkGray"; continue }
    try {
        Disable-ScheduledTask -TaskPath "\KillMode\" -TaskName $n -ErrorAction Stop | Out-Null
        Say "[3] task \KillMode\$n disabled." "Green"
    } catch {
        Say "[3] couldn't disable \KillMode\$n ($_) - needs admin. The switch file still stops the helper." "Yellow"
    }
}

# 4. The helper
$runtime = Join-Path $Root "runtime"
$procs = @(Get-Process python, pythonw -ErrorAction SilentlyContinue | Where-Object {
    $_.Path -and $_.Path.StartsWith($runtime, [StringComparison]::OrdinalIgnoreCase) })
if ($procs.Count -eq 0) {
    Say "[4] helper wasn't running." "DarkGray"
} else {
    foreach ($p in $procs) {
        try { Stop-Process -Id $p.Id -Force -ErrorAction Stop; Say "[4] stopped helper (pid $($p.Id))." "Green" }
        catch { Say "[4] couldn't stop pid $($p.Id) ($_) - use Task Manager (pythonw.exe)." "Yellow" }
    }
}

# 5. Lively wallpaper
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
$lively = Find-Lively
if ($lively -and (Get-Process Lively -ErrorAction SilentlyContinue)) {
    & $lively closewp --monitor -1
    Start-Sleep -Seconds 2
    Say "[5] Lively: wallpaper closed on every screen (Lively itself is still in the tray)." "Green"
} elseif ($lively) {
    Say "[5] Lively isn't running - nothing to close." "DarkGray"
} else {
    Say "[5] Lively (installer version) not found - if a wallpaper is still showing, close it from Lively." "Yellow"
}

# 6. Windhawk + Explorer
if ($KeepWindhawk) {
    Say "[6] Windhawk left running (-KeepWindhawk)." "DarkGray"
} elseif (Get-Process windhawk -ErrorAction SilentlyContinue) {
    Get-Process windhawk -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 1
    Say "[6] Windhawk stopped. Restarting Explorer so the normal taskbar comes back..." "Green"
    Get-Process explorer -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    $back = $false
    for ($i = 0; $i -lt 10; $i++) {
        Start-Sleep -Milliseconds 500
        if (Get-Process explorer -ErrorAction SilentlyContinue) { $back = $true; break }
    }
    if (-not $back) { Start-Process explorer.exe }
    Say "    Explorer restarted." "Green"
} else {
    Say "[6] Windhawk wasn't running." "DarkGray"
}

# 7. Taskbar: show it again (in case the helper was stopped hard and left it hidden)
try {
    Add-Type -Namespace KM -Name Win -MemberDefinition @"
[DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr FindWindowW(string c, string w);
[DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr FindWindowExW(IntPtr p, IntPtr a, string c, string w);
[DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int n);
"@ -ErrorAction Stop
    $shown = 0
    $h = [KM.Win]::FindWindowW("Shell_TrayWnd", $null)
    if ($h -ne [IntPtr]::Zero) { [void][KM.Win]::ShowWindow($h, 8); $shown++ }
    $h = [IntPtr]::Zero
    for ($i = 0; $i -lt 16; $i++) {
        $h = [KM.Win]::FindWindowExW([IntPtr]::Zero, $h, "Shell_SecondaryTrayWnd", $null)
        if ($h -eq [IntPtr]::Zero) { break }
        [void][KM.Win]::ShowWindow($h, 8); $shown++
    }
    Say "[7] Taskbar shown on $shown screen(s)." "Green"
} catch {
    Say "[7] Couldn't show the taskbar directly ($_) - signing out and in brings it back." "Yellow"
}

Say "`nKill Mode is off. Next login will be a normal desktop (your Windows look stays)." "Green"
Say "Bring it back:  START_HERE.bat   |   Undo the Windows look:  setup\3_apply_theme.bat -Restore" "Gray"
if (-not $Admin) { Say "(Ran without admin rights - some steps may say they couldn't finish.)" "Yellow" }
if (-not $Quiet) { Read-Host "`nPress Enter to close" | Out-Null }
exit 0
