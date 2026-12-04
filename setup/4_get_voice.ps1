<#
============================================================================
 4_get_voice.ps1 — Kill Mode Desktop: voice packages + Whisper model (stage 4)
----------------------------------------------------------------------------
 WHAT IT DOES (plain language)
   Installs the voice packages (faster-whisper, sounddevice, rapidfuzz,
   jellyfish) into the portable runtime, and downloads the Whisper model
   into runtime\models\ - all inside the KillMode folder, nothing on C:.
   Then it checks the model loads. Restart the helper afterwards
   (tray -> Quit, then start_helper.bat).

   Run once. After a Windows reinstall it's still there - skip it.

 OPTIONS
   -Model base.en   smaller, faster model (default small.en - more accurate)
   -WithVosk        also install Vosk + its small English model, only needed
                    for the head-to-head test (tools\voice_benchmark.py --vosk)

 VERSION HISTORY
   v1.0  2026-12-01  Initial build.
============================================================================
#>
param(
    [ValidateSet("tiny.en", "base.en", "small.en", "medium.en")][string]$Model = "small.en",
    [switch]$WithVosk
)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Root   = Split-Path $PSScriptRoot -Parent
$PyExe  = Join-Path $Root "runtime\python\python.exe"
$Models = Join-Path $Root "runtime\models"
function Say($msg, $color = "Gray") { Write-Host $msg -ForegroundColor $color }

if (-not (Test-Path $PyExe)) {
    Say "Portable Python not found - run setup\1_get_runtime.bat first." "Red"
    exit 1
}
New-Item -ItemType Directory -Force -Path $Models | Out-Null
# Keep Hugging Face's download cache inside the folder too (default would be C:).
$env:HF_HOME = Join-Path $Models "hf-cache"

Say "Kill Mode Desktop - voice setup" "Red"
Say "Installing voice packages (about 150 MB)..."
& $PyExe -m pip install --upgrade --no-warn-script-location -r (Join-Path $Root "requirements-voice.txt")
if ($LASTEXITCODE -ne 0) { throw "Voice package install failed." }

$dest = Join-Path $Models "faster-whisper-$Model"
if (-not (Test-Path (Join-Path $dest "model.bin"))) {
    Say "Downloading Whisper $Model (small.en is about 480 MB, base.en about 145 MB)..."
    & $PyExe -c "from faster_whisper.utils import download_model; download_model('$Model', output_dir=r'$dest')"
    if ($LASTEXITCODE -ne 0) { throw "Model download failed." }
} else {
    Say "Whisper $Model already downloaded." "Green"
}

Say "Checking the model loads..."
& $PyExe -c "from faster_whisper import WhisperModel; WhisperModel(r'$dest', device='cpu', compute_type='int8'); print('Whisper OK')"
if ($LASTEXITCODE -ne 0) { throw "Model failed to load." }

if ($WithVosk) {
    Say "Installing Vosk (for the head-to-head test)..."
    & $PyExe -m pip install --upgrade --no-warn-script-location vosk
    $vdir = Join-Path $Models "vosk-model-small-en-us-0.15"
    if (-not (Test-Path $vdir)) {
        $zip = Join-Path $Models "vosk-small.zip"
        Invoke-WebRequest -Uri "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip" -OutFile $zip -UseBasicParsing
        Expand-Archive -Path $zip -DestinationPath $Models -Force
        Remove-Item $zip -Force
    }
    Say "Vosk ready." "Green"
}

# Tell the helper which model to use if it isn't the default.
if ($Model -ne "small.en") {
    $settings = Join-Path $Root "config\settings.json"
    if (Test-Path $settings) {
        $j = Get-Content $settings -Raw | ConvertFrom-Json
        $j.voice_model = $Model
        $j | ConvertTo-Json -Depth 5 | Set-Content $settings -Encoding UTF8
        Say "settings.json -> voice_model = $Model" "Gray"
    }
}

Say "`nVoice installed. Restart the helper (tray -> Quit, then start_helper.bat)." "Green"
Say "Optional: tools\voice_benchmark.py to test your voice against every command." "Green"
