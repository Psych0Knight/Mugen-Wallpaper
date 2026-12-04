<#
============================================================================
 1_get_runtime.ps1 — Kill Mode Desktop: portable Python on the D drive
----------------------------------------------------------------------------
 WHAT IT DOES (plain language)
   Downloads the official "embeddable" Python 3.11 from python.org into
   <KillMode>\runtime\python\ — a self-contained Python that needs NO
   installation and writes nothing to C:. Then it installs the helper's
   packages (requirements.txt) into that same folder and runs the self-test.

   You only ever run this ONCE (START_HERE.bat runs it for you). After a
   Windows reinstall the runtime folder is still on D:, so it's skipped.
   A full log of each run goes to logs\setup_runtime.log.

 RUN IT
   Normally: START_HERE.bat
   By hand:  double-click setup\1_get_runtime.bat
   Add -Force to wipe and re-download the runtime.

 VERSION HISTORY
   v1.0  2026-12-01  Initial build.
   v1.1  2026-12-01  FIX: first run always failed right after the download.
                     Asking "is pip installed?" makes Python print "No module
                     named pip" to its error output, and Windows PowerShell 5
                     turns ANY error output from a program into a fatal error
                     when it's redirected while ErrorActionPreference = Stop.
                     All program calls now go through Run-Py, which doesn't do
                     that and checks the exit code instead. Also: log file,
                     clear error messages, Python sanity check after unpacking,
                     resumes cleanly from a half-finished earlier run.
============================================================================
#>
param([switch]$Force)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Root     = Split-Path $PSScriptRoot -Parent
$Runtime  = Join-Path $Root "runtime"
$PyDir    = Join-Path $Runtime "python"
$PyExe    = Join-Path $PyDir "python.exe"
$PyVer    = "3.11.9"
$ZipUrl   = "https://www.python.org/ftp/python/$PyVer/python-$PyVer-embed-amd64.zip"
$PipUrl   = "https://bootstrap.pypa.io/get-pip.py"
$Req      = Join-Path $Root "requirements.txt"
$LogDir   = Join-Path $Root "logs"

function Say($msg, $color = "Gray") { Write-Host $msg -ForegroundColor $color }

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
try { Start-Transcript -Path (Join-Path $LogDir "setup_runtime.log") -Force | Out-Null } catch { }

# Any unexpected error: show it plainly, save the log, exit 1.
trap {
    Say "`nERROR: $_" "Red"
    Say "The full log is in logs\setup_runtime.log - send me that file." "Yellow"
    try { Stop-Transcript | Out-Null } catch { }
    exit 1
}

function Run-Py {
    <#
    SPEC:
    - Runs the portable python.exe with the given arguments and returns its
      exit code. Output is shown on screen (and in the log).
    - -Quiet hides the output (used for yes/no checks like "is pip there?").
    - Error output from Python is NOT treated as fatal (Windows PowerShell 5
      would otherwise stop the whole script on harmless warnings) - callers
      decide from the exit code.
    #>
    param([string[]]$PyArgs, [switch]$Quiet)
    $old = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        if ($Quiet) { & $PyExe @PyArgs 2>&1 | Out-Null }
        else { & $PyExe @PyArgs 2>&1 | ForEach-Object { Write-Host "    $_" } }
        return $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $old
    }
}

function Download($url, $dest, $what) {
    Say "Downloading $what..."
    try {
        Invoke-WebRequest -Uri $url -OutFile $dest -UseBasicParsing
    } catch {
        throw "Couldn't download $what from $url ($($_.Exception.Message)). Check the internet connection and try again."
    }
}

Say "Kill Mode Desktop - portable Python setup" "Red"
Say "Project folder: $Root"

if ($Force -and (Test-Path $PyDir)) {
    Say "Removing old runtime (-Force)..." "Yellow"
    Remove-Item $PyDir -Recurse -Force
}

# ── 1. Python itself ─────────────────────────────────────────────────────────
if (-not (Test-Path $PyExe)) {
    New-Item -ItemType Directory -Force -Path $PyDir | Out-Null
    $zip = Join-Path $Runtime "python-$PyVer-embed-amd64.zip"
    Download $ZipUrl $zip "Python $PyVer (about 11 MB)"
    Say "Unpacking..."
    Expand-Archive -Path $zip -DestinationPath $PyDir -Force
    Remove-Item $zip -Force
} else {
    Say "Python already present - skipping download." "Green"
}

# The embeddable build ignores installed packages unless "import site" is on.
# (Checked every run, so a half-finished earlier run gets fixed too.)
$pth = Get-ChildItem $PyDir -Filter "python3*._pth" | Select-Object -First 1
if ($null -eq $pth) { throw "Couldn't find the python ._pth file in $PyDir - run 1_get_runtime.bat -Force" }
$lines = @(Get-Content $pth.FullName)
$lines = @($lines | ForEach-Object { if ($_ -match '^\s*#\s*import site') { 'import site' } else { $_ } })
if (-not ($lines -contains 'import site')) { $lines += 'import site' }
if (-not ($lines -contains 'Lib\site-packages')) { $lines = @('Lib\site-packages') + $lines }
Set-Content -Path $pth.FullName -Value $lines -Encoding ASCII

if ((Run-Py @("-c", "import sys; print(sys.version)")) -ne 0) {
    throw "The downloaded Python won't run. Try: setup\1_get_runtime.bat -Force"
}
Say "Python $PyVer ready at $PyDir" "Green"

# ── 2. pip ───────────────────────────────────────────────────────────────────
if ((Run-Py @("-m", "pip", "--version") -Quiet) -ne 0) {
    # "No module named pip" is expected on the first run - install it.
    $getpip = Join-Path $Runtime "get-pip.py"
    Download $PipUrl $getpip "pip (Python's package installer)"
    Say "Installing pip..."
    if ((Run-Py @($getpip, "--no-warn-script-location")) -ne 0) { throw "pip install failed - see the messages above." }
    Remove-Item $getpip -Force -ErrorAction SilentlyContinue
} else {
    Say "pip already installed." "Green"
}

# ── 3. Packages ─────────────────────────────────────────────────────────────
Say "Installing helper packages (psutil, nvidia-ml-py, pywin32, WMI, pystray, Pillow)..."
if ((Run-Py @("-m", "pip", "install", "--upgrade", "--no-warn-script-location", "-r", $Req)) -ne 0) {
    throw "Package install failed - see the messages above."
}
if ((Run-Py @("-c", "import psutil, pynvml, win32api, wmi, pystray, PIL") -Quiet) -ne 0) {
    throw "Packages installed but won't load - send logs\setup_runtime.log."
}
Say "Packages ready." "Green"

# ── 4. Self-test ────────────────────────────────────────────────────────────
Say "`nRunning the helper self-test..." "Red"
$code = Run-Py @((Join-Path $Root "helper\killmode_helper.py"), "--test")
if ($code -eq 0) {
    Say "`nAll good." "Green"
} else {
    Say "`nSelf-test reported failures - send logs\setup_runtime.log." "Yellow"
}
try { Stop-Transcript | Out-Null } catch { }
exit 0
