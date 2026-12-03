# Una sesión observe-only en el slot ocupado · Windows

**Estado: procedimiento propuesto, instalación pendiente de autorización expresa de GE-154 y del propietario.** Sólo los bloques 1 y 2 son de preparación. El inventario revisado identifica el motor en subsdk4; la prueba suspende temporalmente ese motor. No usar subsdk5/6. Antes de autorizar, confirmar que esta emuMMC carga efectivamente el motor desde esa ruta con el NPDM vigente, copia JKSV comprobada, copia completa de los mods fuera de la SD, y endpoint sys-botbase existente y probado en la LAN privada de esa consola. Ni un nombre de archivo ni el prefijo del hash acreditan por sí solos la carga.

El IPS de GrooveHT3 permanece activo: cambia datos de casillas de world1 col9 en main+0xAE0B00..0xAE0B28, fuera de las 93 firmas de código. Durante B faltará el comportamiento que añadía el motor. Permanecer en la pantalla de título; no entrar en la columna, confirmar casillas, cargar niveles ni guardar. Si el título no llega a reposo, pasar a la restauración. Dejar el Recorder y el NPDM intactos.

## 1. Preparación en el PC

PowerShell. Continuar en la misma ventana. Cambiar E: y la ruta del informe privado para esta máquina. El directorio de trabajo debe estar en un disco local del PC, fuera de la SD. Verificar la letra, volumen y carpeta del título contra el inventario antes de cada acceso. Apagar por completo la Switch antes de extraer o insertar la tarjeta.

```powershell
$ErrorActionPreference = 'Stop'
$sd = 'E:\'
$report = Get-Content -LiteralPath "$HOME\Downloads\compat_report.json" -Raw | ConvertFrom-Json
$orig = ([string]$report.modules.subsdk4.sha256).ToLowerInvariant()
if ($orig -notmatch '^db172f3c[0-9a-f]{56}$') { throw 'Falta el SHA completo revisado del motor' }
$obs = 'e949686daa4e75fda345727b659c50fab4b6780279a8a4cd01d168c179b4531e'
$zip = "$HOME\Downloads\GE151-observe-only-fase1b-revision.zip"
function Digest($p) { (Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash.ToLowerInvariant() }
function RequireHash($p,$expected) { if ((Digest $p) -ne $expected) { throw "Hash inesperado: $p" } }
RequireHash $zip '0ac7c3ab5488a5dbc113b48eefa58f8e412429740e2681099c99427b868b839a'
$work = Join-Path $HOME ('GE151-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
$kit = Join-Path $work 'kit'
Expand-Archive -LiteralPath $zip -DestinationPath $kit
$src = Join-Path $kit 'build\GrooveHT3.nso'
RequireHash $src $obs
RequireHash "$kit\build-manifest.json" '074fd4751174c02069ef50c8b19e24fe90be85046c4c613d8e7eb54ca710c7f0'
py -3 -m venv "$work\venv"
if ($LASTEXITCODE) { throw 'venv' }
$py = "$work\venv\Scripts\python.exe"
& $py -m pip install pyelftools==0.33 lz4==4.4.5
if ($LASTEXITCODE) { throw 'dependencias' }
& $py "$kit\tools\verify_engine_artifacts.py" $kit
if ($LASTEXITCODE) { throw 'ELF/NSO' }
```

## 2. Respaldo del slot y evidencia A

Con el juego habitual comprobar arranque del título; cerrar y apagar. En el PC:

```powershell
$exefs = Join-Path $sd 'atmosphere\contents\0100D9F01D474000\exefs'
$slot = Join-Path $exefs 'subsdk4'
$bak = Join-Path $work 'subsdk4.original'
RequireHash $slot $orig
[IO.File]::Copy($slot,$bak,$false)
RequireHash $bak $orig
function TreeInventory($root) {
    Get-ChildItem -LiteralPath $root -File -Recurse -Force | ForEach-Object {
        ($_.FullName.Substring($root.Length) + ' ' + (Digest $_.FullName))
    } | Sort-Object
}
$before = @(TreeInventory $exefs)
$patches = Join-Path $sd 'atmosphere\exefs_patches'
$groove = Join-Path $sd 'groove'
$ipsA = @(TreeInventory $patches)
$grooveA = @(TreeInventory $groove)
if ($grooveA.Count -ne 27 -or -not ($ipsA -match ' 2aff392f7ade9e699efa2f008d3bdb31581c19feb72f9a05daf7e2f1767a93f6$')) { throw 'Base distinta de la revisada' }
$ipsA | Set-Content "$work\ips-antes.txt"
$grooveA | Set-Content "$work\groove-antes.txt"
$before | Set-Content "$work\exefs-antes.txt"
@($slot,$orig,$obs,$bak) | Set-Content "$work\restauracion.txt"
Write-Output $work
```

Conservar el directorio impreso, el ZIP y el respaldo aunque se cierre PowerShell. Si cambia la letra de unidad, verificar la tarjeta y recalcular las rutas antes de continuar. Contrastar también los IPS activos con el inventario --detail y guardar el inventario completo de groove/ (27 archivos legacy en la copia revisada). **Parar aquí hasta recibir autorización para esta sustitución concreta.**

## 3. Sustitución temporal, sólo después de autorización

Tarjeta offline. El siguiente bloque deja un intervalo breve en que falta subsdk4. Si hay una interrupción, no arrancar: aplicar la recuperación del paso 5. No guardar archivos .bak u otros módulos dentro de ExeFS.

```powershell
RequireHash $bak $orig
RequireHash $slot $orig
RequireHash $src $obs
if (Compare-Object $before @(TreeInventory $exefs)) { throw 'ExeFS ha cambiado' }
[IO.File]::Delete($slot)
[IO.File]::Copy($src,$slot,$false)
RequireHash $slot $obs
```

Expulsar de forma segura, insertar con la consola apagada y abrir Groove una sola vez en la emuMMC revisada.

## 4. Una lectura del observador

En el PC, en la misma LAN privada y sin suspender ni reiniciar el título, ejecutar:

```powershell
$ip = Read-Host 'IP privada de esta Switch'
& $py "$kit\tools\read_observe_result.py" $kit $ip 1> "$work\lectura.tmp" 2> "$work\error.txt"
if ($LASTEXITCODE -eq 0) {
    Move-Item -LiteralPath "$work\lectura.tmp" -Destination "$work\lectura.json"
    $r = Get-Content "$work\lectura.json" -Raw | ConvertFrom-Json
    $r
    'Primer offset: 0x{0:X}' -f [long]$r.first_mismatch
} else { Get-Content "$work\error.txt" }
```

El lector valida identidad, módulo y RX, devuelve dos muestras iguales y tiene un límite total de 90 s. No hay PID verificable. Si se reinició el título, descartar la sesión. Con un JSON válido, status=3 con checked=93 acredita ejecución y finalización del observador con discrepancias. Status=4 con checked=93 y mismatches=0 acredita coincidencia durante hkMain. Un 1/2 indica que hkMain terminó antes de revisar las firmas. Conservar el error si no hubo JSON válido. En todos los casos retirar el observador.

## 5. Restauración y control final

Cerrar Groove, apagar la consola y verificar la tarjeta en el PC. Si PowerShell se cerró, recuperar las rutas del paso 2, el SHA original del informe y el SHA del observador del paso 1. Recuperar $before, $ipsA y $grooveA con Get-Content de exefs-antes.txt, ips-antes.txt y groove-antes.txt respectivamente. El bloque es válido también si la copia se interrumpió antes de crear el destino.

```powershell
RequireHash $bak $orig
if (Test-Path -LiteralPath $slot) {
    $current = Digest $slot
    if ($current -eq $obs) { [IO.File]::Delete($slot) }
    elseif ($current -ne $orig) { throw 'Contenido desconocido o copia parcial: preservar tarjeta y respaldo; no arrancar ni borrar' }
}
if (-not (Test-Path -LiteralPath $slot)) { [IO.File]::Copy($bak,$slot,$false) }
RequireHash $slot $orig
if (Compare-Object $before @(TreeInventory $exefs)) { throw 'Diferencia en ExeFS: revisar antes de arrancar' }
if (Compare-Object $ipsA @(TreeInventory $patches)) { throw 'Diferencia en IPS' }
if (Compare-Object $grooveA @(TreeInventory $groove)) { throw 'Diferencia en groove/' }
```

Verificar de nuevo inventario de IPS y groove/ contra A. Con discrepancias conservar evidencia y detenerse. Tras expulsar la SD, arrancar con el conjunto original y confirmar la pantalla de título. Compartir en privado lectura.json (o error.txt), el resultado del control final y la coincidencia del SHA de subsdk4. No adjuntar el motor, la partida ni la IP.

## Qué discrepancias se pueden atribuir

Desde el checkout de este PR en Windows, `py -3 tools/observe_recorder_overlap.py "$HOME\Downloads\compat_report.json"` cruza las ventanas de dos instrucciones con las direcciones detectadas del Recorder y seis sitios nominales de la revisión a190d14. Los seis offsets de firmas, en orden del observador, son 0x514D70 (wait, 10), 0x139140 (playBgm, 20), 0x5153A0 (appendThread, 23), 0x217960 (hoop, 31), 0x4D9DC0 (queuePreload, 44) y 0x4DAA70 (getScene, 46). El inventario y la revisión de fuente son evidencias distintas. Las 28 funciones llamadas por el motor que interceptaría el Recorder no equivalen a 28 discrepancias en esta tabla. La ejecución y el orden efectivos decidirán el resultado.

El registro contiene sólo el número de discrepancias y el **primer** offset en orden de recorrido. Un primer offset incluido en el cruce es compatible con intervención de Orochi; no acredita la causa ni identifica las demás. Uno fuera del cruce queda sin explicar. No ocultar discrepancias ni recalificar el estado 3 como 4. No desactivar Orochi para obtener otro resultado.
