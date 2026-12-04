<#
============================================================================
 3_apply_theme.ps1 — Kill Mode Desktop: the Windows side of the theme
----------------------------------------------------------------------------
 WHAT IT DOES (plain language)
   Sets Windows itself to the Kill Mode look, using files that stay in your
   KillMode folder on D: (nothing is copied to C:):
     - dark mode, blood-red accent colour (also on window title bars), transparency off
     - the red/black cursor set            (theme\cursors)
     - the sci-fi system sounds            (theme\sounds\windows)
     - desktop picture (shows if Lively isn't running) + lock screen and
       sign-in picture                     (theme\images)
     - hides desktop icons, sets the taskbar to auto-hide
     - writes the Windhawk Start-menu settings with your real folder path
       filled in                           (theme\windhawk\ready\)
   Before changing anything it SAVES your current settings to
   setup\backup\. Run with -Restore to put them all back.

   Run it again after a Windows reinstall (or if you move the folder to
   another drive letter) - it's safe to run as many times as you like.

 OPTIONS
   -Restore        put back the settings saved by the first run
   -NoCursors -NoSounds -NoLockScreen -KeepIcons -KeepTaskbar
                   skip that part
   -Quiet          no "Press Enter" at the end (used by START_HERE.bat)
   Asks for administrator rights once (the lock screen setting needs them).
   A full log of each run goes to logs\setup_theme.log.

 VERSION HISTORY
   v1.0  2026-12-01  Initial build.
   v1.1  2026-12-01  -Quiet, log file, error trap, and setup\backup\theme_applied.txt
                     (tells START_HERE.bat whether the theme is currently on).
============================================================================
#>
param(
    [switch]$Restore,
    [switch]$NoCursors,
    [switch]$NoSounds,
    [switch]$NoLockScreen,
    [switch]$KeepIcons,
    [switch]$KeepTaskbar,
    [switch]$Quiet
)

$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent

# ── Re-launch as administrator if needed (same user, so HKCU is still yours) ─
$me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    $argList = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    foreach ($p in $PSBoundParameters.Keys) { $argList += " -$p" }
    $p = Start-Process powershell -Verb RunAs -ArgumentList $argList -PassThru -Wait
    exit $p.ExitCode
}

function Say($msg, $color = "Gray") { Write-Host $msg -ForegroundColor $color }
function Pause-End { if (-not $Quiet) { Read-Host "Press Enter to close" | Out-Null } }

$LogDir = Join-Path $Root "logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
try { Start-Transcript -Path (Join-Path $LogDir "setup_theme.log") -Force | Out-Null } catch { }

# Any unexpected error: say so, keep the window open (unless -Quiet), exit 1.
trap {
    Say "`nERROR: $_" "Red"
    Say "Nothing is half-broken: run it again, or 3_apply_theme.bat -Restore to go back." "Yellow"
    try { Stop-Transcript | Out-Null } catch { }
    Pause-End
    exit 1
}

# Windows API calls for "apply now" (cursors, wallpaper) + broadcasting changes.
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class KMWin {
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    public static extern bool SystemParametersInfo(uint action, uint param, string vparam, uint winIni);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    public static extern IntPtr SendMessageTimeout(IntPtr hWnd, uint Msg, UIntPtr wParam, string lParam,
        uint fuFlags, uint uTimeout, out UIntPtr lpdwResult);
}
"@

$BackupDir = Join-Path $PSScriptRoot "backup"
$BackupFile = Join-Path $BackupDir "windows_theme_backup.json"
$AppliedMarker = Join-Path $BackupDir "theme_applied.txt"

# Every registry value this script touches: path, name, type.
$Values = New-Object System.Collections.ArrayList
function Track($path, $name, $type) { [void]$Values.Add([pscustomobject]@{ Path = $path; Name = $name; Type = $type }) }

$PERS   = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
$ACCENT = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Accent"
$DWM    = "HKCU:\Software\Microsoft\Windows\DWM"
$DESK   = "HKCU:\Control Panel\Desktop"
$CURS   = "HKCU:\Control Panel\Cursors"
$ADV    = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
$STUCK  = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StuckRects3"
$CDM    = "HKCU:\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager"
$CSP    = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\PersonalizationCSP"
$SND    = "HKCU:\AppEvents\Schemes\Apps\.Default"

$CursorMap = [ordered]@{
    Arrow = "km_arrow.cur"; Help = "km_help.cur"; AppStarting = "km_working.ani"; Wait = "km_busy.ani";   # v2.7: animated (blades spin)
    Crosshair = "km_precision.cur"; IBeam = "km_text.cur"; NWPen = "km_handwriting.cur"; No = "km_unavailable.cur";
    SizeNS = "km_size_ns.cur"; SizeWE = "km_size_we.cur"; SizeNWSE = "km_size_nwse.cur"; SizeNESW = "km_size_nesw.cur";
    SizeAll = "km_move.cur"; UpArrow = "km_alternate.cur"; Hand = "km_link.cur"; Pin = "km_location.cur"; Person = "km_person.cur"
}
$SoundMap = [ordered]@{
    ".Default" = "km_default.wav"; "SystemAsterisk" = "km_asterisk.wav"; "SystemExclamation" = "km_exclamation.wav";
    "SystemHand" = "km_critical.wav"; "SystemNotification" = "km_notify.wav"; "Notification.Default" = "km_notify.wav";
    "Notification.Reminder" = "km_reminder.wav"; "DeviceConnect" = "km_device_in.wav"; "DeviceDisconnect" = "km_device_out.wav";
    "DeviceFail" = "km_device_fail.wav"; "WindowsUAC" = "km_uac.wav"
}

Track $PERS "AppsUseLightTheme" DWord; Track $PERS "SystemUsesLightTheme" DWord; Track $PERS "EnableTransparency" DWord
Track $PERS "ColorPrevalence" DWord
Track $ACCENT "AccentColorMenu" DWord; Track $ACCENT "StartColorMenu" DWord; Track $ACCENT "AccentPalette" Binary
Track $DWM "AccentColor" DWord; Track $DWM "ColorizationColor" DWord; Track $DWM "ColorizationAfterglow" DWord
Track $DWM "ColorPrevalence" DWord; Track $DWM "AccentColorInactive" DWord
Track $DESK "AutoColorization" String; Track $DESK "WallPaper" String; Track $DESK "WallpaperStyle" String; Track $DESK "TileWallpaper" String
if (-not $NoCursors) { Track $CURS "(default)" String; foreach ($k in $CursorMap.Keys) { Track $CURS $k ExpandString } }
if (-not $NoSounds)  { foreach ($k in $SoundMap.Keys) { Track "$SND\$k\.Current" "(default)" String } }
if (-not $KeepIcons) { Track $ADV "HideIcons" DWord }
if (-not $KeepTaskbar) { Track $STUCK "Settings" Binary }
if (-not $NoLockScreen) {
    Track $CSP "LockScreenImagePath" String; Track $CSP "LockScreenImageUrl" String; Track $CSP "LockScreenImageStatus" DWord
    Track $CDM "RotatingLockScreenEnabled" DWord; Track $CDM "RotatingLockScreenOverlayEnabled" DWord
    Track $CDM "SubscribedContent-338387Enabled" DWord
}

function U32($hex) { [BitConverter]::ToInt32([BitConverter]::GetBytes([uint32]$hex), 0) }

function Get-Val($path, $name) {
    if (-not (Test-Path $path)) { return $null }
    $item = Get-Item -Path $path
    if ($name -eq "(default)") { return $item.GetValue("") }
    if ($item.GetValueNames() -notcontains $name) { return $null }
    return $item.GetValue($name, $null, "DoNotExpandEnvironmentNames")
}

function Set-Val($path, $name, $type, $value) {
    if (-not (Test-Path $path)) { New-Item -Path $path -Force | Out-Null }
    if ($name -eq "(default)") { Set-Item -Path $path -Value $value; return }
    New-ItemProperty -Path $path -Name $name -PropertyType $type -Value $value -Force | Out-Null
}

function Remove-Val($path, $name) {
    if (-not (Test-Path $path)) { return }
    if ($name -eq "(default)") { Set-Item -Path $path -Value ""; return }
    Remove-ItemProperty -Path $path -Name $name -ErrorAction SilentlyContinue
}

function Apply-Now {
    # Cursors, wallpaper, colours: tell Windows to reload.
    [void][KMWin]::SystemParametersInfo(0x57, 0, $null, 0x03)                 # SPI_SETCURSORS
    $wp = Get-Val $DESK "WallPaper"
    if ($wp) { [void][KMWin]::SystemParametersInfo(0x14, 0, $wp, 0x03) }      # SPI_SETDESKWALLPAPER
    $r = [UIntPtr]::Zero
    [void][KMWin]::SendMessageTimeout([IntPtr]0xffff, 0x1A, [UIntPtr]::Zero, "ImmersiveColorSet", 2, 3000, [ref]$r)
    [void][KMWin]::SendMessageTimeout([IntPtr]0xffff, 0x1A, [UIntPtr]::Zero, "WindowsThemeElement", 2, 3000, [ref]$r)
}

function Restart-Explorer {
    Say "Restarting Explorer so the taskbar/icon changes show..." "DarkGray"
    Get-Process explorer -ErrorAction SilentlyContinue | Stop-Process -Force
    Start-Sleep -Seconds 2
    if (-not (Get-Process explorer -ErrorAction SilentlyContinue)) { Start-Process explorer.exe }
}

# ══════════════════════════════════════════════════════════════════════════
# RESTORE
# ══════════════════════════════════════════════════════════════════════════
if ($Restore) {
    if (-not (Test-Path $BackupFile)) {
        Say "No backup found at $BackupFile - nothing to restore." "Yellow"
        try { Stop-Transcript | Out-Null } catch { }
        Pause-End; exit 1
    }
    $saved = Get-Content $BackupFile -Raw | ConvertFrom-Json
    foreach ($v in $saved) {
        try {
            if ($null -eq $v.Value) { Remove-Val $v.Path $v.Name }
            elseif ($v.Type -eq "Binary") { Set-Val $v.Path $v.Name Binary ([Convert]::FromBase64String($v.Value)) }
            elseif ($v.Type -eq "DWord") { Set-Val $v.Path $v.Name DWord ([int]$v.Value) }
            else { Set-Val $v.Path $v.Name $v.Type ([string]$v.Value) }
        } catch { Say "  could not restore $($v.Path)\$($v.Name): $_" "Yellow" }
    }
    Apply-Now
    Restart-Explorer
    if (Test-Path $AppliedMarker) { Remove-Item $AppliedMarker -Force }
    Say "`nPrevious Windows look restored. (Sign out and back in if colours look stuck.)" "Green"
    try { Stop-Transcript | Out-Null } catch { }
    Pause-End; exit 0
}

# ══════════════════════════════════════════════════════════════════════════
# BACKUP (first run only - later runs keep your ORIGINAL settings)
# ══════════════════════════════════════════════════════════════════════════
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
if (-not (Test-Path $BackupFile)) {
    $out = foreach ($v in $Values) {
        $val = Get-Val $v.Path $v.Name
        if ($val -is [byte[]]) { $val = [Convert]::ToBase64String($val) }
        [pscustomobject]@{ Path = $v.Path; Name = $v.Name; Type = $v.Type; Value = $val }
    }
    $out | ConvertTo-Json -Depth 3 | Set-Content -Path $BackupFile -Encoding UTF8
    Say "Saved your current settings to setup\backup\ (use -Restore to undo)." "Green"
} else {
    Say "Backup already exists - keeping your original settings in it." "DarkGray"
}

# ══════════════════════════════════════════════════════════════════════════
# APPLY
# ══════════════════════════════════════════════════════════════════════════
Say "`nApplying Kill Mode to Windows..." "Red"

# Dark mode + blood-red accent (#A30000). Windows stores colours as ABGR.
# v2.1 (feedback: "dark mode with blood red accents"): transparency effects OFF, so
# Settings, Explorer and menus are solid black instead of see-through tinted by the red
# wallpaper; every palette shade is a deep red, because dark mode uses the LIGHTER shades
# for highlights and those were the bright reds.
Set-Val $PERS "AppsUseLightTheme" DWord 0
Set-Val $PERS "SystemUsesLightTheme" DWord 0
Set-Val $PERS "EnableTransparency" DWord 0
Set-Val $PERS "ColorPrevalence" DWord 0          # keep Start/taskbar black (Windhawk styles them)
Set-Val $DESK "AutoColorization" String "0"
$palette = [byte[]](0xC0,0x10,0x10,0x00, 0xB4,0x08,0x08,0x00, 0xAC,0x04,0x04,0x00, 0xA3,0x00,0x00,0x00,
                    0x80,0x00,0x00,0x00, 0x5C,0x00,0x00,0x00, 0x3A,0x00,0x00,0x00, 0x1A,0x00,0x00,0x00)
Set-Val $ACCENT "AccentPalette" Binary $palette
Set-Val $ACCENT "AccentColorMenu" DWord (U32 "0xFF0000A3")
Set-Val $ACCENT "StartColorMenu" DWord (U32 "0xFF000080")
Set-Val $DWM "AccentColor" DWord (U32 "0xFF0000A3")
Set-Val $DWM "ColorizationColor" DWord (U32 "0xC4A30000")
Set-Val $DWM "ColorizationAfterglow" DWord (U32 "0xC4A30000")
Set-Val $DWM "ColorPrevalence" DWord 1           # blood-red accent on title bars and window borders
Set-Val $DWM "AccentColorInactive" DWord (U32 "0xFF101010")
Say "  dark mode + blood-red accent, transparency off" "Gray"

# Desktop picture (fallback behind Lively).
$wall = Join-Path $Root "theme\images\desktop_main.png"
if (Test-Path $wall) {
    Set-Val $DESK "WallPaper" String $wall
    Set-Val $DESK "WallpaperStyle" String "10"      # fill
    Set-Val $DESK "TileWallpaper" String "0"
    Say "  desktop picture" "Gray"
}

# Cursors
if (-not $NoCursors) {
    Set-Val $CURS "(default)" String "Kill Mode"
    foreach ($k in $CursorMap.Keys) {
        $f = Join-Path $Root ("theme\cursors\" + $CursorMap[$k])
        if (Test-Path $f) { Set-Val $CURS $k ExpandString $f }
    }
    $schemes = "$CURS\Schemes"
    if (-not (Test-Path $schemes)) { New-Item -Path $schemes -Force | Out-Null }
    $order = "Arrow","Help","AppStarting","Wait","Crosshair","IBeam","NWPen","No","SizeNS","SizeWE","SizeNWSE","SizeNESW","SizeAll","UpArrow","Hand","Pin","Person"
    $list = ($order | ForEach-Object { Join-Path $Root ("theme\cursors\" + $CursorMap[$_]) }) -join ","
    New-ItemProperty -Path $schemes -Name "Kill Mode" -PropertyType ExpandString -Value $list -Force | Out-Null
    Say "  cursors" "Gray"
}

# Sounds
if (-not $NoSounds) {
    foreach ($k in $SoundMap.Keys) {
        # v2.4: newer sound versions get a suffix (km_default_s02.wav) because Windows keeps the
        # old file locked. Use the highest-named version of each sound; skip *_old copies.
        $stem = [IO.Path]::GetFileNameWithoutExtension($SoundMap[$k])
        $dir = Join-Path $Root "theme\sounds\windows"
        $pick = Get-ChildItem -Path $dir -Filter "$stem*.wav" -ErrorAction SilentlyContinue |
                Where-Object { $_.BaseName -eq $stem -or $_.BaseName -match ("^" + [regex]::Escape($stem) + "_s\d+$") } |
                Sort-Object Name -Descending | Select-Object -First 1
        if ($pick) { Set-Val "$SND\$k\.Current" "(default)" String $pick.FullName }
    }
    Say "  system sounds" "Gray"
}

# Lock screen + sign-in picture, and turn off Spotlight's rotating pictures/tips.
if (-not $NoLockScreen) {
    $lock = Join-Path $Root "theme\images\lockscreen.jpg"
    if (Test-Path $lock) {
        Set-Val $CSP "LockScreenImagePath" String $lock
        Set-Val $CSP "LockScreenImageUrl" String $lock
        Set-Val $CSP "LockScreenImageStatus" DWord 1
        Set-Val $CDM "RotatingLockScreenEnabled" DWord 0
        Set-Val $CDM "RotatingLockScreenOverlayEnabled" DWord 0
        Set-Val $CDM "SubscribedContent-338387Enabled" DWord 0
        Say "  lock screen + sign-in picture" "Gray"
    }
}

# Desktop icons + taskbar auto-hide
if (-not $KeepIcons) { Set-Val $ADV "HideIcons" DWord 1; Say "  desktop icons hidden" "Gray" }
if (-not $KeepTaskbar) {
    $cur = Get-Val $STUCK "Settings"
    if ($cur -is [byte[]] -and $cur.Length -gt 8) {
        $cur[8] = 0x03
        Set-Val $STUCK "Settings" Binary $cur
        Say "  taskbar set to auto-hide" "Gray"
    } else {
        Say "  taskbar setting not found - set auto-hide by hand (Settings > Personalization > Taskbar)" "Yellow"
    }
}

# Windhawk Start-menu settings with this folder's real path.
$tpl = Join-Path $Root "theme\windhawk\start-menu-styler.template.yaml"
if (Test-Path $tpl) {
    $ready = Join-Path $Root "theme\windhawk\ready"
    New-Item -ItemType Directory -Force -Path $ready | Out-Null
    (Get-Content $tpl -Raw).Replace("{KILLMODE}", $Root) | Set-Content -Path (Join-Path $ready "start-menu-styler.yaml") -Encoding UTF8
    Say "  Windhawk Start-menu settings written to theme\windhawk\ready\" "Gray"
}

Apply-Now
Restart-Explorer
Say "`nDone. Some colours only fully update after signing out and back in." "Green"
Say "Next: the Windhawk / Opera GX / Steam / Discord steps in theme\README.md" "Green"
Set-Content -Path $AppliedMarker -Value "Kill Mode Windows theme applied $(Get-Date -Format s). Undo: setup\3_apply_theme.bat -Restore" -Encoding UTF8
try { Stop-Transcript | Out-Null } catch { }
Pause-End
exit 0
