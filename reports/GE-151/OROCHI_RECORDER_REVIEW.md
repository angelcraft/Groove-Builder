# Revisión de código: Orochi Recorder ↔ Groove Engine (GE-152, t175u)

Estado: **revisión de código fuente de ambos proyectos + modelo en emulación. NO validado en hardware.** Sin instalación del motor, sin pruebas físicas, sin cambios en la consola ni en el repo Orochi.

- Orochi: `angelcraft/Orochi` rama `experiment/groove-recorder-all-games` @ `a190d14` (submódulos `sys` b6d3510, `lib/nnheaders` 2556add). El repo es **privado**: aquí solo hay referencias `archivo:línea` y descripciones; no se copia código ni se publica ningún binario.
- Groove Engine: `grok/engine-b2-integration` (motor `engine/src/main.cpp`, `engine/src/sigs.hpp`, `engine/src/sd_profile.hpp`).
- Juego: 0100D9F01D474000, build `03FF4A3BEC96BDE3A2E37CE3AA4CAA0CAE8935A8` (main retail del usuario `494c35e7…`).
- Módulo instalado del usuario: subsdk1 `4529038f…` + main.npdm del Recorder `f9e0f494…` (ver COMPAT_USER_ANALYSIS.md).

## 0. Veredicto

| Punto | Severidad (código) | Antes (estático) |
|---|---|---|
| wait 0x514D70 | **BAJA** | ALTA |
| initSubScene / queuePreload 0x4D9DC0 | **BAJA** | ALTA |
| getScene/enableCues 0x4DAA70, appendThread 0x5153A0 (no detectados por el análisis estático) | BAJA | — |
| startupBGM 0x139140, hoop 0x217960, StageFactory::create 0x488940, scheduleSFX 0x12BFF0, 50 funciones de cue | INFO | MEDIA |
| 0x12A690 dispatchInput, 0x12DD60 attachWindow (y 0x12E180/0x12DE60/0x12E020) | INFO | "sin nombre" |
| GROOVE_SELECT1 (parche BL en 0x12E698 + guarda) | BAJA | — |
| Archivos por sesión (`grooverec:/Orochi`) vs `ht3sd:/groove`, `ht3sd:/groove-diag` | INFO | — |
| `Contexts::Scope` si un hilo muere dentro de un hook | BAJA | — |
| main.npdm modificado (svc 0x74) | INFO (restauración propia del Recorder) | — |

**Compatible según el código de ambos proyectos: no queda ningún ALTA ni MEDIA.** Las severidades de `compat_analyze` siguen en ALTA=2 porque esa herramienta solo ve el binario y no sabe qué hace cada hook; esta revisión las baja **solo** para el código `a190d14`. La aprobación final necesita confirmar que el subsdk1 instalado corresponde a ese código (cabecera `GROOVE_SESSION3` o build reproducido; §7) y la fase 2 física. No se ha reproducido el build (§6).

## 1. Hooks wait 0x514D70 e initSubScene 0x4D9DC0

Orochi `src/groove_recorder.cpp`:
- `waitHook` :326 — registra `WaitRequested(ticks, thread)` y **después** llama al original con los mismos `(thread, ticks)`; `void`.
- `subSceneHook` :347 — registra `SubSceneInitRequested(sceneId, unknown)` y llama al original con los 4 argumentos sin cambios; `void`.
- Registro: `record()` → `enqueue()` :64 → `Buffer<4096>::push` (`include/groove_recorder_buffer.h:34`): **try-lock** con `atomic_flag` (:36); si está ocupado o lleno, el evento se descarta y se cuenta. No espera, no reserva heap, no hace SVC ni I/O.
- Punteros: se convierten en tokens con `hash(ptr ^ session)` y nunca se desreferencian ni se guardan para usarlos después. No hay nada que sobreviva al teardown.
- Contexto: `Contexts<32>::snapshot` (`include/groove_recorder_context.h:66`) solo usa atómicos.

Motor: `tWait` (main.cpp:508) y `oQueuePreload(stage, slot, -1, 0|1)` (main.cpp:1421, :1461) se tratan como `void`, igual que el Recorder.

**H-B2 y orden de teardown:** ningún hook bloquea, toma un lock con espera ni retiene punteros, así que no puede retrasar la barrera H-B2 ni tocar objetos destruidos. El modelo `foreign_recorder` (§5) mantiene el escritor **ocupado** durante `destroy()` y confirma que ningún hook del Recorder se alcanza durante el teardown B2 y que no quedan Scopes abiertos.

## 2. Llamadas a los originales (argumentos, retorno, registros y pila)

- Los 97 trampolines (`installChecked` :368; nativos :432–503; 84 de gameplay en `src/groove_gameplay_hooks.inc:511–603`, hoop = gameplayHook54 :571) llaman al original **una vez y con los mismos argumentos**.
- Los no-void devuelven el valor del original: `stageHook` :317 (StageFactory::create, registra después), `evaluateWindowHook` :438, `dispatchInputHook` :465 (u32, con Scope).
- Comprobación sobre el main retail (local, heurística):
  - (a) Solo esos 3 hooks tienen llamadores BL directos que usan x0/w0 después de la llamada: dispatchInput 128/139, evaluateWindow 3/3, create 5/5. Ningún llamador directo de un hook `void` usa x0. Los llamadores indirectos (vtables, tablas de cues) no se han cubierto.
  - (b) En los 97 casos, los registros que el original lee antes de escribirlos en su bloque de entrada están dentro de los parámetros declarados. No hay ningún caso de "usa más argumentos de los declarados".
- Registros y pila: los trampolines C++ siguen el AAPCS64. `research/selection_bridge/bridge.S` (marco de 800 bytes :7) guarda y restaura x0–x30, q0–q31, NZCV, FPCR y FPSR alrededor de `bl groove_selection_observer` (:47) y sale por `br x8` (:87).
- Instalación: `installChecked` exige que coincida la primera palabra, que el trampolín esté a ±128 MiB y que el offset esté dentro de text. Si algo falla, **no instala** (el hook queda sin efecto; no es un parche ciego).

## 3. GROOVE_SELECT1 y su guarda dinámica

- Parche BL con `writeRo` (`groove_recorder.cpp:712`, :741) en main 0x12E698, en sustitución de `blr x8`. Solo se aplica si coinciden las palabras de 0x12E698, de la siguiente y de 0x12E518/0x12E680, y si el SDK fijado coincide (3 palabras del text del SDK). Además, `hkMain` :686 vuelve sin hacer nada si el build ID no es 03FF4A3B… (:691).
- `research/selection_bridge/guard.S`:
  - no usa pila;
  - comprueba x29==SP y x22==x0;
  - lee el ThreadType por TLS y descarta las fibras (:29);
  - exige que SP esté dentro de la pila con ≥ `OROCHI_SELECTION_GUARD_BUDGET` bytes (:42–44; 896 en el build publicado, `groove_recorder.cpp:728`);
  - si no se cumple, cuenta el caso y salta directamente a `br x8` (:78) sin observador.
- Formato del registro: :516. El observador (:670) solo copia valores al buffer (try-lock).
- Interacción con el motor: 0x12E698 está en la cadena de selección/menú, **no** en ningún sitio de hook del motor (ENGINE_SITES) ni en una función que el motor llame. No hay solapamiento.
- Riesgo residual (BAJA): el presupuesto de 896 depende del marco que el compilador genere para el observador, así que hay que volver a comprobarlo en cada build (el repo tiene su herramienta de comprobación). Con fast-math y LTO, un cambio del compilador podría superar el presupuesto sin que la guarda lo detecte.

## 4. Archivos por sesión, hilo y locks

- Montaje: `grooverec` (:92) con MountSdCard en el hook de init 0x50CBA0, antes del original. Carpeta `grooverec:/Orochi` (:93).
- Archivo `groove-recorder-<tick>.v2` (:235), creado en exclusiva (:241). Si choca o falla, se desactiva el registro (:246); no se sobrescribe.
- Hilo escritor (`initHook` :641, :649):
  - pila estática de 64 KiB, prioridad SDK 16 (:648), core 0;
  - sondeo cada 100 ms (:636);
  - en cada lote abre, ajusta el tamaño, escribe con Flush y cierra (`appendFile` :128). No mantiene ningún handle abierto.
- Motor: monta `ht3sd` y usa `ht3sd:/groove` o `ht3sd:/groove-diag` (`engine/src/sd_profile.hpp:4,7`). **Nombres de montaje y carpetas distintos.** nn::fs es seguro entre hilos. Sin conflicto.
- No hay flush al cerrar la sesión: si hay un cuelgue, se pierden como mucho unos 100 ms más lo que haya en la cola. Las tramas V2 (`include/groove_recorder_frame_v2.h`) permiten recuperar el final. INFO.

## 5. Modelo en emulación (b2int)

`tests/emulation/b2int.py`: `RECORDER_SITES`, `RECORDER_GAMEPLAY` (84 offsets) y `foreign_recorder()`.
- Modela registro antes o después según cada hook, cola de 4096 con try-lock, escritor ocupado durante `destroy()` y Scopes (seguimiento por LR, hilo y SP).
- Comprueba: teardown correcto, fin de la partida, cursor == slot A, 0 roturas, 0 faults, 0 argumentos cambiados y ningún Scope abierto.

Resultado: **T10 66/66 en los dos perfiles** (volátil y persistente).
- Alcanzados: appendThread 10, initSubScene 2, bgm 2, wait 7, enableCues 3.
- Durante el teardown B2 no se alcanzó ningún hook.

Es un modelo del código fuente, no el binario de Orochi.

## 6. Build y sitios instalados

- No se ha reproducido el build localmente: ld.lld 19.1.7 falla con segfault en LTO (ConstantFoldCall en el inliner). `lib/std` es bitcode, así que no se puede desactivar LTO. Su CI usa una imagen docker fijada.
- Comparación estática: 98 sitios en el código (97 hooks + el BL de 0x12E698) frente a 46 detectados en el subsdk1 instalado. **Los 46 están dentro de los 98; ninguno está fuera.** La diferencia se debe a que el detector cuenta de menos (la lambda `attempt` materializa los offsets de otra forma), no a hooks desconocidos.
- Ninguno de los 98 coincide con un sitio de hook del motor. Coinciden con funciones que el motor llama: 0x139140, 0x217960, 0x4D9DC0, 0x4DAA70, 0x514D70, 0x5153A0 y 50 de cue (24 detectadas).

## 7. Propuestas

Orochi (no aplicadas; solo propuesta):
1. **Scope**: al construirlo, validar `slot->top` contra los límites de la pila del hilo actual (los mismos campos de ThreadType que usa guard.S). Si no cuadra, limpiar el slot. Así se evita que quede colgando un `top` de un hilo que murió dentro de un hook (hoy solo se lee).
2. **Presupuesto de la guarda**: hacer que el build falle si la comprobación del marco del observador no confirma ≤ 896 − margen. Alternativa: compilar el observador con `-fno-lto -O2` en su propio archivo.
3. **Fin de sesión**: un `drain()` final con Flush en el teardown de la escena o de la app (opcional).
4. **Cabecera**: incluir en `GROOVE_SESSION3` el commit de Orochi y las flags del build, para poder identificar el subsdk instalado sin reproducirlo.

Motor (propuesta para GE-151, no aplicada): `looksHooked` (main.cpp:2187–2215) acepta como "ya hookeado" cualquier B imm26 o LDR literal en la primera palabra y no mira p[1]. Propuesta: B imm26 solo si `p[1]==s.w1`; LDR literal solo si va seguido de `br x16/x17`.

## 8. Lo que falta (actualizado)

| Dato | Estado |
|---|---|
| Consola: OLED, Atmosphère 1.12.1, FW 23.0.1, emuMMC RAW | declarado por el usuario |
| ¿HoopDX sigue instalado? | pendiente (paso 2 de §9) |
| ¿La copia es la SD real entera? | pendiente (comparación de hashes en §9) |
| Identidad del subsdk1 4529038f ↔ a190d14 | pendiente: `recorder_headers` en el JSON `--detail` |
| `atmosphere/exefs_patches` | pendiente |
| Listado de `sd:/Orochi` | pendiente (el `--detail` lo incluye) |
| npdm | identificado: Recorder f9e0f494 |

## 9. Comandos exactos (Windows PowerShell, SD en E:)

Con emuMMC RAW, el emuNAND está en una partición oculta aparte. La parte de archivos de la SD (atmosphere, Orochi…) es la partición FAT32/exFAT normal que Windows monta como E:. No hace falta tocar emuMMC.

La herramienta **solo lee** la entrada (`--out` debe ser una carpeta nueva fuera de la copia) y podría apuntarse directamente a `E:\`. Aun así, es preferible copiar primero con robocopy: la SD se lee una sola vez y el análisis se hace sobre la copia.

```powershell
# 0) Consola apagada, SD en el PC como E:. Python 3.8+ (winget install -e --id Python.Python.3.13).
$SD="E:\"; $T="0100D9F01D474000"
$W=Join-Path $env:USERPROFILE "Desktop\groove-compat-t175u"; $COPY=Join-Path $W "sd-copy"; $OUT=Join-Path $W "report-detail"
New-Item -ItemType Directory -Path $W -ErrorAction Stop | Out-Null

# 1) Copia sin modificar (robocopy solo lee del origen; sin /MIR ni /MOV)
foreach ($d in @("atmosphere\contents\$T","atmosphere\exefs_patches","groove","groove-diag","Orochi")) {
  $src=Join-Path $SD $d
  if (Test-Path -LiteralPath $src) {
    robocopy $src (Join-Path $COPY $d) /E /COPY:DAT /DCOPY:DAT /R:1 /W:1 /XJ /NP /NFL /NDL /LOG+:"$W\robocopy.log" | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy falló en $d ($LASTEXITCODE)" } else { "copiado: $d" }
  } else { "no existe en la SD: $d" }
}

# 2) ¿La copia es igual a la SD? (exefs completo) + rastros de HoopDX
$ex="atmosphere\contents\$T\exefs"
Get-ChildItem -LiteralPath (Join-Path $SD $ex) -File | ForEach-Object {
  $a=(Get-FileHash -Algorithm SHA256 -LiteralPath $_.FullName).Hash
  $b=(Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path (Join-Path $COPY $ex) $_.Name)).Hash
  "{0,-24} {1} {2}" -f $_.Name,$a.Substring(0,12).ToLower(),$(if($a -eq $b){"IGUAL"}else{"DISTINTO"}) }
Get-ChildItem -LiteralPath $SD -Directory | Where-Object Name -notin @("Nintendo","emuMMC") | ForEach-Object {
  Get-ChildItem -LiteralPath $_.FullName -Recurse -File -Include main,*.ips,*.nso -ErrorAction SilentlyContinue } |
  ForEach-Object { "{0}  {1}" -f (Get-FileHash -Algorithm SHA256 -LiteralPath $_.FullName).Hash.Substring(0,8).ToLower(), $_.FullName.Substring(3) }
Get-ChildItem -LiteralPath $SD -Recurse -Directory -ErrorAction SilentlyContinue | Where-Object Name -match "hoop|restaurar|prueba" | ForEach-Object { $_.FullName.Substring(3) }

# 3) Herramienta fijada a un commit y comprobación de hashes
$C="5c0694aef71579a792dfa002dcc9cc86264446f0"; $base="https://raw.githubusercontent.com/angelcraft/Groove-Builder/$C/tools"
Invoke-WebRequest "$base/compat_analyze.py" -OutFile "$W\compat_analyze.py"
Invoke-WebRequest "$base/compat_symbols.json" -OutFile "$W\compat_symbols.json"
Get-FileHash -Algorithm SHA256 "$W\compat_analyze.py","$W\compat_symbols.json" | Format-Table Hash
# compat_analyze.py   5783FA4A2D54BA238D47ECF1DC1A7239ECB0040C7896CC50DE6A5095BBD5DE1B
# compat_symbols.json DC52AB6639012772181CE8B643937FFCE1973013C3ACDE69E09D1DD9832522BD

# 4) Informe --detail (si 'py' no existe, usa 'python')
py -3 "$W\compat_analyze.py" "$COPY" --out "$OUT" --detail
```

Cómo leer el paso 2:
- Prefijos conocidos de `main` de HoopDX: 121c1aa3, 954b2773, 88303562, 08f72631, 32008218, 2db1421d. Retail: 494c35e7 (main) y 30d5f1ce.
- Cualquier `main`, `.ips` o carpeta HoopDX/RESTAURAR/PRUEBA indica restos de HoopDX.
- Las líneas DISTINTO indican que la copia no es la SD real.

**Qué enviar:** solo `report-detail\compat_report.json`, y en texto la salida de los pasos 1 y 2 (nombres, IGUAL/DISTINTO, prefijos de 8 caracteres). No envíes `robocopy.log`, módulos, main, IPS, archivos `.v2` ni partidas. El JSON ya incluye los contadores de instalación de las cabeceras del Recorder (`recorder_headers`), sin eventos ni ids de sesión.
