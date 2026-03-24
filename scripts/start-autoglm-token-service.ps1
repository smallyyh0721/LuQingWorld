param(
  [int]$Port = 53699,
  [string]$Token = "",
  [string]$ConfigPath = "$env:USERPROFILE\.openclaw-autoclaw\openclaw.json"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Get-TokenFromConfig {
  param([string]$Path)

  if (-not (Test-Path $Path)) {
    return ""
  }

  try {
    $cfg = Get-Content -Path $Path -Raw | ConvertFrom-Json
  } catch {
    return ""
  }

  try {
    if ($cfg.models.providers.zai.models.Count -gt 0) {
      $xauth = $cfg.models.providers.zai.models[0].headers.'X-Authorization'
      if ($xauth) { return [string]$xauth }
    }
  } catch {}

  try {
    $xauth2 = $cfg.models.providers.zai.headers.'X-Authorization'
    if ($xauth2) { return [string]$xauth2 }
  } catch {}

  return ""
}

function Resolve-Token {
  param(
    [string]$InputToken,
    [string]$Path
  )

  $t = $InputToken
  if (-not $t) { $t = $env:AUTOGLM_BEARER_TOKEN }
  if (-not $t) { $t = Get-TokenFromConfig -Path $Path }

  if (-not $t) {
    throw "Token not found. Provide -Token, set AUTOGLM_BEARER_TOKEN, or ensure $Path contains X-Authorization."
  }

  if ($t -notmatch '^(?i)Bearer\s+') {
    $t = "Bearer $t"
  }
  return $t
}

$resolvedToken = Resolve-Token -InputToken $Token -Path $ConfigPath
$prefix = "http://127.0.0.1:$Port/"

$listener = [System.Net.HttpListener]::new()
$listener.Prefixes.Add($prefix)
$listener.Start()

Write-Host "Token service started at $prefix"
Write-Host "Endpoint: http://127.0.0.1:$Port/get_token"
Write-Host "Press Ctrl+C to stop."

try {
  while ($listener.IsListening) {
    $context = $listener.GetContext()
    $request = $context.Request
    $response = $context.Response

    $path = $request.Url.AbsolutePath
    if ($path -eq "/get_token") {
      $bytes = [System.Text.Encoding]::UTF8.GetBytes($resolvedToken)
      $response.StatusCode = 200
      $response.ContentType = "text/plain; charset=utf-8"
      $response.ContentLength64 = $bytes.Length
      $response.OutputStream.Write($bytes, 0, $bytes.Length)
    } else {
      $msg = [System.Text.Encoding]::UTF8.GetBytes("Not Found")
      $response.StatusCode = 404
      $response.ContentType = "text/plain; charset=utf-8"
      $response.ContentLength64 = $msg.Length
      $response.OutputStream.Write($msg, 0, $msg.Length)
    }
    $response.OutputStream.Close()
  }
}
finally {
  if ($listener.IsListening) {
    $listener.Stop()
  }
  $listener.Close()
}
