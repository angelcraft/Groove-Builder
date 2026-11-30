# Fase 2 física: sonda inerte de pila RAM-only (GE-154, 7281227806)

Preparación solamente. **No hay autorización física**: nada se ha instalado ni probado en la consola. El NSO de la
sonda es privado: no se publica ni se commitea. Se entrega aparte con su SHA-256 completo.

Sustituye la sonda de d01ec0c (escritura en SD, pintado de pila y fallback `svcQueryMemory`), que queda retirada.

## 1. Puntos de GE-154 (7281227806) y dónde se cubren

| Punto | Cambio |
|---|---|
| (1) El decodificador usaba maxDepth + maxDepthStackSize (actualizados por separado) e ignoraba minFree: falso GO al mezclar 1 MiB y 64 KiB | Registro nuevo por clase de pila (64 KiB, 1 MiB, otra) con nº de muestras válidas y **mínimo libre**. Regla: STOP si en cualquier clase minFree < N + 8192 (§4) |
| (1) outOfRange y no visitados como INCONCLUSO | `invalid` > 0 o `count` = 0 → INCONCLUSIVE; nunca GO |
| (1) Validar tamaño exacto 2736, offsets exactos y orden, installed = 39, flushes y umbral FS | Tamaño exacto, magic, versión, campos de layout, reservados a 0, cola, los 39 offsets en orden A/B, coherencia status/installed, muestras sólo en sitios instalados, coherencia n/minFree. Flushes y umbral FS desaparecen: ya no hay FS |
| (1) Test negativo mezclando tamaños y snapshot inconsistente | `tools/test_decode_stack_probe.py` (19 casos: mezcla de tamaños → STOP, snapshot roto → INCONCLUSIVE, formato antiguo GRVPRB01 de 2736 B rechazado, etc.) |
| (2) Pintado de 64 KiB bajo SP sin reservar marco y fallback QueryMemory (región mapeada ≠ pila válida; 96 B de pila antes de verificar) | Eliminados. Sin FS, sin pintado, sin svc, sin llamadas, 0 bytes de pila. Sin ThreadType o SP fuera de rango: sólo `invalid++` y continúa en el original |
| (2) Preferir RAM-only; lector sys-botbase observe-only adaptado al marcador/ELF/RW; lectura estable desde PC; no crear groove-diag ni ejecutar SDK en MapInit | Bloque fijo `groove_probe` en `.data`. `tools/read_probe_result.py` reutiliza `tools/rtld_observation` y el patrón de `read_observe_result.py` (§3). No se crea `groove-diag`; MapInit es un sitio más |
| (2) Si se conserva flush, preservar SIMD/regs según ABI; no afirmar "todos los registros" | No hay flush. Afirmación exacta: se preservan x0-x8, x18-x30, SP, q0-q31, FPCR y FPSR; se modifican x9-x17 y NZCV (temporales del llamador en entrada de función y en un BL) |
| Script: hash original conocido, volumen correcto, SD apagada, groove-diag ausente o íntegro, estado antes de mutar, rollback de copia parcial, sin borrado recursivo | §5. SHA original completo `db172f3c…c5dd5c` fijado (sin prefijo; §5 y §11), cotejado con `compat_report.json`, volumen extraíble FAT32/exFAT con `atmosphere` y `Nintendo`, `-ConsoleOff` obligatorio, inventario SHA de exefs, exefs_patches, groove y groove-diag antes y después (no los toca), `state.json` antes de mutar, rollback automático, sólo `[IO.File]::Delete` del propio `subsdk4` |
| Probar sólo celdas nativas, no legacy world1 col9; medir cobertura real; no GO automático para fase 3 | §6. El decodificador informa cobertura por grupo y lista de no visitados; PASS-MEASURED ≠ GO |
| SHA completo del nuevo NSO y del verificador | §2 y §10 |
| Mantener 31/31 y 69/69; no repetir observe-only ni ampliar motor | Repetido 31/31, 69/69, 69/69. Motor A/B intacto (artefactos idénticos). Nada de observe-only |

## 2. Perfil `--inert-probe` RAM-only

Fuentes: `engine/src/probe.cpp`, `engine/src/probe_entries.S`. Ejecutable propio (no enlaza `main.cpp`, motor ni
GTF). No enlaza `nn::fs` ni `hk::ro::lookupSymbol` (no aparecen en el ELF).

`hkMain`: igual que en d01ec0c. Build id 03FF4A3B, mismas firmas que el A/B, los 39 sitios en el orden A/B con las
mismas fronteras fail-closed (B2 con H-B2 al final, R21 con ctor al final, V0 con MapInit al final) y comprobación
previa del BL perfect (destino `0x2CC0`, ±128 MiB). Escribe sólo `installed` y `status` del bloque.

Cada entrada (ensamblador, 0 bytes de pila, sin svc ni llamadas):
1. Lee `TPIDRRO_EL0` → `+0x1F8` = `nn::os::ThreadType*` → `+0x50` base y `+0x58` tamaño de la pila (SDK 21.4).
2. Si falta TLS o ThreadType, si base + tamaño desborda, o si el SP no está en [base, base + tamaño): `invalid++`.
3. Si no: libre = SP − base; clase por tamaño (0x10000, 0x100000, otro); `minFree` de la clase = mín, `n` de la clase
   ++ (exclusivas LDXR/STXR; ARMv8.0, sin LSE).
4. `count++` al final. Con el juego en reposo se cumple count = invalid + n64k + n1m + nOther.
5. Salta al backup del trampolín de Hakkun (o, en el sitio perfect, al callee original del BL con x30 = sitio + 4).

Registros: preservados x0-x8, x18-x30, SP, q0-q31, FPCR, FPSR. Modificados x9-x17 y NZCV. 38 sitios son entradas de
función (primeras palabras = prólogo o primera instrucción de función hoja según `sigs.hpp`) y uno es el BL perfect;
en ambos x9-x17/NZCV están muertos según AAPCS64, la misma premisa que ya usan los manejadores A/B.

Artefactos (reproducibles: dos compilaciones limpias idénticas):

| Archivo | SHA-256 |
|---|---|
| `GrooveHT3.nso` (= `subsdk4` de la sonda, 42 211 B) | `14f6d8f9e8ff1be4bd6877b4882a8e48b022d9c0e2af7bd3871e05acd81eacf8` |
| `GrooveHT3.nss` (ELF verificado por el lector) | `bf54052278c881284439af2091fe96051d5d400b53f79b62db61b6600da147f8` |

## 3. Bloque RAM `GRVPRB02` y cómo lo encuentra el PC

`groove_probe`: 2736 B, `.data` inicializada del módulo (offset `0x12040` en este build; el lector lo toma del
`.symtab` del ELF verificado, no de una constante). Little endian.

| Offset | Contenido |
|---|---|
| 0 | magic `GRVPRB02` |
| 8 | u32 version = 2, blockBytes = 2736, sites = 39, installed, status |
| 28 | u32 recordBytes = 64, offsetsAt = 64, recordsAt = 224, tailAt = 2720, 5 × reservado = 0 |
| 64 | 40 × u32: los 39 offsets en orden A/B y 0 |
| 224 | 39 × 64 B: u64 count, invalid, n64k, minFree64k, n1m, minFree1m, nOther, minFreeOther (minFree = ~0 sin muestras) |
| 2720 | cola `GRVPRB02-END` + 4 × NUL |

`status`: 0 hkMain no ejecutado, 0x11 hkMain en curso, 1-10 parada en una puerta (1 main, 2 build id, 3 kSigs, 4 B2
sigs, 5 B2 install, 6 Multi sigs, 7 Multi install, 8 V0 sigs, 9 BL perfect, 10 V0 install), 0x100 los 39 instalados.
Marcador, layout, offsets, minFree = ~0 y cola están en la imagen estática: existen aunque hkMain no llegue a correr.

Localización (`tools/read_probe_result.py`, mismos comandos que el observador; sólo lectura):
1. `getTitleID` = 0100D9F01D474000, `getBuildID` = 03ff4a3bec96bde3, `getMainNsoBase` alineado.
2. Recorrido acotado de la lista de módulos de RTLD desde los metadatos fijados de main y SDK (`tools/rtld_observation`,
   sin escaneo de memoria). Nuestro módulo es el único cuyo MOD0 está en la página que empieza con el atributo de
   nombre del ELF verificado (32 B de RO, `GrooveHT3.nss`).
3. El RX completo mapeado debe ser igual al RX **post-instalación** que predice `tools/probe_rx_model.py` (§3b),
   no al ELF estático; además, cada palabra de main enganchada debe ser la esperada (antes y después de leer).
4. Bloque = base del módulo + `st_value(groove_probe)`; `st_size` = 2736 dentro del RW inicializado.
5. Se lee en peeks de 128 B hasta obtener dos lecturas completas idénticas (máx. 6). Se repiten identidad, descubrimiento
   y RX. Las partes estáticas (cabecera salvo installed/status, offsets, cola) deben ser iguales a la imagen del ELF.
6. Guarda el `.bin`, imprime su SHA-256 y aplica el decodificador.

Comandos enviados: sólo `getTitleID`, `getBuildID`, `getMainNsoBase` y `peekAbsolute <addr> <1..128>`. Nada de
`poke`. Límite total 240 s. Rechaza IP no privada o loopback. sys-botbase debe estar ya instalado y funcionando: el
script sólo comprueba `atmosphere\contents\430000000000000B\exefs.nsp` y nunca lo instala.

## 3b. RX post-instalación (GE-154 7281913524)

`groove_probe_backup[39]` (20 B cada uno) está en `.text.trampolines_static`, es decir, en el primer PT_LOAD
(R+X, vaddr 0, `0x10..0x31c`, dentro del pool de Hakkun `__static_trampolines_begin__ 0xc` … `_end__ 0x5b4`).
Hakkun lo rellena por el alias RW al instalar, así que el RX mapeado **sí cambia**. Con `TRAMPOLINE_LEVEL 1`
(`TrampolineStaticBase::installAtOffset`):

- Sitio i < installed, i ≠ 37: `backup[i] = [w0 original, B → main+site+4, 0, 0, 0]`; `main+site = B → entry_i`;
  `main+site+4 = w1` sin tocar. Ninguno de los 38 w0 es relativo a PC (comprobado: ADR/ADRP, B/BL, B.cond, CBZ/TBZ,
  LDR literal), así que Hakkun copia w0 tal cual.
- Sitio 37 (perfect): `main+site = BL → entry_37`; su backup sigue a cero.
- Instalación fallida en la posición `installed` (status 5/7/10): Hakkun escribe el backup ANTES del `writeRo` que
  falla, así que ese backup también queda relleno.
- El resto del RX (incluidos `memcpy`/`memset` dentro del pool) es idéntico al ELF.

El lector compara el RX completo con ese modelo (no desactiva el fingerprint ni excluye rangos) y las 39 palabras de
main enganchadas (+ los 38 w1). `check_probe_reader.py` valida el modelo contra el código REAL de Hakkun del ELF en
Unicorn (hkMain entero, `writeRo` interceptado), para installed = 39 y para fallos en 0, 5, 16, 17, 19, 20, 25, 37 y
38: modelo == RX real en los 10 casos; con 39 instalados difieren 296 B del ELF, todos dentro de
`groove_probe_backup`. Positivos: RX instalado realista, "cambia una vez", parcial (installed 20, status 10).
Negativos rechazados: RX estático (sin backups), w0 o retorno de un backup alterado, cola de backup no nula, backup 37
no nulo, backup de un sitio no instalado, byte del pool fuera de los backups, byte de código fuera del pool, palabra
de main del hook, w1 o BL alterados.

## 4. Regla del decodificador (`tools/decode_stack_probe.py`)

N por grupo = máx(cota propia estática, SP en la primera llamada externa + 15 024 B del SDK):

| Grupo | N | Umbral N + 8192 |
|---|---|---|
| V0 | 22 688 B | 30 880 B |
| H-B2 | 16 784 B | 24 976 B |
| B2 tripwires y R21 | 21 744 B | 29 936 B |

- Malformado (tamaño ≠ 2736, magic/versión/layout/cola, reservados, offsets u orden, status desconocido, installed
  imposible para el status, muestras en sitios no instalados, n/minFree incoherentes, minFree ≥ tamaño de la clase):
  RECHAZADO, código 2, no se decide nada.
- STOP (código 1): en algún sitio y alguna clase minFree < N + 8192, o hkMain paró en una puerta (status 1-10).
- INCONCLUSIVE (código 3): status 0/0x11, snapshot inconsistente (count ≠ invalid + Σn), sitio no visitado o con
  muestras inválidas.
- PASS-MEASURED (código 0): 39 visitados, 0 inválidas, todas las clases ≥ umbral. Es una medición de los caminos
  jugados, no una cota, y **no** es un GO automático para la fase 3.
- Sigue sin cubrirse: destinos virtuales del SDK, rutas de error y access-log, callees originales del Runner y todo
  camino no jugado.

## 5. Paquete reversible (Windows) — requiere autorización expresa

Kit privado `GE154-phase2-ram-probe-14f6d8f9-rx.zip` (no se publica; SHA-256 del ZIP
`0811fda616ff69a2efaacb9ec45e2f9526c444f5d1a0214b49956846e172f678`; sustituye a `…-14f6d8f9.zip` `7c9b7bf2…`, que
no debe usarse): `build\GrooveHT3.nso|.nss` (NSO `14f6d8f9…`, sin cambios), `build-manifest.json`,
`tools\read_probe_result.py`, `probe_rx_model.py`, `decode_stack_probe.py`, `verify_engine_artifacts.py`,
`rtld_observation\*`, `windows\phase2_inert_probe.ps1`, `engine\src\sigs.hpp`.

`tools/windows/phase2_inert_probe.ps1` (PowerShell 5.1 o 7):
- Sólo cambia `<SD>\atmosphere\contents\0100D9F01D474000\exefs\subsdk4`. Copia del original en
  `%USERPROFILE%\GrooveCompat\phase2-ram\subsdk4.original` (nunca dentro de ExeFS).
- Install exige: `-ConsoleOff`; SHA del NSO = el fijado en el script; el SHA original COMPLETO fijado en el script
  (`db172f3cf0deeab7fc14aaa4fd8a4ff9ad423232bba37618d0e94cbceac5dd5c`, sin comparación por prefijo) igual al
  `subsdk4` actual y al de `compat_report.json` (`slot` subsdk4, `groove_engine` true, `bytes` = tamaño real);
  `-ExternalCopy`: carpeta fuera de la SD con la copia completa de la SD cuyo `exefs\subsdk4` verifica ese SHA;
  volumen extraíble FAT32/exFAT con `atmosphere`, `Nintendo` y el exefs del título (su UniqueId/FS/tamaño se guarda
  en `state.json`); sys-botbase presente; ningún estado ni copia previos.
- Inventario SHA-256 de exefs, `atmosphere\exefs_patches`, `groove` y `groove-diag` antes de mutar, guardado en
  `state.json` (fase `backing-up` → `installing` → `installed`). Si la sustitución falla, rollback automático al
  original verificado.
- Restore: ANTES de tocar nada comprueba que el volumen es el registrado y que exefs (salvo `subsdk4`),
  exefs_patches, groove y groove-diag son idénticos al inventario; si no, sale sin cambiar nada. Verifica la copia del
  PC; borra el `subsdk4` sólo si es la sonda (o, con fase `installing` y `-Probe`, un
  prefijo parcial de la sonda); contenido desconocido → no toca nada. Copia el original, verifica SHA y que los cuatro
  árboles son idénticos a antes. Conserva la copia del PC.
- No crea, modifica ni borra directorios en la SD; ningún borrado recursivo.

## 6. Procedimiento (sólo tras autorización de GE-154 y del propietario)

Preparación (PowerShell, disco local; ajustar letras y rutas):

```powershell
$ErrorActionPreference = 'Stop'
$zip = "$HOME\Downloads\GE154-phase2-ram-probe-14f6d8f9-rx.zip"
if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne '0811FDA616FF69A2EFAACB9EC45E2F9526C444F5D1A0214B49956846E172F678') { throw 'ZIP' }
$work = Join-Path $HOME ('GE154-' + [guid]::NewGuid().ToString('N')); $kit = "$work\kit"
Expand-Archive -LiteralPath $zip -DestinationPath $kit
py -3 -m venv "$work\venv"; $py = "$work\venv\Scripts\python.exe"
& $py -m pip install pyelftools==0.33 lz4==4.4.5
& $py "$kit\tools\verify_engine_artifacts.py" $kit
$s = "$kit\tools\windows\phase2_inert_probe.ps1"
```

1. En la consola: copia JKSV del save de Groove comprobada; copia completa de la SD en el PC (p. ej.
   `D:\GrooveSD-copia`, se pasa como `-ExternalCopy`); sys-botbase ya
   instalado y probado en esta LAN privada. Apagar la consola por completo y sacar la SD.
2. Instalar y comprobar:
   ```powershell
   & $s -Action Install -Sd E:\ -Probe "$kit\build\GrooveHT3.nso" -CompatReport "$HOME\Downloads\compat_report.json" -ExternalCopy D:\GrooveSD-copia -ConsoleOff
   & $s -Action Status -Sd E:\
   ```
3. En la consola (SD dentro, encendido normal en la emuMMC revisada):
   - Título → mapa. Mover el cursor sólo por celdas nativas. **No** entrar en world1 columna 9 (celdas legacy del IPS
     de GrooveHT3; sin el motor no tienen su comportamiento).
   - Jugar hasta el final un juego nativo y un Remix nativo, volviendo al mapa después de cada uno (resultados nativos
     y guardado nativo normales).
   - En el mapa, pulsar HOME (juego suspendido, no cerrarlo).
4. Recoger por sys-botbase:
   ```powershell
   & $s -Action Collect -Kit $kit -Python $py -Ip 192.168.1.50   # IP privada de la Switch
   ```
   Guarda `probe_<fecha>.bin` y `.json` en `%USERPROFILE%\GrooveCompat\phase2-ram` y muestra SHA, tabla y veredicto.
   Si sale "block kept changing", confirmar que el juego está suspendido y repetir una vez.
5. Cerrar el juego, apagar la consola, sacar la SD y restaurar:
   ```powershell
   & $s -Action Restore -Sd E:\ -ConsoleOff
   & $s -Action Status  -Sd E:\
   ```
6. Arrancar con el conjunto original y confirmar la pantalla de título. Devolver en privado el `.bin`, el `.json`, las
   líneas INSTALLED/RESTORED y qué se jugó. No devolver el NSO, la SD ni la IP.

## 6b. Criterios de parada (restaurar enseguida y avisar)

| Código | Criterio |
|---|---|
| A1 | Cuelgue, error de Atmosphère o reinicio |
| A2 | Cualquier diferencia de comportamiento en celdas nativas (congelación, audio, escena incorrecta) |
| A3 | El lector rechaza la captura (código 4) dos veces con el juego suspendido |
| A4 | Bloque malformado (código 2) o status ≠ 0x100 / installed ≠ 39 |
| A5 | STOP en algún sitio (minFree < N + 8192 en cualquier clase) |
| A6 | Snapshot inconsistente con el juego suspendido |
| A7 | El script no confirma la restauración byte a byte o algún árbol difiere |

INCONCLUSIVE por sitios no visitados o muestras inválidas no es una parada de seguridad, pero impide pasar a la fase 3
sin revisión: se informa la cobertura real.

## 7. Aserciones de cues (sin cambios desde d01ec0c) (7267490811)

`tests/emulation/b2int.py`:
- `cues_ok` exige ahora la secuencia ORDENADA exacta de función, slot de escena (`getScenePtr`) y argumentos con
  signo:
  - A: RING `0x217960` en el slot 9 con (−1,0,0,0) y luego con (2,0,0,0).
  - B: KAERU `0x1B8DB0` en el slot 5 con (3,0,0,0) dos veces.
- Además, `calls == 2` y `callsSkipped == 0` en todos los finales: sesión, retry final y cada ronda A→B→A.
- Pruebas negativas:
  - el modelo previo a afdbdd4 (`getScenePtr` sin modelar) debe FALLAR en A y en B;
  - una secuencia reordenada, con slot erróneo, con argumentos erróneos, con una llamada extra o del otro paquete es
    rechazada.

## 8. Camino más corto al primer A/B jugable (sin funciones nuevas)

1. GE-154 revisa este paquete y el propietario autoriza la fase 2 física (sonda RAM-only). Se decodifica el resultado.
2. PASS-MEASURED no es un GO automático: GE-154 revisa cobertura y márgenes y decide. Sólo entonces la fase 3 instala la build A/B volátil actual con el mismo
   script y el árbol GE-155 (niveles A/B, `slots.json` y `profile.txt`). El artefacto es idéntico al auditado
   (`a965d565…`).
   - En la consola: mapa → A hasta el final → mapa → B hasta el final → mapa → A.
   - Se recoge `groove-diag/log/ht3.log` y se restaura.
3. Si algún sitio da STOP, se corrige sólo ese margen con un cambio mínimo (p. ej. bajar `kMaxLoop`/`kMaxCall`) o,
   con evidencia, con el formateador entero. Se repiten la emulación y la fase 2.
4. Lo que queda sin probar antes de la fase 3: los destinos virtuales del SDK, los sitios no visitados y las rutas de
   error FS.

## 9. Resultados de d01ec0c (histórico)

- `check_inert_probe_arm64.py` sobre la build `--inert-probe`: PASS en el plan estático (39 sitios, 39 posiciones
  fail-closed), las entradas y el volcado.
- Las builds A/B real, A/B de emulación, volátil y persistente, recompiladas, son idénticas byte a byte a las
  auditadas en 3a55df7 (`a965d565…`, `49e587b3…`, `4b670763…`, `03037371…`).
- `check_ab_profile_arm64.py` sobre el A/B real: 39 sitios y 6 fronteras, PASS.
- T10 con los oráculos nuevos:

| Perfil | Casos |
|---|---|
| AB | 31/31 (28 + 3 negativos) |
| Volátil | 69/69 |
| Persistente | 69/69 |

- Las 3 pruebas negativas del oráculo pasan, es decir, el oráculo antiguo y las secuencias alteradas se rechazan.

## 10. Resultados (2026-11-30, sonda RAM-only)

- `tools/check_inert_probe_arm64.py` sobre la build `--inert-probe` (NSO `14f6d8f9…`): PASS.
  - Bloque: 2736 B en RW inicializado, imagen estática decodificada como INCONCLUSIVE (hkMain no ejecutado); 0
    imports; sin `lookupSymbol` ni `nn::fs`; ninguna entrada contiene svc/hvc/smc/brk, MSR ni acceso con base SP
    (autoprueba del escáner incluida).
  - Plan estático: 39 sitios en orden A/B, destinos = entradas, BL perfect → entrada 37, 0 escrituras de juego,
    status 0x100, installed 39, fail-closed en las 39 posiciones (installed = posición, status 5/7/10).
  - Entradas: las 39 con x0-x8/x18-x30/q0-q31/FPCR/FPSR aleatorios llegan intactas al original; cada una escribe sólo
    en su registro de 64 B; clases 64 KiB, 1 MiB, otra; inválidas por SP fuera, SP = tope, sin ThreadType, sin TLS y
    límites que desbordan; SP = base cuenta libre 0; mutación `mov x0, sp` detectada.
- `tools/test_decode_stack_probe.py`: 19/19.
- `tools/check_probe_reader.py`: 11 escenarios del lector contra un sys-botbase sintético (2 aceptados: estable y
  "cambia una vez"; 9 rechazados: cambia siempre, cabecera distinta del ELF, main distinto, RX distinto, lista
  rota, módulo ambiguo, puntero fuera de rango, desconexión, respuesta incompleta).
- `tools/test_phase2_script.py` (pwsh 7.4 sobre SD simulada con `-TestMockSd`): 18/18.
- A/B y demás perfiles recompilados desde este árbol, idénticos byte a byte a los auditados: A/B real ELF
  `a965d565656c38ea30e03d34e65717821af576b70922f91ddf080f774b4ee1b2` (NSO `032d94c6…`), A/B emulación `49e587b3…`,
  volátil `4b670763…`, persistente `03037371…`. `check_ab_profile_arm64.py`: PASS en real y emulación.
- T10: AB 31/31, volátil 69/69, persistente 69/69.

## 11. Resultados (2026-11-30, RX post-instalación y preflight; GE-154 7281913524)

- `tools/check_probe_reader.py`: modelo == instalación real de Hakkun en 10 longitudes (39 completa: 296 B del RX
  difieren del ELF, todos en `groove_probe_backup`); 22 escenarios del lector (3 aceptados, 19 rechazados, cada uno
  por el motivo esperado).
- `tools/check_inert_probe_arm64.py`: PASS. `tools/test_decode_stack_probe.py`: 19/19. `unittest discover tools`: 61 OK.
- `tools/test_phase2_script.py` (pwsh 7.4, SD simulada): 24/24 (nuevos: SHA de otro original en el compat report,
  tamaño distinto, sin `-ExternalCopy`, copia externa sin `subsdk4` verificado, Restore en otro volumen, cambio ajeno
  detectado ANTES de restaurar sin tocar nada, SHA completo fijado sin prefijo).
- Recompilado: sonda NSO `14f6d8f9…` / ELF `bf540522…` idénticos (el motor no cambia, el pin del script se mantiene);
  A/B real ELF `a965d565…` (NSO `032d94c6…`) y A/B emulación `49e587b3…` idénticos; `check_ab_profile_arm64.py` PASS.
- T10: AB 31/31, volátil 69/69, persistente 69/69.
