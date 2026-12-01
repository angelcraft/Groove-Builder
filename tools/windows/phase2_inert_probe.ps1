<#
GE-154 phase 2 (Grok): RAM-only INERT stack probe. Install / Collect (sys-botbase) / Restore / Status.
Phase 3 (-Profile AB): the same module transaction for the reviewed volatile A/B NSO (pinned below). In AB mode
groove-diag must be ABSENT at Install and again at Restore (GE-155 diag-install/diag-uninstall own it; this script
never touches it), sys-botbase is not needed, Collect is refused, and the state lives in a NEW folder
(%USERPROFILE%\GrooveCompat\phase3-ab) so the phase-2 backup is kept untouched.
  AB Install : .\phase2_inert_probe.ps1 -Profile AB -Action Install -Sd E:\ -Module <kit>\build\GrooveHT3.nso -CompatReport <compat_report.json> -ExternalCopy <full SD copy> -ConsoleOff
  AB Restore : .\phase2_inert_probe.ps1 -Profile AB -Action Restore -Sd E:\ -ConsoleOff      (after GE-155 diag-uninstall)
The probe writes NOTHING to the SD card. The only file this script ever changes is
  <SD>\atmosphere\contents\0100D9F01D474000\exefs\subsdk4
(replaced by the probe; the original is backed up on the PC and restored byte-for-byte). It never creates, edits or
deletes any directory, never deletes anything recursively, and never touches exefs_patches (IPS), main.npdm, other
subsdkN, <SD>\groove, <SD>\groove-diag or saves: those trees are inventoried (SHA-256 of every file) before and must
be identical afterwards. sys-botbase must ALREADY be installed and running as a sysmodule; this script only checks
that it is present on the SD and never installs it.

Before Install: console fully powered off, JKSV backup of the Groove save verified, full copy of the SD mods on the PC.
  Install : .\phase2_inert_probe.ps1 -Action Install -Sd E:\ -Probe <kit>\build\GrooveHT3.nso -CompatReport <compat_report.json> -ExternalCopy <full SD copy on the PC> -ConsoleOff
  Collect : .\phase2_inert_probe.ps1 -Action Collect -Kit <kit> -Python <venv>\Scripts\python.exe -Ip 192.168.x.y
  Restore : .\phase2_inert_probe.ps1 -Action Restore -Sd E:\ -ConsoleOff
  Status  : .\phase2_inert_probe.ps1 -Action Status  -Sd E:\
State and backup: -StateDir (default $env:USERPROFILE\GrooveCompat\phase2-ram); local and private, never upload it.
-TestMockSd is for offline tests only: it accepts a non-removable folder that contains a .groove-mock-sd file.
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)][ValidateSet('Install', 'Collect', 'Restore', 'Status')][string]$Action,
  [string]$Sd,
  [ValidateSet('Probe', 'AB')][string]$Profile = 'Probe',
  [Alias('Module')][string]$Probe,
  [string]$CompatReport,
  [string]$ExternalCopy,
  [string]$Kit,
  [string]$Python,
  [string]$Ip,
  [switch]$ConsoleOff,
  [switch]$TestMockSd,
  [string]$StateDir = $(if ($env:USERPROFILE) { [IO.Path]::Combine($env:USERPROFILE, 'GrooveCompat', 'phase2-ram') } else { '' })
)
$ErrorActionPreference = 'Stop'
if ($Profile -eq 'AB' -and -not $PSBoundParameters.ContainsKey('StateDir') -and $env:USERPROFILE) {
  $StateDir = [IO.Path]::Combine($env:USERPROFILE, 'GrooveCompat', 'phase3-ab') }
$Title = '0100D9F01D474000'
$ProbeSha = '14f6d8f9e8ff1be4bd6877b4882a8e48b022d9c0e2af7bd3871e05acd81eacf8'          # SHA-256 of the private probe NSO (build\GrooveHT3.nso of the reviewed kit)
$AbSha = '032d94c61c4a642472ba57bb700b8c1f104cbe013c674acdf23438e70f470a65'             # SHA-256 of the private volatile A/B NSO (ELF a965d565...)
$Pin = if ($Profile -eq 'AB') { $AbSha } else { $ProbeSha }
$What = if ($Profile -eq 'AB') { 'A/B module' } else { 'probe' }
$OriginalSha = 'db172f3cf0deeab7fc14aaa4fd8a4ff9ad423232bba37618d0e94cbceac5dd5c'  # reviewed engine in subsdk4 (GE-154)
$BotbaseTid = '430000000000000B'      # sys-botbase sysmodule title id (checked, never installed)
function Fail([string]$m) { Write-Host "ABORT: $m" -ForegroundColor Red; exit 2 }
function Sha([string]$p) { (Get-FileHash -Algorithm SHA256 -LiteralPath $p).Hash.ToLowerInvariant() }
function Tree([string]$root) {
  $o = [ordered]@{}
  if (Test-Path -LiteralPath $root) {
    Get-ChildItem -LiteralPath $root -File -Recurse -Force | Sort-Object FullName | ForEach-Object {
      $o[$_.FullName.Substring($root.Length).TrimStart('\', '/').Replace('/', '\')] = Sha $_.FullName }
  }
  return $o
}
function Norm($x) {  # ordered dictionary from a dictionary or a JSON object
  $o = [ordered]@{}
  if ($null -eq $x) { return $o }
  if ($x -is [System.Collections.IDictionary]) { foreach ($k in $x.Keys) { $o[[string]$k] = $x[$k] } }
  else { foreach ($p in $x.PSObject.Properties) { $o[$p.Name] = $p.Value } }
  return $o
}
function SameTree($a, $b) {
  $a = Norm $a; $b = Norm $b
  if ($a.Count -ne $b.Count) { return $false }
  foreach ($k in $a.Keys) { if (-not $b.Contains($k) -or $a[$k] -ne $b[$k]) { return $false } }
  return $true
}
function J([string]$root) { $r = $root; foreach ($s in $args) { foreach ($part in ($s -split '\\')) { $r = [IO.Path]::Combine($r, $part) } }; return $r }
function IsPrefixOf([string]$part, [string]$full) {
  $p = [IO.File]::ReadAllBytes($part); $f = [IO.File]::ReadAllBytes($full)
  if ($p.Length -ge $f.Length) { return $false }
  for ($i = 0; $i -lt $p.Length; $i++) { if ($p[$i] -ne $f[$i]) { return $false } }
  return $true
}
function SdPaths {
  if (-not $Sd) { Fail '-Sd is required' }
  $root = (Resolve-Path -LiteralPath $Sd).Path
  if ($TestMockSd) {
    if (-not (Test-Path -LiteralPath (J $root '.groove-mock-sd'))) { Fail '-TestMockSd needs a .groove-mock-sd marker' }
  } else {
    if ($root -notmatch '^[A-Za-z]:\\$') { Fail "-Sd must be a drive root such as E:\ (got $root)" }
    $vol = Get-Volume -DriveLetter $root[0]
    if ($vol.DriveType -ne 'Removable' -or @('FAT32', 'exFAT') -notcontains $vol.FileSystem) {
      Fail "$root is not a removable FAT32/exFAT volume ($($vol.DriveType) $($vol.FileSystem)); wrong drive?" }
  }
  foreach ($d in 'atmosphere', 'Nintendo', "atmosphere\contents\$Title\exefs") {
    if (-not (Test-Path -LiteralPath (J $root $d) -PathType Container)) { Fail "missing $d on $root (wrong card?)" } }
  $exefs = J $root "atmosphere\contents\$Title\exefs"
  return [ordered]@{ root = $root; exefs = $exefs; slot = (J $exefs 'subsdk4')
    trees = [ordered]@{ exefs = $exefs; patches = (J $root 'atmosphere\exefs_patches'); groove = (J $root 'groove'); diag = (J $root 'groove-diag') } }
}
function VolumeId([string]$root) {
  if ($TestMockSd) { return 'mock:' + (Sha (J $root '.groove-mock-sd')) }
  $v = Get-Volume -DriveLetter $root[0]
  return ('{0}|{1}|{2}' -f $v.UniqueId, $v.FileSystem, $v.Size)
}
function Snapshot($P) { $s = [ordered]@{}; foreach ($k in $P.trees.Keys) { $s[$k] = Tree $P.trees[$k] }; return $s }
function Botbase($root) {
  $b = J $root "atmosphere\contents\$BotbaseTid"
  return [ordered]@{ exefs = (Test-Path -LiteralPath (J $b 'exefs.nsp')); boot2 = (Test-Path -LiteralPath (J $b 'flags\boot2.flag')) }
}
function CheckAfter($P, $before, [string]$slotExpected, [switch]$SkipDiag) {
  $now = Snapshot $P
  $before = Norm $before
  foreach ($k in $P.trees.Keys) {
    if ($SkipDiag -and $k -eq 'diag') { continue }  # Status only, AB profile: groove-diag belongs to GE-155 meanwhile
    $ref = Norm $before[$k]
    if ($k -eq 'exefs') { if ($slotExpected) { $ref['subsdk4'] = $slotExpected } else { $ref.Remove('subsdk4') } }
    if (-not (SameTree $now[$k] $ref)) { return "tree '$k' differs from the recorded inventory" }
  }
  return $null
}
if (-not $StateDir) { Fail '-StateDir is required on this system' }
$State = J $StateDir 'state.json'
$Backup = J $StateDir 'subsdk4.original'
function SaveState($s) { New-Item -ItemType Directory -Force -Path $StateDir | Out-Null; $s | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $State -Encoding UTF8 }

switch ($Action) {
  'Install' {
    if (-not $ConsoleOff) { Fail 'power the Switch off completely, take the card out, then pass -ConsoleOff' }
    if ($Pin -notmatch '^[0-9a-f]{64}$' -or $Pin -eq $OriginalSha -or $ProbeSha -eq $AbSha) { Fail "this script copy has no valid pinned $What SHA-256" }
    if (Test-Path -LiteralPath $State) { Fail "an install is already recorded in $State; run -Action Restore first" }
    if (Test-Path -LiteralPath $Backup) { Fail "$Backup already exists; move it away (keep it!) before a new install" }
    if (-not $CompatReport) { Fail '-CompatReport <compat_report.json> is required (reviewed inventory of this SD)' }
    $rep = (Get-Content -LiteralPath $CompatReport -Raw | ConvertFrom-Json).modules.subsdk4
    $orig = $OriginalSha
    if (([string]$rep.sha256).ToLowerInvariant() -ne $orig -or $rep.slot -ne 'subsdk4' -or $rep.groove_engine -ne $true) {
      Fail "compat report does not describe the reviewed engine $orig in subsdk4" }
    if (-not $ExternalCopy) { Fail '-ExternalCopy <folder with a full copy of this SD on the PC> is required' }
    if (-not $Probe -or -not (Test-Path -LiteralPath $Probe) -or (Sha $Probe) -ne $Pin) { Fail "-Probe/-Module must be the reviewed $What NSO (SHA-256 $Pin)" }
    $P = SdPaths
    $ext = (Resolve-Path -LiteralPath $ExternalCopy).Path
    if ($ext.StartsWith($P.root, [StringComparison]::OrdinalIgnoreCase)) { Fail '-ExternalCopy must not be on the SD card' }
    $extSlot = J $ext "atmosphere\contents\$Title\exefs\subsdk4"
    if (-not (Test-Path -LiteralPath $extSlot) -or (Sha $extSlot) -ne $orig) { Fail "external copy has no verified subsdk4 ($extSlot)" }
    $bb = Botbase $P.root
    if ($Profile -eq 'AB') {
      if (Test-Path -LiteralPath $P.trees.diag) { Fail 'groove-diag already exists on the SD; GE-155 needs it absent before the A/B install (keep it, do not delete it by hand)' }
    } elseif (-not $bb.exefs) { Fail "sys-botbase not found (atmosphere\contents\$BotbaseTid\exefs.nsp); install and test it yourself first" }
    if (-not (Test-Path -LiteralPath $P.slot)) { Fail 'exefs\subsdk4 is missing; this SD is not the reviewed state' }
    $cur = Sha $P.slot
    if ($cur -ne $orig) { Fail "exefs\subsdk4 is $cur, not the reviewed engine $orig" }
    if ((Get-Item -LiteralPath $P.slot).Length -ne [long]$rep.bytes) { Fail 'subsdk4 size differs from the compat report' }
    $volume = VolumeId $P.root
    $before = Snapshot $P
    SaveState ([ordered]@{ version = 2; phase = 'backing-up'; when = (Get-Date).ToString('s'); sd = $P.root; volume = $volume; external_copy = $ext; original_sha256 = $orig; probe_sha256 = $Pin; profile = $Profile; before = $before })
    [IO.File]::Copy($P.slot, $Backup, $false)
    if ((Sha $Backup) -ne $orig) { Fail 'backup copy does not verify; nothing on the SD was changed' }
    SaveState ([ordered]@{ version = 2; phase = 'installing'; when = (Get-Date).ToString('s'); sd = $P.root; volume = $volume; external_copy = $ext; original_sha256 = $orig; probe_sha256 = $Pin; profile = $Profile; before = $before })
    try {
      [IO.File]::Delete($P.slot)
      [IO.File]::Copy($Probe, $P.slot, $false)
      if ((Sha $P.slot) -ne $Pin) { throw 'installed subsdk4 does not verify' }
    } catch {
      Write-Host "copy failed ($_): rolling back to the original" -ForegroundColor Yellow
      if ((Test-Path -LiteralPath $P.slot) -and (Sha $P.slot) -ne $orig) { [IO.File]::Delete($P.slot) }  # partial/foreign copy
      if (-not (Test-Path -LiteralPath $P.slot)) { [IO.File]::Copy($Backup, $P.slot, $false) }
      if ((Sha $P.slot) -ne $orig) { Fail 'ROLLBACK DID NOT VERIFY: do not boot; keep the card and the backup' }
      Remove-Item -LiteralPath $State
      Fail 'install rolled back; SD holds the original subsdk4 again (backup kept)'
    }
    $diff = CheckAfter $P $before $Pin
    if ($diff) { Fail "$diff; run -Action Restore" }
    SaveState ([ordered]@{ version = 2; phase = 'installed'; when = (Get-Date).ToString('s'); sd = $P.root; volume = $volume; external_copy = $ext; original_sha256 = $orig; probe_sha256 = $Pin; profile = $Profile; before = $before })
    Write-Host "INSTALLED $What $Pin (original $orig backed up to $Backup)" -ForegroundColor Green
    if ($Profile -eq 'AB') { Write-Host 'Next: GE-155 diag-install of the A/B tree, then diag-status. Eject the card safely only after that.' }
    else { Write-Host "sys-botbase on SD: exefs.nsp=$($bb.exefs) boot2.flag=$($bb.boot2). Eject the card safely." }
  }
  'Collect' {
    if ($Profile -eq 'AB') { Fail 'Collect is the phase-2 probe reader; A/B logs are collected by GE-155 diag-uninstall --collect-dir' }
    if (-not $Kit -or -not $Python -or -not $Ip) { Fail '-Kit, -Python and -Ip are required' }
    if ((Sha (J $Kit 'build\GrooveHT3.nso')) -ne $ProbeSha) { Fail 'kit NSO is not the reviewed probe' }
    New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
    $stamp = (Get-Date).ToString('yyyyMMdd_HHmmss')
    $bin = J $StateDir "probe_$stamp.bin"; $json = J $StateDir "probe_$stamp.json"
    & $Python (J $Kit 'tools\read_probe_result.py') $Kit $Ip --out $bin --json $json
    $rc = $LASTEXITCODE
    $meaning = @{ 0 = 'PASS-MEASURED (not an automatic phase-3 GO)'; 1 = 'STOP'; 2 = 'MALFORMED block'; 3 = 'INCONCLUSIVE'; 4 = 'capture rejected' }[$rc]
    Write-Host "collector exit $rc = $meaning" -ForegroundColor Cyan
    if (Test-Path -LiteralPath $bin) { Write-Host "saved $bin  SHA-256 $(Sha $bin)" }
    exit $rc
  }
  'Restore' {
    if (-not $ConsoleOff) { Fail 'power the Switch off completely, take the card out, then pass -ConsoleOff' }
    if (-not (Test-Path -LiteralPath $State)) { Fail "no install recorded in $State" }
    $st = Get-Content -LiteralPath $State -Raw | ConvertFrom-Json
    $stProfile = if ($st.profile) { [string]$st.profile } else { 'Probe' }
    if ($stProfile -ne $Profile) { Fail "the recorded install is profile $stProfile; rerun with -Profile $stProfile" }
    if ($st.probe_sha256 -ne $Pin) { Fail 'recorded module SHA differs from this script pin; not touching the card' }
    $P = SdPaths
    if ($Profile -eq 'AB' -and (Test-Path -LiteralPath $P.trees.diag)) { Fail 'groove-diag is still on the SD: run GE-155 diag-uninstall (with --collect-dir) first; nothing changed' }
    if ((VolumeId $P.root) -ne $st.volume) { Fail 'this is not the card recorded at Install (volume id differs); not touching it' }
    if ((Sha $Backup) -ne $st.original_sha256) { Fail 'PC backup does not verify; do not boot; keep the card' }
    $cur0 = if (Test-Path -LiteralPath $P.slot) { Sha $P.slot } else { $null }
    $pre = CheckAfter $P $st.before $cur0
    if ($pre) { Fail "$pre (checked BEFORE restoring; nothing changed). Keep evidence, do not boot" }
    if (Test-Path -LiteralPath $P.slot) {
      $cur = Sha $P.slot
      if ($cur -eq $st.probe_sha256) { [IO.File]::Delete($P.slot) }
      elseif ($cur -eq $st.original_sha256) { }
      elseif ($st.phase -eq 'installing' -and $Probe -and (Sha $Probe) -eq $st.probe_sha256 -and (IsPrefixOf $P.slot $Probe)) {
        Write-Host 'partial probe copy found (interrupted install): removing it' -ForegroundColor Yellow; [IO.File]::Delete($P.slot) }
      else { Fail "exefs\subsdk4 is ${cur}: neither probe nor original (pass -Probe/-Module if an install was interrupted). Not touching it" }
    }
    if (-not (Test-Path -LiteralPath $P.slot)) { [IO.File]::Copy($Backup, $P.slot, $false) }
    if ((Sha $P.slot) -ne $st.original_sha256) { Fail 'restored subsdk4 does not verify' }
    $diff = CheckAfter $P $st.before $st.original_sha256
    if ($diff) { Fail "$diff; keep evidence, do not boot" }
    Move-Item -LiteralPath $State -Destination ($State + '.restored-' + (Get-Date).ToString('yyyyMMdd_HHmmss'))
    Write-Host "RESTORED: subsdk4 = original $($st.original_sha256); exefs, exefs_patches, groove identical to before; groove-diag $(if ($Profile -eq 'AB') { 'absent' } else { 'identical' })" -ForegroundColor Green
    Write-Host "The PC backup $Backup is kept; delete it yourself only after a normal boot."
  }
  'Status' {
    $P = SdPaths
    $cur = if (Test-Path -LiteralPath $P.slot) { Sha $P.slot } else { 'absent' }
    $st = if (Test-Path -LiteralPath $State) { Get-Content -LiteralPath $State -Raw | ConvertFrom-Json } else { $null }
    $kind = if ($cur -eq $ProbeSha) { 'PROBE' } elseif ($cur -eq $AbSha) { 'A/B MODULE' } elseif ($st -and $cur -eq $st.original_sha256) { 'ORIGINAL' } elseif ($cur -eq $OriginalSha) { 'ORIGINAL (reviewed, no state)' } else { 'UNKNOWN' }
    Write-Host "subsdk4: $cur ($kind)"
    Write-Host "recorded state: $(if ($st) { $st.phase } else { 'none' })"
    Write-Host "profile: $Profile; state dir: $StateDir; groove-diag present: $(Test-Path -LiteralPath $P.trees.diag)"
    $bb = Botbase $P.root; Write-Host "sys-botbase on SD: exefs.nsp=$($bb.exefs) boot2.flag=$($bb.boot2)"
    if ($st) {
      $exp = if ($cur -eq $st.probe_sha256) { $st.probe_sha256 } else { $st.original_sha256 }
      $diff = CheckAfter $P $st.before $exp -SkipDiag:($Profile -eq 'AB')
      Write-Host "other trees vs recorded inventory$(if ($Profile -eq 'AB') { ' (groove-diag excluded: GE-155 diag-status)' }): $(if ($diff) { $diff } else { 'identical' })"
    }
  }
}
