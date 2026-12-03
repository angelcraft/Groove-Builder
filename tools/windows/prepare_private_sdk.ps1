<#
  prepare_private_sdk.ps1 - Groove-Builder GE-152 (Grok)
  Prepara una imagen plana PRIVADA del modulo ExeFS "sdk" retail de Rhythm Heaven Groove
  (title 0100D9F01D474000, main build 03FF4A3B...) para la cota de pila del motor.

  Que hace (solo lectura del origen; escribe solo en -OutDir):
    1. Busca ficheros "sdk" (NSO0) junto a un "main" retail con build-id 03FF4A3BEC96BDE3, o usa -SdkPath.
       Descarta atmosphere\contents\...\exefs: ahi solo hay overrides modificados, no el ExeFS retail.
    2. Comprueba que el "main" hermano aplana EXACTAMENTE a la imagen fijada (SHA-256 6b2f77bf...).
       Asi se demuestra que esa carpeta es el ExeFS retail sin parches.
    3. Descarga tools/nso_flatten.py fijado al commit 10d59d1 y verifica su SHA-256.
    4. Aplana sdk -> %USERPROFILE%\GroovePrivate\sdk.img, y verifica MOD0 y los simbolos nn::fs/nn::os que usa el motor.
    5. Imprime los SHA-256 y crea sdk.img.zip para adjuntarlo en el chat privado.

  Uso (PowerShell, desde cualquier carpeta):
    powershell -ExecutionPolicy Bypass -File .\prepare_private_sdk.ps1
    powershell -ExecutionPolicy Bypass -File .\prepare_private_sdk.ps1 -SdkPath "D:\dump\exefs\sdk"
    powershell -ExecutionPolicy Bypass -File .\prepare_private_sdk.ps1 -SearchRoots "E:\switch\nxdumptool","$env:USERPROFILE\Desktop"

  ENVIAR solo: sdk.img.zip (o sdk.img) y sdk.img.sha256.txt.
  NO ENVIAR nunca: prod.keys / title.keys / dev.keys, NSP/XCI/NCA, main ni main.img, romfs, partidas guardadas,
  PRODINFO u otros ficheros de la consola, la carpeta completa del dump ni capturas de las claves.
#>
[CmdletBinding()]
param(
  [string]$SdkPath = "",
  [string[]]$SearchRoots = @(),
  [string]$OutDir = (Join-Path $env:USERPROFILE "GroovePrivate"),
  [switch]$InstallLz4,
  [switch]$NoZip
)
$ErrorActionPreference = "Stop"
$Commit = "10d59d1190d1f042bd6cf13682f6348b16cb6ca7"
$FlattenUrl = "https://raw.githubusercontent.com/angelcraft/Groove-Builder/$Commit/tools/nso_flatten.py"
$FlattenSha = "C036FD09572868952C72D306E2A26F0F80DFCFE3201C4FF07E42E23DC940799C"
$MainFlatSha = "6b2f77bfb3111ebb58b5554254a8a5564384db2f91e081b1bc498191cbd734c5"
$MainBuildPrefix = "03FF4A3BEC96BDE3"
$Symbols = @(
  "_ZN2nn2fs10CreateFileEPKcl", "_ZN2nn2fs10DeleteFileEPKc", "_ZN2nn2fs10RenameFileEPKcS2_",
  "_ZN2nn2fs11GetFileSizeEPlNS0_10FileHandleE", "_ZN2nn2fs11MountSdCardEPKc",
  "_ZN2nn2fs12GetEntryTypeEPNS0_18DirectoryEntryTypeEPKc", "_ZN2nn2fs15CreateDirectoryEPKc",
  "_ZN2nn2fs8OpenFileEPNS0_10FileHandleEPKci", "_ZN2nn2fs8ReadFileENS0_10FileHandleElPvm",
  "_ZN2nn2fs9CloseFileENS0_10FileHandleE", "_ZN2nn2fs9FlushFileENS0_10FileHandleE",
  "_ZN2nn2fs9WriteFileENS0_10FileHandleElPKvmRKNS0_11WriteOptionE",
  "_ZN2nn2os13GetSystemTickEv", "_ZN2nn2os16GetCurrentThreadEv",
  "_ZN2nn2os11GetTlsValueENS0_7TlsSlotE", "_ZN2nn2os20InitializeLightEventEPNS0_14LightEventTypeEbNS0_14EventClearModeE"
)

function Say($m) { Write-Host $m }
function Fail($m) { Write-Host "ERROR: $m" -ForegroundColor Red; exit 1 }
function Sha($p) { (Get-FileHash -Algorithm SHA256 -LiteralPath $p).Hash }
function Head($p, $n) {
  $fs = [System.IO.File]::OpenRead($p)
  try { $b = New-Object byte[] $n; [void]$fs.Read($b, 0, $n); return ,$b } finally { $fs.Dispose() }
}
function IsNso($p) { $h = Head $p 4; return ([System.Text.Encoding]::ASCII.GetString($h) -eq "NSO0") }
function BuildId($p) { $h = Head $p 0x60; return (($h[0x40..0x5F] | ForEach-Object { $_.ToString("X2") }) -join "") }
function U32($b, $o) { return [BitConverter]::ToUInt32($b, $o) }
function InGitTree($dir) {
  $d = [System.IO.DirectoryInfo]$dir
  while ($d -ne $null) { if (Test-Path -LiteralPath (Join-Path $d.FullName ".git")) { return $true }; $d = $d.Parent }
  return $false
}

# --- 0. Python y lz4
$Py = $null
foreach ($c in @(@("py", "-3"), @("python"))) {
  try { & $c[0] $c[1..9] --version *> $null; if ($LASTEXITCODE -eq 0) { $Py = $c; break } } catch { }
}
if (-not $Py) { Fail "No encuentro Python 3. Instala: winget install -e --id Python.Python.3.13" }
function RunPy([string[]]$ArgList) { $exe = $Py[0]; $pre = @($Py | Select-Object -Skip 1); & $exe @pre @ArgList }
RunPy @("-c", "import lz4.block") *> $null
if ($LASTEXITCODE -ne 0) {
  if ($InstallLz4) { RunPy @("-m", "pip", "install", "--user", "lz4"); if ($LASTEXITCODE -ne 0) { Fail "pip install lz4 fallo" } }
  else { Fail "Falta el paquete lz4. Ejecuta de nuevo con -InstallLz4 (equivale a: py -3 -m pip install --user lz4)" }
}

# --- 1. Carpeta privada fuera de git
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$OutDir = (Resolve-Path -LiteralPath $OutDir).Path
if (InGitTree $OutDir) { Fail "$OutDir esta dentro de un repositorio git. Usa una carpeta privada fuera de cualquier checkout." }
Say "Carpeta privada: $OutDir"

# --- 2. Localizar el sdk retail
function Check-Candidate($sdk) {
  $r = [ordered]@{ Path = $sdk; Ok = $false; Why = ""; MainBuild = "" }
  if ($sdk -match "[\\/]atmosphere[\\/]contents[\\/]") { $r.Why = "override de Atmosphere (no retail)"; return $r }
  if (-not (IsNso $sdk)) { $r.Why = "no es NSO0"; return $r }
  $main = Join-Path (Split-Path -Parent $sdk) "main"
  if (-not (Test-Path -LiteralPath $main)) { $r.Why = "no hay 'main' en la misma carpeta ExeFS"; return $r }
  if (-not (IsNso $main)) { $r.Why = "el 'main' hermano no es NSO0"; return $r }
  $r.MainBuild = BuildId $main
  if (-not $r.MainBuild.StartsWith($MainBuildPrefix)) { $r.Why = "main build-id $($r.MainBuild.Substring(0,16)) != 03FF4A3B..."; return $r }
  $r.Ok = $true; $r.Why = "ExeFS con main 03FF4A3B"; return $r
}
$cands = @()
if ($SdkPath) {
  if (-not (Test-Path -LiteralPath $SdkPath)) { Fail "No existe: $SdkPath" }
  $cands += Check-Candidate (Resolve-Path -LiteralPath $SdkPath).Path
} else {
  if ($SearchRoots.Count -eq 0) {
    $SearchRoots = @((Join-Path $env:USERPROFILE "Desktop"), (Join-Path $env:USERPROFILE "Documents"), (Join-Path $env:USERPROFILE "Downloads"))
    Get-PSDrive -PSProvider FileSystem | ForEach-Object {
      foreach ($s in @("switch\nxdumptool", "nxdumptool")) { $p = Join-Path $_.Root $s; if (Test-Path -LiteralPath $p) { $SearchRoots += $p } }
    }
  }
  foreach ($root in $SearchRoots) {
    if (-not (Test-Path -LiteralPath $root)) { continue }
    Say "Buscando 'sdk' en $root ..."
    Get-ChildItem -LiteralPath $root -Recurse -File -Filter "sdk" -ErrorAction SilentlyContinue |
      Where-Object { $_.Name -ceq "sdk" } | ForEach-Object { $cands += Check-Candidate $_.FullName }
  }
}
if ($cands.Count -eq 0) {
  Fail ("No hay ningun fichero 'sdk'. Extrae el ExeFS retail de TU copia legal (ver opciones al final de este script) " +
        "y vuelve a ejecutar con -SdkPath <carpeta exefs>\sdk")
}
Say ""
$cands | ForEach-Object { "{0,-5} {1}  [{2}]" -f $(if ($_.Ok) { "OK" } else { "NO" }), $_.Path, $_.Why } | ForEach-Object { Say $_ }
$ok = @($cands | Where-Object { $_.Ok })
if ($ok.Count -eq 0) { Fail "Ningun candidato valido. El sdk debe estar en el MISMO ExeFS que el main retail 03FF4A3B." }
$distinct = @($ok | ForEach-Object { Sha $_.Path } | Sort-Object -Unique)
if ($distinct.Count -gt 1) { Fail "Hay varios sdk validos con hashes distintos; elige uno con -SdkPath." }
$Sdk = $ok[0].Path; $Main = Join-Path (Split-Path -Parent $Sdk) "main"
Say "`nUsando: $Sdk"

# --- 3. nso_flatten.py fijado
$Flatten = Join-Path $OutDir "nso_flatten.py"
Invoke-WebRequest -UseBasicParsing -Uri $FlattenUrl -OutFile $Flatten
if ((Sha $Flatten) -ne $FlattenSha) { Remove-Item -LiteralPath $Flatten; Fail "SHA-256 de nso_flatten.py inesperado; no se ejecuta." }
Say "nso_flatten.py @ $($Commit.Substring(0,7)) verificado"

# --- 4. El main hermano debe ser el retail exacto (imagen fijada); la imagen temporal se borra
$tmpMain = Join-Path $OutDir "_verify_main.img"
RunPy @($Flatten, $Main, "-o", $tmpMain)
$mainRc = $LASTEXITCODE
if (Test-Path -LiteralPath $tmpMain) { Remove-Item -LiteralPath $tmpMain -Force }
if ($mainRc -ne 0) { Fail "El main de esa carpeta no es el retail sin parches (SHA de imagen != 6b2f77bf...). Usa el ExeFS de tu dump, no el de la SD modificada." }
Say "main hermano = retail 03FF4A3B (imagen 6b2f77bf...), borrada la imagen temporal"

# --- 5. Aplanar sdk: tamano = fin del segmento mas alto + bss, redondeado a 4 KiB
$h = Head $Sdk 0x100
$end = 0
foreach ($b in @(0x10, 0x20, 0x30)) { $e = (U32 $h ($b + 4)) + (U32 $h ($b + 8)); if ($e -gt $end) { $end = $e } }
$end = $end + (U32 $h 0x3C)
$size = [uint64](([math]::Ceiling($end / 4096.0)) * 4096)
$SdkImg = Join-Path $OutDir "sdk.img"
Say "Aplanando sdk (el aviso de nso_flatten sobre 03FF4A3B es normal: ese build-id es el del main, no el del sdk)"
RunPy @($Flatten, $Sdk, "-o", $SdkImg, "--size", ("0x{0:X}" -f $size), "--expect-sha256=")
if ($LASTEXITCODE -ne 0) { Fail "nso_flatten fallo con el sdk" }

# --- 6. Verificacion de la imagen plana
$img = [System.IO.File]::ReadAllBytes($SdkImg)
$mod0 = U32 $img 4
if ($mod0 + 4 -gt $img.Length -or [System.Text.Encoding]::ASCII.GetString($img, $mod0, 4) -ne "MOD0") { Fail "sdk.img sin cabecera MOD0" }
$txt = [System.Text.Encoding]::ASCII.GetString($img)
$missing = @($Symbols | Where-Object { -not $txt.Contains($_) })
$img = $null; $txt = $null
if ($missing.Count -gt 0) {
  Say "Faltan simbolos exportados que el motor usa:"; $missing | ForEach-Object { Say "  $_" }
  Remove-Item -LiteralPath $SdkImg -Force
  Fail "Esto no es el modulo sdk del juego (o esta incompleto). No envies nada; revisa la carpeta ExeFS."
}
else { Say "Los $($Symbols.Count) simbolos nn::fs/nn::os/TLS/LightEvent estan presentes" }
$sumFile = Join-Path $OutDir "sdk.img.sha256.txt"
@(
  "sdk NSO     $(Sha $Sdk)  $((Get-Item -LiteralPath $Sdk).Length) bytes  build-id $(BuildId $Sdk)",
  "sdk.img     $(Sha $SdkImg)  $((Get-Item -LiteralPath $SdkImg).Length) bytes",
  "main build  $($ok[0].MainBuild)",
  "flatten     nso_flatten.py @ $Commit"
) | Set-Content -Encoding ASCII -LiteralPath $sumFile
Say ""; Get-Content -LiteralPath $sumFile | ForEach-Object { Say $_ }
if (-not $NoZip) {
  $zip = Join-Path $OutDir "sdk.img.zip"
  if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
  Compress-Archive -LiteralPath $SdkImg -DestinationPath $zip
  Say "zip: $zip  ($((Get-Item -LiteralPath $zip).Length) bytes)  SHA-256 $(Sha $zip)"
}
Say ""
Say "ADJUNTA EN EL CHAT PRIVADO: sdk.img.zip (o sdk.img) + sdk.img.sha256.txt  (de $OutDir)"
Say "NO ADJUNTES: claves (prod/title.keys), NSP/XCI/NCA, main/main.img, romfs, partidas, PRODINFO ni la carpeta del dump."
Say "No lo subas a GitHub, Drive publico ni a ningun PR/issue."

<#
  COMO OBTENER EL EXEFS RETAIL (de tu propia copia legal; el ExeFS de la SD con Atmosphere NO sirve):
  A) nxdumptool en la consola: dump del ExeFS del titulo instalado. Si tienes la actualizacion, usa la version
     cuyo main es 03FF4A3B. Copia la carpeta resultante (sdmc:/switch/nxdumptool/... /ExeFS/...) al PC y usa
     -SdkPath "<carpeta>\sdk".
  B) hactoolnet / hactool en el PC, con TUS claves (no las envies):
       hactoolnet -k prod.keys -t pfs0 juego.nsp --outdir nsp
       hactoolnet -k prod.keys -t nca nsp\<nca_programa>.nca --exefsdir exefs
       (actualizacion: anade --basenca <nca_programa_base>)
       hactool -k prod.keys --exefsdir=exefs <nca_programa>.nca
     Despues: -SdkPath ".\exefs\sdk"
  C) Si tu respaldo GrooveCompat contiene un ExeFS completo de tu dump (main, main.npdm, rtld, sdk, subsdk*),
     basta con -SearchRoots "<ruta del respaldo>". La copia de atmosphere\contents\...\exefs solo tiene overrides.
#>
