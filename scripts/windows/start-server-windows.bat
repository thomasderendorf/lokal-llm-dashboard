@echo off
setlocal
title llama-server plus dashboard sender

rem Einmal interaktiv ausfuehren, um die lokale Standortkonfiguration,
rem den Zertifikats-Fingerabdruck und das Push-Token DPAPI-geschuetzt
rem ausserhalb des Repositories abzulegen (bzw. zu aktualisieren):
rem start-server-windows.bat --configure
set "LLD_START_FILE=%~f0"
set "LLD_LOCAL_DIR=%LOCALAPPDATA%\lokal-llm-dashboard"
set "LLD_CONFIG_FILE=%LLD_LOCAL_DIR%\config.bat"
set "LLD_WRAPPER_MODE=monitor"
set "LLD_PS_COMMAND=$s=[IO.File]::ReadAllText($env:LLD_START_FILE); $m='# POWERSHELL_WRAPPER'; $i=$s.LastIndexOf($m); if($i -lt 0){exit 1}; & ([scriptblock]::Create($s.Substring($i+$m.Length)))"
if /I "%~1"=="--configure" goto CONFIGURE
goto START_SERVER

:CONFIGURE
if exist "%LLD_CONFIG_FILE%" call "%LLD_CONFIG_FILE%"
set "LLD_WRAPPER_MODE=configure"
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "%LLD_PS_COMMAND%"
exit /b %ERRORLEVEL%

:START_SERVER
if not exist "%LLD_CONFIG_FILE%" (
  echo Konfiguration fehlt. Bitte zuerst start-server-windows.bat --configure ausfuehren.
  exit /b 2
)
call "%LLD_CONFIG_FILE%"

if exist "%LLD_LOGFILE%" move /y "%LLD_LOGFILE%" "%LLD_OLDLOG%" >nul 2>&1
echo ================================================== > "%LLD_LOGFILE%"
echo Startversuch am %date% um %time% (User: %username%) >> "%LLD_LOGFILE%"

rem Der Sender ist ein Hintergrundprozess aus derselben Datei.
start "lokal-llm-dashboard Sender" /min powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command "%LLD_PS_COMMAND%"

rem Standardmaessig darf kein zweiter llama-server parallel laufen.
if /I not "%LLD_KILL_BEFORE_START%"=="0" (
  taskkill /IM llama-server.exe /F >nul 2>&1
  timeout /t 2 /nobreak >nul
)
if defined LLD_LLAMA_CACHE set "LLAMA_CACHE=%LLD_LLAMA_CACHE%"
echo Starte llama-server.exe... >> "%LLD_LOGFILE%"
"%LLD_LLAMA_EXE%" %LLD_LLAMA_OPTS% >> "%LLD_LOGFILE%" 2>&1

echo llama-server wurde beendet (Exit-Code: %errorlevel%) um %time%. >> "%LLD_LOGFILE%"
exit /b %ERRORLEVEL%

# POWERSHELL_WRAPPER
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$configDir = $env:LLD_LOCAL_DIR
if (-not $configDir) { $configDir = Join-Path $env:LOCALAPPDATA 'lokal-llm-dashboard' }
$configFile = $env:LLD_CONFIG_FILE
if (-not $configFile) { $configFile = Join-Path $configDir 'config.bat' }
$tokenPath = Join-Path $configDir 'push-token.dpapi'

Add-Type -TypeDefinition @'
using System;
using System.Net.Security;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;

public static class LldDashboardCertificatePin
{
    private static volatile string expectedSha256;

    public static readonly RemoteCertificateValidationCallback Callback = Validate;

    public static void SetExpectedSha256(string sha256)
    {
        expectedSha256 = sha256;
    }

    private static bool Validate(
        object sender,
        X509Certificate certificate,
        X509Chain chain,
        SslPolicyErrors errors)
    {
        if (certificate == null || String.IsNullOrWhiteSpace(expectedSha256))
            return false;

        using (var sha256 = SHA256.Create())
        {
            var actual = BitConverter.ToString(
                sha256.ComputeHash(certificate.GetRawCertData())).Replace("-", "");
            return String.Equals(actual, expectedSha256, StringComparison.OrdinalIgnoreCase);
        }
    }
}
'@

function Get-DashboardCertificateSha256([string]$baseUrl) {
  $uri = [Uri]$baseUrl
  $port = if ($uri.IsDefaultPort) { if ($uri.Scheme -eq 'https') { 443 } else { 80 } } else { $uri.Port }
  $script:observedPin = $null
  $callback = [Net.Security.RemoteCertificateValidationCallback]{
    param($sender, $certificate, $chain, $errors)
    if ($certificate -ne $null) {
      $script:observedPin = [BitConverter]::ToString(
        [Security.Cryptography.SHA256]::Create().ComputeHash($certificate.GetRawCertData())
      ).Replace('-', '')
    }
    return $true
  }
  $tcp = New-Object Net.Sockets.TcpClient($uri.Host, $port)
  try {
    $ssl = New-Object Net.Security.SslStream($tcp.GetStream(), $false, $callback)
    try {
      $ssl.AuthenticateAsClient($uri.Host)
      if (-not $script:observedPin) { throw 'Das Dashboard hat kein Zertifikat angeboten.' }
      return $script:observedPin
    } finally {
      $ssl.Dispose()
    }
  } finally {
    $tcp.Dispose()
  }
}

function Read-ConfigValue([string]$prompt, [string]$current, [string]$default = '') {
  $fallback = if ($current) { $current } else { $default }
  $suffix = if ($fallback) { " [$fallback]" } else { '' }
  $answer = Read-Host "$prompt$suffix"
  if ([string]::IsNullOrWhiteSpace($answer)) { return $fallback }
  return $answer.Trim()
}

function Assert-ConfigValue([string]$value, [string]$name, [string]$pattern = '') {
  if ([string]::IsNullOrWhiteSpace($value) -or $value.Contains('"') -or $value.Contains('%') -or
      $value.Contains("`r") -or $value.Contains("`n")) {
    throw "Ungueltiger Wert fuer $name (keine Anfuehrungszeichen, Prozentzeichen oder Zeilenumbrueche)."
  }
  if ($pattern -and $value -notmatch $pattern) {
    throw "Ungueltiger Wert fuer $name."
  }
}

if ($env:LLD_WRAPPER_MODE -eq 'configure') {
  New-Item -ItemType Directory -Path $configDir -Force | Out-Null

  $dashboardBase = Read-ConfigValue 'Dashboard-HTTPS-URL' $env:LLD_DASHBOARD_BASE
  Assert-ConfigValue $dashboardBase 'Dashboard-HTTPS-URL' '^https://[^/\s]+/?$'
  $dashboardBase = $dashboardBase.TrimEnd('/')

  $target = Read-ConfigValue 'Ziel-ID (wie in config/targets.toml)' $env:LLD_TARGET
  Assert-ConfigValue $target 'Ziel-ID' '^[A-Za-z0-9_.-]{1,128}$'

  $model = Read-ConfigValue 'Modellname' $env:LLD_MODEL
  Assert-ConfigValue $model 'Modellname'

  $appName = Read-ConfigValue 'App-Name fuer Logzeilen' $env:LLD_APP_NAME "llama-server-$model"
  Assert-ConfigValue $appName 'App-Name' '^[A-Za-z0-9_.-]{1,48}$'

  $localBase = Read-ConfigValue 'Lokale llama.cpp-Basis-URL' $env:LLD_LOCAL_BASE 'http://127.0.0.1:9931'
  Assert-ConfigValue $localBase 'lokale Basis-URL' '^http://127\.0\.0\.1:[0-9]+/?$'
  $localBase = $localBase.TrimEnd('/')

  $llamaExe = Read-ConfigValue 'Pfad zu llama-server.exe' $env:LLD_LLAMA_EXE 'C:\AI\bin\llama-server.exe'
  Assert-ConfigValue $llamaExe 'llama-server.exe'
  $logFile = Read-ConfigValue 'Logdatei' $env:LLD_LOGFILE 'C:\AI\server-startup.log'
  Assert-ConfigValue $logFile 'Logdatei'
  $oldLog = Read-ConfigValue 'Sicherung der vorherigen Logdatei' $env:LLD_OLDLOG 'C:\AI\server-startup-alt.log'
  Assert-ConfigValue $oldLog 'Log-Sicherung'
  $llamaOpts = Read-ConfigValue 'Startoptionen fuer llama-server.exe' $env:LLD_LLAMA_OPTS '--host 0.0.0.0 --port 9931 --models-max 1 --sleep-idle-seconds 10000 --metrics --slots'
  Assert-ConfigValue $llamaOpts 'Startoptionen'
  $llamaCache = Read-ConfigValue 'HF-Cache-Pfad' $env:LLD_LLAMA_CACHE 'C:\AI\cache\hf'
  Assert-ConfigValue $llamaCache 'HF-Cache-Pfad'

  $killDefault = if ($env:LLD_KILL_BEFORE_START) { $env:LLD_KILL_BEFORE_START } else { '1' }
  $killBeforeStart = Read-ConfigValue 'Vor Start laufenden llama-server beenden? (1=ja, 0=nein)' '' $killDefault
  if ($killBeforeStart -notin @('0', '1')) { throw 'Nur 1 oder 0 ist erlaubt.' }

  Write-Host "Ermittle SHA-256-Fingerabdruck des Dashboard-Zertifikats von $dashboardBase ..."
  $observedPin = Get-DashboardCertificateSha256 $dashboardBase
  Write-Host "Aktueller Zertifikats-Fingerabdruck: $observedPin"
  $pinAnswer = Read-Host 'Fingerabdruck uebernehmen? (Enter = ja, oder 64-stelliger Hex-Wert)'
  if ([string]::IsNullOrWhiteSpace($pinAnswer)) {
    $certificateSha256 = $observedPin
  } elseif ($pinAnswer -match '^[0-9A-Fa-f]{64}$') {
    $certificateSha256 = $pinAnswer.ToUpperInvariant()
  } else {
    throw 'Ungueltiger Zertifikats-Fingerabdruck.'
  }

  $secure = Read-Host 'Dashboard-Push-Token eingeben (Enter behaelt den bisherigen Token)' -AsSecureString
  if ($secure.Length -gt 0) {
    ConvertFrom-SecureString $secure | Set-Content -Path $tokenPath -Encoding ASCII
    Write-Host 'Token DPAPI-geschuetzt gespeichert. Es wurde nicht im Klartext abgelegt.'
  } elseif (-not (Test-Path $tokenPath)) {
    throw 'Push-Token fehlt. Bitte beim ersten --configure ein Token eingeben.'
  } else {
    Write-Host 'Bisheriger DPAPI-geschuetzter Token wird beibehalten.'
  }

  $lines = @(
    '@echo off',
    'rem Lokale Standortkonfiguration; nicht in Git ablegen.',
    'rem Bei Aenderungen: start-server-windows.bat --configure erneut ausfuehren.',
    ('set "LLD_LOCAL_DIR=' + $configDir + '"'),
    ('set "LLD_DASHBOARD_BASE=' + $dashboardBase + '"'),
    ('set "LLD_CERTIFICATE_SHA256=' + $certificateSha256 + '"'),
    ('set "LLD_TARGET=' + $target + '"'),
    ('set "LLD_MODEL=' + $model + '"'),
    ('set "LLD_APP_NAME=' + $appName + '"'),
    ('set "LLD_LOCAL_BASE=' + $localBase + '"'),
    ('set "LLD_LLAMA_EXE=' + $llamaExe + '"'),
    ('set "LLD_LLAMA_OPTS=' + $llamaOpts + '"'),
    ('set "LLD_LOGFILE=' + $logFile + '"'),
    ('set "LLD_OLDLOG=' + $oldLog + '"'),
    ('set "LLD_LLAMA_CACHE=' + $llamaCache + '"'),
    ('set "LLD_KILL_BEFORE_START=' + $killBeforeStart + '"')
  )
  [IO.File]::WriteAllLines($configFile, $lines, [Text.Encoding]::ASCII)
  Write-Host 'Lokale Konfiguration gespeichert.'
  exit 0
}

$dashboardBase = $env:LLD_DASHBOARD_BASE
$expectedPin = $env:LLD_CERTIFICATE_SHA256
$logPath = $env:LLD_LOGFILE
$model = $env:LLD_MODEL
$target = $env:LLD_TARGET
$appName = $env:LLD_APP_NAME
$localBase = $env:LLD_LOCAL_BASE

if (-not $dashboardBase -or $expectedPin -notmatch '^[0-9A-Fa-f]{64}$' -or
    -not $target -or -not $model -or -not $appName -or -not $logPath -or -not $localBase) {
  Write-Error 'Lokale Konfiguration unvollstaendig. Zuerst start-server-windows.bat --configure ausfuehren.'
  exit 2
}
if (-not (Test-Path $tokenPath)) {
  Write-Error 'Push-Token fehlt. Zuerst start-server-windows.bat --configure ausfuehren.'
  exit 2
}

[LldDashboardCertificatePin]::SetExpectedSha256($expectedPin)
[Net.ServicePointManager]::ServerCertificateValidationCallback = [LldDashboardCertificatePin]::Callback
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
    Invoke-RestMethod -Uri "$localBase/health" -TimeoutSec 5 | Out-Null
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

    $slots = Invoke-RestMethod -Uri "$localBase/slots?model=$model" -TimeoutSec 5
    $prometheus = (Invoke-WebRequest -UseBasicParsing -Uri "$localBase/metrics?model=$model" -TimeoutSec 5).Content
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
