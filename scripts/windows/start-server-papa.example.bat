@echo off
setlocal
title llama-server plus dashboard sender

rem Einmal interaktiv ausfuehren, um das Push-Token DPAPI-geschuetzt abzulegen:
rem start-server.bat --configure
set "LLD_START_FILE=%~f0"
set "LLD_WRAPPER_MODE=monitor"
set "LLD_PS_COMMAND=$s=[IO.File]::ReadAllText($env:LLD_START_FILE); $m='# POWERSHELL_WRAPPER'; $i=$s.LastIndexOf($m); if($i -lt 0){exit 1}; & ([scriptblock]::Create($s.Substring($i+$m.Length)))"
if /I "%~1"=="--configure" goto CONFIGURE
goto START_SERVER

:CONFIGURE
set "LLD_WRAPPER_MODE=configure"
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "%LLD_PS_COMMAND%"
exit /b %ERRORLEVEL%

:START_SERVER

set "LOGFILE=D:\AI\server-startup.log"
set "OLDLOG=D:\AI\server-startup-alt.log"

if exist "%LOGFILE%" move /y "%LOGFILE%" "%OLDLOG%" >nul 2>&1
echo ================================================== > "%LOGFILE%"
echo Startversuch am %date% um %time% (User: %username%) >> "%LOGFILE%"

rem Der Sender ist ein Hintergrundprozess aus derselben Datei.
start "Papa-PC Dashboard Sender" /min powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command "%LLD_PS_COMMAND%"

taskkill /IM llama-server.exe /F >nul 2>&1
timeout /t 2 /nobreak >nul
set "LLAMA_CACHE=D:\AI\cache\hf"
cd /d D:\AI\bin
echo Starte llama-server.exe... >> "%LOGFILE%"

"D:\AI\bin\llama-server.exe" ^
  --host 0.0.0.0 ^
  --port 9931 ^
  --models-preset "D:\AI\models\presets.ini" ^
  --models-max 1 ^
  --sleep-idle-seconds 10000 ^
  --slot-save-path "D:\AI\cache\slots" ^
  --metrics ^
  --path "D:\AI\webui" >> "%LOGFILE%" 2>&1

echo llama-server wurde beendet (Exit-Code: %errorlevel%) um %time%. >> "%LOGFILE%"
exit /b %ERRORLEVEL%

# POWERSHELL_WRAPPER
$ErrorActionPreference = 'Stop'
$dashboardBase = 'https://192.168.48.254:8443'
$certificateSha256 = 'C7529F60CDBFF2FF2B9417DFD9C96EB877C25D80C159DF92763A58822A3BC601'
$tokenPath = Join-Path $env:LOCALAPPDATA 'PapaLlmDashboard\push-token.dpapi'
$logPath = 'D:\AI\server-startup.log'
$model = 'Qwen4'
$target = 'papa-pc'
$appName = 'llama-server-Qwen4'

[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Add-Type -TypeDefinition @'
using System;
using System.Net.Security;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;

public static class LldDashboardCertificatePin
{
    private const string ExpectedSha256 = "C7529F60CDBFF2FF2B9417DFD9C96EB877C25D80C159DF92763A58822A3BC601";
    public static readonly RemoteCertificateValidationCallback Callback = Validate;

    private static bool Validate(
        object sender,
        X509Certificate certificate,
        X509Chain chain,
        SslPolicyErrors errors)
    {
        if (certificate == null)
            return false;

        using (var sha256 = SHA256.Create())
        {
            var actual = BitConverter.ToString(
                sha256.ComputeHash(certificate.GetRawCertData())).Replace("-", "");
            return String.Equals(actual, ExpectedSha256, StringComparison.OrdinalIgnoreCase);
        }
    }
}
'@
[Net.ServicePointManager]::ServerCertificateValidationCallback = [LldDashboardCertificatePin]::Callback

if ($env:LLD_WRAPPER_MODE -eq 'configure') {
  $dir = Split-Path -Parent $tokenPath
  New-Item -ItemType Directory -Path $dir -Force | Out-Null
  $secure = Read-Host 'Dashboard-Push-Token eingeben' -AsSecureString
  ConvertFrom-SecureString $secure | Set-Content -Path $tokenPath -Encoding ASCII
  Write-Host 'Token DPAPI-geschuetzt gespeichert. Es wurde nicht im Klartext abgelegt.'
  exit 0
}

if (-not (Test-Path $tokenPath)) {
  Write-Error 'Push-Token fehlt. Einmalig start-server.bat --configure ausfuehren.'
  exit 2
}
$secureToken = ConvertTo-SecureString ((Get-Content -Raw $tokenPath).Trim())
$tokenPtr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureToken)
try {
  $token = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($tokenPtr)
} finally {
  [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($tokenPtr)
}
$headers = @{ Authorization = "Bearer $token" }
$position = 0L
$pending = [Collections.Generic.List[object]]::new()
$lastPush = [DateTime]::UtcNow
$lastHealth = [DateTime]::UtcNow
$previousCounters = $null

function Get-PrometheusCounter([string]$body, [string]$name) {
  $match = [regex]::Match($body, "(?m)^llamacpp:$([regex]::Escape($name))(?:\{[^}]*\})?\s+([0-9.eE+-]+)\s*$")
  if ($match.Success) { return [double]::Parse($match.Groups[1].Value, [Globalization.CultureInfo]::InvariantCulture) }
  return $null
}

while ($true) {
  try {
    Invoke-RestMethod -Uri 'http://127.0.0.1:9931/health' -TimeoutSec 5 | Out-Null
    $lastHealth = [DateTime]::UtcNow
    if (Test-Path $logPath) {
      $stream = [IO.File]::Open($logPath, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
      try {
        if ($stream.Length -lt $position) { $position = 0 }
        [void]$stream.Seek($position, [IO.SeekOrigin]::Begin)
        $reader = New-Object IO.StreamReader($stream, [Text.Encoding]::UTF8, $true, 4096, $true)
        try {
          while (($line = $reader.ReadLine()) -ne $null) {
            if ([string]::IsNullOrWhiteSpace($line)) { continue }
            $pending.Add(@{
              app_name = $appName
              severity = 6
              message = $line
              event_time = [DateTime]::UtcNow.ToString('o')
            })
          }
          $position = $stream.Position
        } finally {
          $reader.Dispose()
        }
      } finally {
        $stream.Dispose()
      }
    }

    $slots = Invoke-RestMethod -Uri "http://127.0.0.1:9931/slots?model=$model" -TimeoutSec 5
    $prometheus = (Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:9931/metrics?model=$model" -TimeoutSec 5).Content
    $counters = @{
      promptTokens = Get-PrometheusCounter $prometheus 'prompt_tokens_total'
      promptSeconds = Get-PrometheusCounter $prometheus 'prompt_seconds_total'
      outputTokens = Get-PrometheusCounter $prometheus 'tokens_predicted_total'
      outputSeconds = Get-PrometheusCounter $prometheus 'tokens_predicted_seconds_total'
    }
    $promptRate = $null
    $outputRate = $null
    if ($previousCounters -and $null -ne $counters.promptTokens -and
        $null -ne $previousCounters.promptTokens -and $null -ne $counters.promptSeconds -and
        $null -ne $previousCounters.promptSeconds -and
        $counters.promptSeconds -gt $previousCounters.promptSeconds) {
      $promptRate = [math]::Max(0, ($counters.promptTokens - $previousCounters.promptTokens) /
        ($counters.promptSeconds - $previousCounters.promptSeconds))
    }
    if ($previousCounters -and $null -ne $counters.outputTokens -and
        $null -ne $previousCounters.outputTokens -and $null -ne $counters.outputSeconds -and
        $null -ne $previousCounters.outputSeconds -and
        $counters.outputSeconds -gt $previousCounters.outputSeconds) {
      $outputRate = [math]::Max(0, ($counters.outputTokens - $previousCounters.outputTokens) /
        ($counters.outputSeconds - $previousCounters.outputSeconds))
    }
    $previousCounters = $counters
    $instances = @(
      foreach ($slot in $slots) {
        $processing = [bool]$slot.is_processing
        $prompt = $slot.n_prompt_tokens
        $done = $slot.n_prompt_tokens_processed
        $next = @($slot.next_token | Select-Object -First 1)
        $decoded = if ($next.Count -gt 0) { $next[0].n_decoded } else { $slot.n_decoded }
        $state = if (-not $processing) { 'idle' }
          elseif ($null -ne $decoded -and $decoded -gt 0) { 'generating' }
          elseif ($null -ne $prompt -and $null -ne $done -and $done -lt $prompt) { 'prefill' }
          else { 'generating' }
        @{
          model = $model
          slot_id = $slot.id
          task_id = $slot.id_task
          state = $state
          is_processing = $processing
          context_tokens = $slot.n_ctx
          prompt_tokens = $prompt
          prompt_tokens_processed = $done
          cached_tokens = $slot.n_prompt_tokens_cache
          generated_tokens = $decoded
          prompt_tokens_per_second = $promptRate
          generation_tokens_per_second = $outputRate
        }
      }
    )
    $metricBody = @{
      schema_version = 1
      target = $target
      observed_at = [DateTime]::UtcNow.ToString('o')
      instances = $instances
    } | ConvertTo-Json -Depth 8 -Compress
    Invoke-RestMethod -Method Post -Uri "$dashboardBase/api/v1/metrics" `
      -Headers $headers -ContentType 'application/json' -Body $metricBody -TimeoutSec 8 | Out-Null

    if ($pending.Count -gt 0 -and (([DateTime]::UtcNow - $lastPush).TotalSeconds -ge 2 -or $pending.Count -ge 50)) {
      $batch = @($pending | Select-Object -First 50)
      $logBody = @{ schema_version = 1; target = $target; events = $batch } |
        ConvertTo-Json -Depth 6 -Compress
      Invoke-RestMethod -Method Post -Uri "$dashboardBase/api/v1/logs" `
        -Headers $headers -ContentType 'application/json' -Body $logBody -TimeoutSec 8 | Out-Null
      $pending.RemoveRange(0, $batch.Count)
      $lastPush = [DateTime]::UtcNow
    }
  } catch {
    Write-Output "Dashboard-Push fehlgeschlagen; naechster Versuch folgt: $($_.Exception.Message)"
    if (([DateTime]::UtcNow - $lastHealth).TotalMinutes -ge 5) { exit 0 }
  }
  Start-Sleep -Seconds 2
}
