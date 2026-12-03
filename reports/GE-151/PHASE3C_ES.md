# Custom Remix C · fase 3C

C ocupa la ranura A del registro diagnóstico cuando se instala solo. Usa una
identidad nueva y el motor de la prueba A/B/A sin recompilar. Los paquetes A/B
1.2.0 mantienen sus identidades y hashes. Los cambios internos del chart se
programan en los beats 16 y 32, con dos beats de margen hasta el primer cue
de cada sección nueva. El cierre empieza en el beat 48 y termina en el 52.
El chart usa results exit y la música por defecto del motor. El paquete sólo
incluye manifest.json y timeline.gtf.

| Sección | Beats de cue | Slot del juego anfitrión |
| --- | --- | --- |
| RING | 2, 5, 8, 11 | 9 |
| KAERU | 18, 21, 24, 27 | 5 |
| RING | 34, 37, 40, 43 | 9 |

## Ensayo local en Windows

Extraer el ZIP de C a una carpeta nueva. En PowerShell, desde la raíz de un
checkout de Groove Builder, ajustar `$pkg` a la ruta del archivo extraído.
El ensayo utiliza un directorio temporal local y GE-155 fijado al commit
27fa78a7e9b1708c8d39ce152cbf233f91785006. La autorización de desarrollo
se limita a este ID en la SD simulada.

```powershell
$ErrorActionPreference = 'Stop'
$pkg = "$HOME\Downloads\fase3c\Custom-Remix-C.groove"
if ((Get-FileHash -LiteralPath $pkg -Algorithm SHA256).Hash -ne '9b5e6c7dcae95841a6159a48588870fedbbc2a4d908f7f38711079f0f9d765de') { throw 'SHA de C incorrecto' }
$work = Join-Path $env:TEMP ('GE155-C-' + [guid]::NewGuid().ToString('N'))
$sd = Join-Path $work 'sd-simulada'
New-Item -ItemType Directory -Path $sd -Force | Out-Null
$installer = Join-Path $work 'installer'
$pin = '27fa78a7e9b1708c8d39ce152cbf233f91785006'
git worktree add --detach $installer $pin
if ($LASTEXITCODE) { throw 'Falta el checkout fijado de GE-155' }
$cli = Join-Path $installer 'tools\groove_install.py'
$invDir = Join-Path $work 'inventario'
$id = 'org.groovebuilder.phase3c.4a7bccde-01ce-46ba-aa0d-4c0af9a1635f'
$previous = $env:GROOVE_DIAG_DEV_IDS
try {
    $env:GROOVE_DIAG_DEV_IDS = '1'
    $raw = py -3 $cli --json diag-install $pkg --sd $sd --inventory-dir $invDir --allow-package-id $id
    if ($LASTEXITCODE) { throw ($raw -join [Environment]::NewLine) }
    $inst = $raw | ConvertFrom-Json
} finally {
    $env:GROOVE_DIAG_DEV_IDS = $previous
}
$inv = $inst.inventory
$inv | Set-Content (Join-Path $work 'ruta-inventario.txt')
if ($inst.cleanup_pending -or $inst.packages.Count -ne 1 -or $inst.packages[0].slot -ne 'A') { throw 'Revisar instalación' }
$raw = py -3 $cli --json diag-status --sd $sd --inventory $inv --inventory-dir $invDir
if ($LASTEXITCODE) { throw ($raw -join [Environment]::NewLine) }
$s = $raw | ConvertFrom-Json
if ($s.profile -ne 'correct' -or $s.gate.journal -or $s.gate.sentinel -or
    $s.problems.Count -or $s.inventory.ok.Count -ne 4 -or
    $s.inventory.missing.Count -or $s.inventory.mismatched.Count) { throw 'Árbol incompleto' }

$raw = py -3 $cli --json diag-uninstall --sd $sd --inventory $inv --inventory-dir $invDir
if ($LASTEXITCODE) { throw ($raw -join [Environment]::NewLine) }
$r = $raw | ConvertFrom-Json
if (!$r.root_removed -or $r.cleanup_pending -or $r.kept.Count) { throw 'Retirada incompleta' }
```

Conservar el inventario externo hasta cotejar la retirada. Ante interrupción,
consultar diag-status y aplicar diag-recover si indica journal pendiente.
Conservar el árbol ante discrepancias de hash. El ensayo y el permiso
de desarrollo se limitan al PC. La distribución física de C requiere
revisión del contrato de GE-155 para ese ID y autorización del ensayo.

## Evidencia

- A/B/A físico y arranque posterior a la restauración confirmados por el
  propietario. Comparación JKSV pendiente según GE-154.
- GE-155 real en Linux aceptó C solo mediante su opción de desarrollo,
  publicó la ranura A y retiró la raíz inventariada. El archivo de control
  de groove/ conservó sus bytes. El procedimiento PowerShell está pendiente
  de ejecución en Windows.
- NSO A/B comprobado por SHA-256
  032d94c61c4a642472ba57bb700b8c1f104cbe013c674acdf23438e70f470a65.
  Los tres segmentos del ELF disponible coinciden con el NSO. Su SHA-256
  es 605322d049a18fcc1a1492e221cc1bcb13be386707dfd56eab5a6d1d4c45f7c3.
- En Unicorn, el lector de slots del ELF reconoció el ID de C y su parser
  GTF ejecutó la compilación. Los trabajadores enlazados emitieron los 12
  cues con argumentos y ticks exactos, precargaron KAERU y solicitaron
  los cambios a los slots 5 y 9. El stop en el segundo cambio evitó esa
  llamada y una nueva ejecución del trabajador emitió ambas.
- Cada trabajador ensayado alcanzó 112 bytes propios de pila. El primer RING
  se establece en mControl, que precarga y espera a ese slot antes de arrancar
  los trabajadores. El director solicita la precarga del segundo slot al
  comenzar. Un margen de dos beats es un valor de ensayo. No se ha medido
  cuánto tarda el recurso en estar utilizable en Switch.
- El harness modela las funciones originales de escena, espera, cue y SDK.
  Quedan pendientes sus marcos transitivos, los tiempos de precarga reales,
  el reintento de sesión y la barrera con hijos vivos cerca de ambas
  transiciones. El workspace carece de main.img privado para T10. No hay
  prueba física del Remix C. El ZIP de C contiene solamente datos, hashes
  y esta guía.

## T10 privado dirigido

Modo `B2INT_PHASE3C=1` en b2int.py: un final completo, cuatro salidas y cuatro
reintentos. Los checkpoints son el último cue antes de cada corte y el primer
cue después (beats 11, 18, 27 y 34). El oráculo registra el orden del
planificador sin ordenar los eventos, exige un trabajador de chart vivo al
interrumpir, comprueba liberación de Seq/Stage y ausencia de accesos tardíos,
y coteja una generación nueva con el mismo ID en Retry. Compara los archivos
de la SD simulada salvo logs. Reporta por separado el contador nativo de
guardado que puede cambiar al volver al mapa. Las solicitudes Quit/Retry son
inyectadas por el harness. Los picos por hilo excluyen las partes modeladas de
Horizon, y no establecen una cota para las llamadas indirectas ni para el SDK.

Desde el checkout local del portátil, preparar con GE-155 el árbol simulado
descrito arriba y conservarlo hasta ejecutar el ensayo (antes de retirarlo).
En Bash, usando el Python con Unicorn, Capstone y pyelftools:

```bash
B2INT_PHASE3C=1 B2INT_STACK=1 python tests/emulation/b2int.py \
  "$GE_MAIN_IMG" "$GE_AB_EMU_ELF" "$GE_C_SD_SIM" "$GE_C_RESULT"
```

`GE_MAIN_IMG` debe apuntar al main.img plano privado ya usado por T10. El
harness verifica su SHA completo. `GE_AB_EMU_ELF` es el GrooveHT3.nss de
emulación A/B existente con su build-manifest.json. `GE_C_SD_SIM` contiene
groove-diag con C solo en A. `GE_C_RESULT` es un JSON local fuera de la SD
simulada. Adjuntar sólo el resumen revisado, no las imágenes originales.
En Windows usar WSL: los casos existentes aíslan cada ensayo con os.fork.

La comprobación de sintaxis pasó. En el entorno compartido T10 se detuvo
antes de ejecutar un caso por ausencia del main.img fijado. El NSO físico
032d94c6… y el ELF de emulación b7c1bf79… son artefactos distintos. El ELF
605322d0… comparte los tres segmentos cargables con ese NSO. La identidad
con el ELF a965d565… queda pendiente de cotejar ambos ELF, incluida
procedencia, símbolos de entrada y relocaciones. Sigue pendiente medir
initSubScene, corte, precarga y cues con las llamadas originales relevantes.
