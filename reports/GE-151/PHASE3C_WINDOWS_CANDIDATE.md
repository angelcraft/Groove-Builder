# Custom Remix C · candidato de prueba para Windows

Preparado para revisión GE-154 del ensayo físico. La autorización específica
de GE-155 está implementada en la rama codex/ge155-phase3c, commit
10f3c5bc767fdcb4aea2f4418edfe211a407b71b, Draft PR #11.
Completar esa revisión antes de escribir en una SD real. Puede ensayarse la
instalación de datos en una carpeta temporal de Windows desde ahora.

El módulo incluido es el mismo NSO validado físicamente en A/B/A, SHA-256
032d94c61c4a642472ba57bb700b8c1f104cbe013c674acdf23438e70f470a65.
C tiene SHA 9b5e6c7dcae95841a6159a48588870fedbbc2a4d908f7f38711079f0f9d765de.
Incluye RING → KAERU → RING, 12 cues y cortes en beats 16/32. C ocupa
la casilla A del diagnóstico (world0,col9,row0). La casilla B queda vacía.

## Evidencia y límites

T10 local del propietario, revisión 1dbe371: 9/9 PASS, incluyendo final,
Quit y Retry antes/después de ambos cambios, barrera y liberación. Archivos
de guardado vacíos. La comparación del blob permite el incremento del
contador nativo al regresar al mapa. Queda pendiente el cotejo JKSV.
Picos observados del harness: main 11840 B, controlador 10256 B,
cues/cortes 208 B. SDK y partes de escena están modelados. Esta evidencia
no mide readiness GPU/recursos en la consola. La primera sesión física
de C comprobará esos cambios.

GE-155 con C: 150 tests / 1520 subtests pasados en Linux; 5 casos del
oráculo C++ del cargador pasados por separado. GUI omitida sin pantalla.
El procedimiento PowerShell actualizado con C está pendiente de ejecución
en Windows. El módulo físico conserva sus bytes originales, sin recompilar.
El ELF incluido tiene SHA 605322d0… y segmentos cotejados con el NSO; no
se afirma igualdad del archivo con el ELF a965d565… de otro kit.

## 1. Verificar el kit fuera de la SD

Abrir PowerShell dentro de la carpeta extraída. Los comandos se ejecutan
en la misma ventana. Elegir un directorio de trabajo nuevo en el PC.

```powershell
$ErrorActionPreference = 'Stop'
$kit = (Get-Location).Path
Get-Content "$kit\SHA256SUMS" | ForEach-Object {
    $parts = $_ -split '  ',2
    $path = Join-Path $kit $parts[1]
    if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $parts[0]) { throw "SHA incorrecto: $path" }
}
$work = Join-Path $HOME ('Groove-C-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
$cli = "$kit\installer\tools\groove_install.py"
$pkg = "$kit\packages\Custom-Remix-C.groove"
function GE155 {
    $raw = py -3 $cli --json @args
    if ($LASTEXITCODE) { throw ($raw -join [Environment]::NewLine) }
    $raw | ConvertFrom-Json
}
Write-Output "Conservar el estado en $work"
```

## 2. Ensayo de datos en el PC

Usar $sd como una carpeta nueva local para este ensayo. Usar un inventario
externo nuevo para cada instalación. El generador de perfil forma parte
del Installer y publica profile.txt al final.

```powershell
$sd = Join-Path $work 'sd-simulada'
New-Item -ItemType Directory -Path $sd | Out-Null
$invDir = Join-Path $work 'inventario-simulado'
$i = GE155 diag-install $pkg --sd $sd --inventory-dir $invDir
$inv = $i.inventory
if ($i.cleanup_pending -or $i.packages.Count -ne 1 -or $i.packages[0].slot -ne 'A') { throw 'Instalación inconclusa' }
$s = GE155 diag-status --sd $sd --inventory $inv --inventory-dir $invDir
$s | ConvertTo-Json -Depth 10
if ($s.profile -ne 'correct' -or $s.gate.journal -or $s.gate.sentinel -or !$s.gate.mutex_file -or
    $s.problems.Count -or $s.inventory.ok.Count -ne 4 -or $s.inventory.missing.Count -or $s.inventory.mismatched.Count) {
    throw 'Árbol de C incorrecto'
}
$r = GE155 diag-uninstall --sd $sd --inventory $inv --inventory-dir $invDir
if (!$r.root_removed -or $r.kept.Count -or $r.cleanup_pending) { throw 'Retirada inconclusa' }
```

## 3. Sesión física después de revisión y autorización

Con la Switch completamente apagada y la SD en el PC, verificar el volumen,
la copia JKSV del usuario correcto y la copia externa actual de mods y datos.
La tarjeta debe corresponder al inventario revisado. groove-diag debe estar
ausente. Si existe, conservarla y revisar su estado e inventario con GE-155.

Ajustar E:, copia y compat_report.json a las rutas reales.
Se utiliza un estado nuevo de C, conservando el respaldo de la sesión A/B.

```powershell
$sd = 'E:\'
$external = 'C:\RUTA\copia-sd-revisada'
$report = 'C:\RUTA\compat_report.json'
$state = Join-Path $work 'module-state'
& "$kit\windows\phase2_inert_probe.ps1" -Profile AB -Action Install -Sd $sd -Module "$kit\module\build\GrooveHT3.nso" -CompatReport $report -ExternalCopy $external -StateDir $state -ConsoleOff
if ($LASTEXITCODE) { throw 'Revisar el estado de instalación del módulo antes de continuar' }
$invDir = Join-Path $work 'inventario-fisico'
$i = GE155 diag-install $pkg --sd $sd --inventory-dir $invDir
$inv = $i.inventory
$inv | Set-Content "$work\inventario-C.txt"
if ($i.cleanup_pending) { throw 'Instalación pendiente' }
$s = GE155 diag-status --sd $sd --inventory $inv --inventory-dir $invDir
$s | ConvertTo-Json -Depth 10 | Set-Content "$work\estado-C-antes.json"
if ($s.profile -ne 'correct' -or $s.gate.journal -or $s.gate.sentinel -or !$s.gate.mutex_file -or
    $s.problems.Count -or $s.inventory.ok.Count -ne 4 -or $s.inventory.missing.Count -or $s.inventory.mismatched.Count) {
    throw 'No arrancar: revisar árbol e inventario'
}
```

Expulsar de forma segura e insertar con la consola apagada. Arrancar la misma
emuMMC, abrir Groove y elegir la casilla A ya validada en la prueba anterior.
El título visible puede conservar el del anfitrión. Comprobar la secuencia
de cuatro cues RING, cuatro KAERU y cuatro RING, con salida al menú.
Registrar si se vio cada cambio. Si termina correctamente, repetir C y
usar Reintentar una vez. Si aparecen bloqueos o recursos ausentes, cerrar
el ensayo y conservar logs para diagnóstico. No editar el paquete durante
esta sesión. Los resultados son volátiles.

## 4. Recogida y restauración

Cerrar el juego, apagar por completo y volver a verificar la tarjeta en el PC.
En la misma sesión de PowerShell, con las variables anteriores:

```powershell
$inv = (Get-Content "$work\inventario-C.txt" -Raw).Trim()
GE155 diag-status --sd $sd --inventory $inv --inventory-dir $invDir | ConvertTo-Json -Depth 10 | Set-Content "$work\estado-C-despues.json"
$r = GE155 diag-uninstall --sd $sd --inventory $inv --inventory-dir $invDir --collect-dir "$work\recogida" --remove-collected-logs
$r | ConvertTo-Json -Depth 10 | Set-Content "$work\retirada-C.json"
if (!$r.root_removed -or $r.kept.Count -or $r.cleanup_pending) { throw 'Conservar evidencia de retirada pendiente' }
& "$kit\windows\phase2_inert_probe.ps1" -Profile AB -Action Restore -Sd $sd -StateDir $state -ConsoleOff
if ($LASTEXITCODE) { throw 'Restauración no verificada' }
& "$kit\windows\phase2_inert_probe.ps1" -Profile AB -Action Status -Sd $sd -StateDir $state
```

Tras comprobar hash original y árboles ExeFS/IPS/groove, expulsar de forma
segura y verificar el arranque normal. Comparar la exportación JKSV anterior
y posterior antes de afirmar igualdad de guardado. Devolver por privado
ht3.log recogido, estado/retirada de C, resultado visual y del arranque.

## Interrupciones

No arrancar con una transacción pendiente. Conservar $work y todos sus
inventarios. diag-status muestra journal o centinela; diag-recover --sd
$sd --inventory-dir $invDir permite a GE-155 recuperar su operación.
Revisar su resultado y proceder a diag-uninstall con el inventario.
El script del módulo permite Restore si falta subsdk4 o quedó una copia
parcial conocida. Ante un archivo ajeno o discrepancias de los otros
árboles, se detiene. Preservar evidencia para diagnóstico.
Nunca borrar manualmente groove-diag o su journal para saltar el rechazo.
