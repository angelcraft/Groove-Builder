<#
GE-154 phase 2 (Grok): install / restore / collect the INERT stack probe on the Switch SD card.
Only ever touches:
  <SD>\atmosphere\contents\0100D9F01D474000\exefs\subsdk4   (replaced; the previous file is backed up and restored byte-for-byte)
  <SD>\groove-diag\profile.txt                              (created only if absent; removed on restore only if we created it)
  <SD>\groove-diag\log\stack_probe.bin                      (written by the probe; copied out by -Action Collect)
Never touches IPS patches (exefs_patches), other exefs files (main.npdm, other subsdkN, Orochi), <SD>\groove or saves.
Back up the game save with JKSV on the console BEFORE installing.
Usage (PowerShell 5.1 or 7, SD card mounted on the PC, e.g. as E:):
  .\phase2_inert_probe.ps1 -Action Install -Sd E:\ -Probe <private subsdk4 file> -ProbeSha256 <hash given privately> [-ReplaceSha256 <sha of the current subsdk4>]
  .\phase2_inert_probe.ps1 -Action Collect -Sd E:\
  .\phase2_inert_probe.ps1 -Action Restore -Sd E:\
  .\phase2_inert_probe.ps1 -Action Status  -Sd E:\
State and backups: $env:USERPROFILE\GrooveCompat\phase2 (private, local; never upload it).
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)][ValidateSet('Install', 'Restore', 'Collect', 'Status')][string]$Action,
  [Parameter(Mandatory = $true)][string]$Sd,
  [string]$Probe,
  [string]$ProbeSha256,
  [string]$ReplaceSha256,
  [string]$StateDir = (Join-Path $env:USERPROFILE 'GrooveCompat\phase2')
)
$ErrorActionPreference = 'Stop'
$Title = '0100D9F01D474000'
$Tag = [Text.Encoding]::ASCII.GetBytes("groove-diag/1`n")
function Fail([string]$m) { Write-Host "ABORT: $m" -ForegroundColor Red; exit 2 }
function Sha([string]$p) { (Get-FileHash -Algorithm SHA256 -LiteralPath $p).Hash.ToUpperInvariant() }
function Same([byte[]]$a, [byte[]]$b) { if ($a.Length -ne $b.Length) { return $false }; for ($i = 0; $i -lt $a.Length; $i++) { if ($a[$i] -ne $b[$i]) { return $false } }; return $true }
function Inventory([string]$dir) {
  $o = [ordered]@{}
  if (Test-Path -LiteralPath $dir) { Get-ChildItem -LiteralPath $dir -File -Force | Sort-Object Name | ForEach-Object { $o[$_.Name] = Sha $_.FullName } }
  return $o
}
$SdRoot = (Resolve-Path -LiteralPath $Sd).Path
if (-not (Test-Path -LiteralPath (Join-Path $SdRoot 'atmosphere'))) { Fail "no atmosphere folder on $SdRoot (wrong drive?)" }
$Exefs = Join-Path $SdRoot "atmosphere\contents\$Title\exefs"
$Target = Join-Path $Exefs 'subsdk4'
$Diag = Join-Path $SdRoot 'groove-diag'
$ProfileTxt = Join-Path $Diag 'profile.txt'
$Out = Join-Path $Diag 'log\stack_probe.bin'
$StateFile = Join-Path $StateDir 'state.json'

switch ($Action) {
  'Install' {
    if (Test-Path -LiteralPath $StateFile) { Fail "a previous install is recorded in $StateFile; run -Action Restore first" }
    if (-not $Probe -or -not (Test-Path -LiteralPath $Probe)) { Fail 'missing -Probe file' }
    if (-not $ProbeSha256) { Fail 'missing -ProbeSha256 (the SHA-256 sent with the file)' }
    $ps = Sha $Probe
    if ($ps -ne $ProbeSha256.ToUpperInvariant()) { Fail "probe SHA-256 $ps does not match the expected one" }
    $head = [IO.File]::ReadAllBytes($Probe)[0..3]
    if (-not (Same $head ([Text.Encoding]::ASCII.GetBytes('NSO0')))) { Fail 'probe file is not an NSO0 module' }
    if (-not (Test-Path -LiteralPath $Exefs)) { Fail "no exefs folder for $Title; the engine slot is not prepared on this SD" }
    $before = Inventory $Exefs
    $had = Test-Path -LiteralPath $Target
    $prevSha = $null
    if ($had) {
      $prevSha = Sha $Target
      if (-not $ReplaceSha256) { Fail "subsdk4 exists (SHA-256 $prevSha). Re-run with -ReplaceSha256 $prevSha to confirm it is the Groove engine and may be replaced" }
      if ($prevSha -ne $ReplaceSha256.ToUpperInvariant()) { Fail "current subsdk4 SHA-256 $prevSha differs from -ReplaceSha256" }
    }
    New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
    $backup = Join-Path $StateDir 'subsdk4.backup'
    if ($had) {
      Copy-Item -LiteralPath $Target -Destination $backup -Force
      if ((Sha $backup) -ne $prevSha) { Fail 'backup copy does not verify' }
    }
    $createdDiag = -not (Test-Path -LiteralPath $Diag)
    $createdProfile = $false
    if (Test-Path -LiteralPath $ProfileTxt) {
      if (-not (Same ([IO.File]::ReadAllBytes($ProfileTxt)) $Tag)) { Fail "$ProfileTxt exists with other content; the probe would not write. Fix or remove it manually first" }
    } else {
      New-Item -ItemType Directory -Force -Path $Diag | Out-Null
      [IO.File]::WriteAllBytes($ProfileTxt, $Tag); $createdProfile = $true
    }
    $hadOut = Test-Path -LiteralPath $Out
    if ($hadOut) { Copy-Item -LiteralPath $Out -Destination (Join-Path $StateDir 'stack_probe.previous.bin') -Force; Remove-Item -LiteralPath $Out -Force }
    $state = [ordered]@{ version = 1; installed = (Get-Date).ToString('s'); sd = $SdRoot; had_subsdk4 = $had; previous_sha256 = $prevSha
      probe_sha256 = $ps; created_diag = $createdDiag; created_profile = $createdProfile; exefs_before = $before }
    $state | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $StateFile -Encoding UTF8
    Copy-Item -LiteralPath $Probe -Destination $Target -Force
    if ((Sha $Target) -ne $ps) { Fail 'installed subsdk4 does not verify; run -Action Restore' }
    $after = Inventory $Exefs
    foreach ($k in $before.Keys) { if ($k -ne 'subsdk4' -and $after[$k] -ne $before[$k]) { Fail "exefs\$k changed unexpectedly" } }
    foreach ($k in $after.Keys) { if ($k -ne 'subsdk4' -and -not $before.Contains($k)) { Fail "exefs\$k appeared unexpectedly" } }
    Write-Host "INSTALLED inert probe subsdk4 $ps (previous: $(if ($had) { $prevSha } else { 'none' }))" -ForegroundColor Green
    Write-Host "State: $StateFile. Eject the SD safely before inserting it in the Switch."
  }
  'Collect' {
    if (-not (Test-Path -LiteralPath $Out)) { Write-Host "NO PROBE FILE ($Out): report this result (abort criterion A3)" -ForegroundColor Yellow; exit 3 }
    New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
    $dst = Join-Path $StateDir ('stack_probe_' + (Get-Date).ToString('yyyyMMdd_HHmmss') + '.bin')
    Copy-Item -LiteralPath $Out -Destination $dst -Force
    $len = (Get-Item -LiteralPath $dst).Length
    $magic = [Text.Encoding]::ASCII.GetString([IO.File]::ReadAllBytes($dst)[0..7])
    Write-Host "COLLECTED $dst ($len bytes, magic $magic, SHA-256 $(Sha $dst))" -ForegroundColor Green
    if ($len -ne 2736 -or $magic -ne 'GRVPRB01') { Write-Host 'unexpected size/magic: send it anyway' -ForegroundColor Yellow }
  }
  'Restore' {
    if (-not (Test-Path -LiteralPath $StateFile)) { Fail "no install recorded in $StateFile" }
    $st = Get-Content -LiteralPath $StateFile -Raw | ConvertFrom-Json
    if (Test-Path -LiteralPath $Target) {
      $cur = Sha $Target
      if ($cur -ne $st.probe_sha256 -and ($st.previous_sha256 -eq $null -or $cur -ne $st.previous_sha256)) { Fail "subsdk4 on SD ($cur) is neither the probe nor the backup; not touching it" }
    }
    if ($st.had_subsdk4) {
      $backup = Join-Path $StateDir 'subsdk4.backup'
      if ((Sha $backup) -ne $st.previous_sha256) { Fail 'backup does not verify; do not use the SD with the engine until resolved' }
      Copy-Item -LiteralPath $backup -Destination $Target -Force
      if ((Sha $Target) -ne $st.previous_sha256) { Fail 'restored subsdk4 does not verify' }
    } elseif (Test-Path -LiteralPath $Target) {
      Remove-Item -LiteralPath $Target -Force
    }
    if ($st.created_profile -and (Test-Path -LiteralPath $ProfileTxt)) { Remove-Item -LiteralPath $ProfileTxt -Force }
    if ($st.created_diag -and (Test-Path -LiteralPath $Diag)) {
      if (Test-Path -LiteralPath $Out) { Write-Host "keeping $Diag because it still holds stack_probe.bin (Collect it first, then delete the folder)" -ForegroundColor Yellow }
      else { Remove-Item -LiteralPath $Diag -Recurse -Force }
    }
    $now = Inventory $Exefs
    $prev = $st.exefs_before
    foreach ($p in $prev.PSObject.Properties) { if ($now[$p.Name] -ne $p.Value) { Fail "exefs\$($p.Name) is not byte-identical to before ($($now[$p.Name]))" } }
    foreach ($k in $now.Keys) { if (-not ($prev.PSObject.Properties.Name -contains $k)) { Fail "exefs\$k was not there before" } }
    Move-Item -LiteralPath $StateFile -Destination ($StateFile + '.restored-' + (Get-Date).ToString('yyyyMMdd_HHmmss')) -Force
    Write-Host 'RESTORED: exefs byte-identical to the recorded inventory' -ForegroundColor Green
  }
  'Status' {
    Write-Host "exefs ($Exefs):"
    (Inventory $Exefs).GetEnumerator() | ForEach-Object { Write-Host ("  {0,-12} {1}" -f $_.Key, $_.Value) }
    Write-Host "profile.txt ok: $((Test-Path -LiteralPath $ProfileTxt) -and (Same ([IO.File]::ReadAllBytes($ProfileTxt)) $Tag))"
    Write-Host "stack_probe.bin present: $(Test-Path -LiteralPath $Out)"
    Write-Host "install recorded: $(Test-Path -LiteralPath $StateFile)"
  }
}
