# Veredicto final de inventario para la fase observe-only (GE-152, t176u)

Estado: **análisis estático del informe `--detail` de la SD real + revisión de código + emulación. NO validado en hardware.**
La fase observe-only es una propuesta: **no hay autorización de instalación** ni de pruebas físicas. Nada de esto modifica la SD.

Fuentes:
- informe privado `compat_analyze/2 --detail` de la SD real (no se publica). Según el usuario, los cuatro archivos ExeFS se verificaron por hash contra la microSD;
- GE-154 7266259152 / 7266377350 / 7266377927;
- revisión Orochi a190d14 ([OROCHI_RECORDER_REVIEW.md](OROCHI_RECORDER_REVIEW.md));
- main retail privado, solo para comprobaciones locales.

No se publican binarios, IPS, bytes del juego ni código de Orochi (repo privado).

Consola declarada: Switch OLED, Atmosphère 1.12.1, FW 23.0.1, emuMMC RAW. La zona de archivos de la SD es la partición FAT/exFAT normal.

## 1. Inventario verificado

| Elemento | Hash (prefijo) | Identificación |
|---|---|---|
| `exefs/main` | `494c35e7` | main retail 03FF4A3B; hashes de text, rodata y data OK; ningún sitio del motor cambiado |
| `exefs/main.npdm` | `f9e0f494` | NPDM del Orochi Recorder (+svc 0x74, ACID modificado) |
| `exefs/subsdk1` | `4529038f` | Orochi Recorder (montaje `grooverec`, `sd:/Orochi/groove-recorder-*.v2`) |
| `exefs/subsdk4` | `db172f3c` | GrooveHT3 v0.5 (nuestro motor anterior; `module_name` GrooveHT3.nss) |
| subsdk0/2/3/5–9 | — | ausentes |
| `exefs_patches` | 107 IPS + 1 txt | **solo 1 IPS apunta al build 03FF4A3B**: `GrooveHT3/03FF4A3B….ips` (`2aff392f`). Las otras 106 son de sysmodules (bluetooth, btm, hid, SaltyNX, audio, bsd), con otros build IDs. Ninguna con build ID cero (el de los subsdk Hakkun) |
| romfs (LayeredFS) | — | reemplazo de una canción (cwv+wmb) y `ring/type_01/bg.*` (restos v0.x que v0.5 solo usa con un archivo ENABLE ausente). Una carpeta romfs renombrada (inactiva) y la caché `romfs_metadata.bin` |
| `sd:/groove` | 27 archivos | datos legados v0.3–v0.5 (gtl, saves, ht3.log, herramientas). Sin `slots.json`, `engine.json` ni estado de instalador |
| `sd:/groove-diag` | — | ausente |
| `sd:/Orochi` | 58 `.v2` + `log.txt` | ~151 MB en total; la mayor sesión ~43 MB |

**HoopDX:** ningún rastro activo en el alcance copiado:
- main retail, sin subsdk5/6;
- ninguna IPS para 03FF4A3B salvo la de GrooveHT3;
- ningún archivo con prefijo HoopDX (121c1aa3, 954b2773, 88303562, 08f72631, 32008218, 2db1421d) ni nombres hoop/restaurar/prueba.

Lo que haya fuera del alcance copiado no se ha revisado. Según GE-154, nombres o copias de seguridad sueltos no probarían una instalación.

## 2. Orochi Recorder: qué está probado y qué no

| Afirmación | Estado |
|---|---|
| El código a190d14 es compatible con el motor (wait, initSubScene, llamadas al original, archivos por sesión, H-B2) | **probado por revisión de fuente** (OROCHI_RECORDER_REVIEW.md) + modelo b2int |
| El subsdk1 instalado se comporta con la **configuración** completa de a190d14 | **evidencia fuerte**: 58/58 cabeceras con stage/wait/hoop/sfx/bgm/subscene/cues/threads=1, gameplay=84, 5 hooks nativos y selection_guard instalado con presupuesto 896. Los 46 sitios detectados en el binario están dentro de los 98 del código |
| El binario 4529038f es **byte a byte** el build de a190d14 | **NO probado**: el build no se ha reproducido (segfault de LTO en el lld local; su CI usa docker fijado). Otro commit con los mismos contadores daría las mismas cabeceras |
| Orden real de inicialización subsdk1 → subsdk4 | no acreditado (se cubre con los dos resultados esperados de §5) |
| Comportamiento en Horizon (hilos reales, teardown no cooperativo) | no probado (sin pruebas físicas) |

**Veredicto Orochi:**
- Compatible para observe-only, sin reservas: el observador solo lee 93 pares de palabras y el Recorder no puede alterarlo salvo con los 6 parches esperados de §5.
- Para la fase del motor: compatible según el código y la configuración instalada, con riesgo residual BAJA, condicionado a la identidad binaria (build fijado o commit en la cabecera) y a la fase 2.
- `compat_analyze` reclasifica con esa base (§7): ALTA→BAJA, MEDIA→INFO, solo si todas las cabeceras coinciden. Siempre deja constancia de que la identidad binaria no está reproducida.

## 3. IPS legada GrooveHT3 (`2aff392f`, 73 B)

- **Build:** 03FF4A3BEC96BDE3A2E37CE3AA4CAA0CAE8935A8, el del juego, así que Atmosphère la aplica.
- **Registros:** 5 de 8 B en 0xAE0B00, 0xAE0B08, 0xAE0B10, 0xAE0B18 y 0xAE0B20 (offset IPS − 0x100).
  - Es la tabla `kGrid` `0xAE07B8 + 1·0x1E0 + 9·0x28`: world 1, columna 9, filas 0–4.
  - Está fuera de `.text`: text termina en 0xA67000 y el MOD0 está en 0xA6706C, al principio de rodata.
  - En el main retail esas 5 celdas valen `(0,13)`. La IPS documentada (v0.3.9–v0.5, `docs/ENGINE_v0.5.0.md`) las cambia a `(1,41) (1,41) (1,77) (1,78) (1,67)`.
  - Esas 5 celdas, con sus valores, son exactamente las que el motor v0.5 registra y comprueba (`engine/src/main.cpp:2430`). El contenido de la IPS no se ha leído (no se envía), así que los valores se infieren de los registros y de la documentación.
- **Solapes:** ninguno con:
  - código;
  - las 93 firmas del observador;
  - los 63 sitios del motor;
  - 0x139140, 0x4D9DC0, 0x217960, 0x514D70;
  - InitGameplay 0x137050;
  - los hooks del Recorder (todos en text) ni sus datos (0 referencias a 0xAE0000–0xAE2000);
  - la barrera B2 (código en text).

  Las celdas A/B del motor nuevo son world 0 / col 9 (`0xAE0920`), otras celdas.
- **¿Redundante u obsoleta?** No mientras v0.5 esté instalado: es su complemento y coloca HT3, Double Hell y Multi en el mapa. Sin v0.5 activo, esas celdas lanzan los juegos nativos asociados.
- **Efecto conocido para la fase del motor** (MEDIA, `OROCHI_HOOPDX_COMPAT.md` §6): contamina el mapa inverso 0x1CD4E0, porque `rev(1,41)` y `rev(1,67)` apuntan a world 1. Eso no afecta a observe-only.
- **Recomendación:**
  - **No desactivarla ni moverla para observe-only.** No toca nada de lo que el observador lee, y quitarla rompería la regla de un único cambio por sesión.
  - Durante la sesión observe-only, quedarse en el menú y no entrar en las celdas world 1 / col 9.
  - Decidir su retirada, reversible, antes de la fase del motor junto con la retirada definitiva de v0.5. Comandos en §8, solo para entonces.

## 4. Veredicto por componente (observe-only)

| Componente | Riesgo | Acción para la sesión observe-only |
|---|---|---|
| main retail `494c35e7` | ninguno | no tocar |
| main.npdm Recorder `f9e0f494` | INFO | no tocar. El NPDM no decide qué subsdk se cargan (lo hace el Loader con los archivos de exefs) y concede svc 0x74 a los módulos Hakkun. Lo restaura su propio procedimiento, no nosotros |
| subsdk1 Orochi Recorder `4529038f` | BAJA | mantener activo. Resultado esperado del observador en §5. Grabará una sesión `.v2` nueva |
| subsdk4 GrooveHT3 v0.5 `db172f3c` | MEDIA (operación: es el slot destino) | sustitución **temporal** por el observador `e949686d` según FASE1B_WINDOWS_ES.md (copia de seguridad con SHA completo, restauración byte a byte; §6). Mientras tanto, HT3, Double Hell y Multi de v0.5 no existen |
| IPS legada `2aff392f` | INFO (MEDIA para la fase del motor) | mantener. No entrar en world 1 / col 9 |
| HoopDX | ninguno (sin rastros activos) | ninguna |
| Otras 106 IPS y SaltyNX txt | INFO (otros build IDs) | no tocar |
| romfs LayeredFS | INFO | no tocar |
| `sd:/Orochi` | INFO | no tocar. Tras la sesión, tendrá **1 `.v2` nuevo** y `log.txt` puede cambiar: es esperado |
| `sd:/groove` | INFO | no tocar. El observador no lo lee ni lo escribe; `ht3.log` no debe cambiar (v0.5 ausente) |
| `sd:/groove-diag` | — | debe seguir **ausente**. Si aparece, es inesperado: detenerse |

## 5. Resultado esperado del observador con el Recorder instalado

El observador (`engine/src/observe.cpp`) compara de forma estricta 93 pares de palabras.
- El Recorder a190d14 engancha 6 funciones firmadas: wait 0x514D70, playBgm 0x139140, appendThread 0x5153A0, hoop 0x217960, queuePreload 0x4D9DC0 y getScene 0x4DAA70.
- Las cabeceras confirman las 6 instaladas (wait, bgm, threads, hoop, subscene, cues = 1).
- El trampolín Hakkun cambia la 1.ª palabra (B imm26) y deja la 2.ª intacta.

Ejecutado con el hkMain enlazado del observador (`tools/check_observe_recorder.py`, ELF del build observe, NSO `e949686d`):

| Orden de inicialización | Resultado esperado |
|---|---|
| observador antes que el Recorder | `version=1 status=4 checked=93 mismatches=0 first_mismatch=0` |
| Recorder antes (instalación completa) | `version=1 status=3 checked=93 mismatches=6 first_mismatch=0x514d70` |

- **Fuera de estas dos tuplas** (status 1 o 2, status 3 con `mismatches≠6` o con `first_mismatch≠0x514d70`): no lo explica el Recorder tal como lo describen sus cabeceras. Preservar la evidencia y retirar el observador.
- **Status 3 con 6/0x514d70:** es *compatible* con la intervención del Recorder, pero no acredita la causa. No es corrupción. No se reclasifica como 4, no se desactiva la verificación ni Orochi (coincide con FASE1B_WINDOWS_ES.md, 7ead001).

`tools/observe_recorder_overlap.py` (GE-151, 7ead001) cruza las ventanas con el inventario; da los mismos seis offsets en el orden del observador (10, 20, 23, 31, 44, 46). `check_observe_recorder.py` añade la ejecución real del hkMain enlazado y la tupla exacta.

Límite: el observador solo informa del número de discrepancias y de la primera, así que no puede probar *cuáles* son las 6.

Propuestas para GE-151 (no aplicadas):
- que `read_observe_result.py` clasifique 3/6/0x514d70 como "esperado con Recorder a190d14";
- un mapa de 93 bits (12 B) de firmas discrepantes en `Observation`, para distinguir las esperadas de las inesperadas sin ambigüedad.

## 6. Destino y reversión: auditoría de FASE1B_WINDOWS_ES.md (7ead001, pendiente de autorización)

GE-151 publicó en 7ead001 el procedimiento de sustitución temporal de `exefs/subsdk4`, que reemplaza la hipótesis de ruta libre de `PRIMERA_PRUEBA_ANDROID_ES.md`. Auditado contra este inventario:

**Coincide con lo que pide este veredicto:**
- slot subsdk4 ocupado: copia fuera de la SD con SHA completo `db172f3c…` y `RequireHash` antes y después;
- observador `e949686d…`, ZIP y manifiesto comprobados con aborto si difieren;
- NPDM, subsdk1 e IPS intactos; quedarse en la pantalla de título sin entrar en world 1 / col 9;
- comparación de exefs, IPS y `groove/` antes y después;
- recuperación ante copia parcial;
- JKSV y copia de los mods como requisito previo.

**Observaciones (BAJA, no bloquean):**
1. **`sd:/Orochi`.** No se inventaría (correcto, porque cambiará). Añadir una nota: tras la sesión debe haber **un `.v2` nuevo** y quizá un `log.txt` distinto. Ningún otro cambio en esa carpeta.
2. **`groove-diag`.** Comprobar que sigue ausente después de la sesión. El observador no crea archivos.
3. **`romfs_metadata.bin`.** Es la caché de Atmosphère de la carpeta del título y puede regenerarse. No se compara en el procedimiento, y así debe seguir.
4. **Carga de subsdk4 con este NPDM.** Ni el nombre ni el hash bastan, como dice el propio documento. La sesión de control A con v0.5, con `ht3.log` actualizado en esa misma sesión, acredita la carga del slot con el NPDM vigente. En §2 el inventario de `groove/` se toma *después* del control A, así que eso es coherente.
5. **Resultado del observador.** Añadir la tupla exacta de §5 (status 4, o 3/93/6/0x514d70) como "compatible con el Recorder", con la misma cautela sobre la causa.

El NPDM no impide la sustitución: el Loader carga los subsdk presentes en exefs, y el NPDM actual concede svc 0x74, que usan los módulos Hakkun. El observador tiene build ID cero y no hay ninguna IPS con ese nombre, así que no se le aplica ninguna.

## 7. Cambios en herramientas (este commit)

- `compat_analyze.py`:
  - `reclassify_by_source`: hooks de llamadas del motor de un Recorder con cabeceras completas a190d14 pasan de ALTA→BAJA y MEDIA→INFO, con campo `basis`;
  - `reanalyze` ahora vuelve a cruzar las IPS del informe previo (antes se perdían);
  - identificación de la IPS legada por sus 5 registros;
  - el elemento pendiente de Orochi pasa a "binario no reproducido".
  - Con el informe real: **ALTA 2 → 0, MEDIA 27 → 1** (solo la IPS legada), BAJA 2, INFO 26.
- `check_observe_recorder.py`: resultado esperado de §5.
- Pruebas:
  - compat: 22 OK;
  - observador ARM64 (`check_observe_arm64.py` sobre el build observe): OK;
  - T10 b2int: **66/66** en los dos perfiles con b099fd4 (7ead001 solo añade documentación y una herramienta offline) (el motor no ha cambiado; b2int y sched sí cambiaron en 1dd6e3c);
  - `test_stack_sampling`: OK.

## 8. Comandos para la retirada reversible de la IPS (solo en la fase del motor, no ahora)

```powershell
# SD en E:, consola apagada. Mueve (no borra) la IPS fuera de atmosphere y comprueba el hash en cada paso.
$I="E:\atmosphere\exefs_patches\GrooveHT3\03FF4A3BEC96BDE3A2E37CE3AA4CAA0CAE8935A8.ips"; $K="E:\groove-ips-desactivada"
$h=(Get-FileHash -Algorithm SHA256 -LiteralPath $I).Hash.ToLower()
if ($h -ne "2aff392f7ade9e699efa2f008d3bdb31581c19feb72f9a05daf7e2f1767a93f6") { throw "hash inesperado: $h" }
New-Item -ItemType Directory -Path $K -ErrorAction Stop | Out-Null
Copy-Item -LiteralPath $I -Destination "$env:USERPROFILE\Desktop\GrooveHT3-legacy.ips"   # copia en el PC
Move-Item -LiteralPath $I -Destination $K
if ((Get-FileHash -Algorithm SHA256 -LiteralPath "$K\03FF4A3BEC96BDE3A2E37CE3AA4CAA0CAE8935A8.ips").Hash.ToLower() -ne $h) { throw "copia distinta" }
# Restaurar: Move-Item -LiteralPath "$K\03FF4A3BEC96BDE3A2E37CE3AA4CAA0CAE8935A8.ips" -Destination "E:\atmosphere\exefs_patches\GrooveHT3\"
```

## 9. Precondiciones pendientes antes de observe-only

1. Autorización expresa del usuario para la sesión y para la ruta `exefs/subsdk4` (sustitución temporal).
2. Exportación **JKSV** verificada, copia de los mods fuera de la SD y copia de seguridad de subsdk4 con SHA completo (FASE1B_WINDOWS_ES.md §2).
3. Aceptación de GE-154 del lector y del resultado esperado de §5 (status 4, o 3/6/0x514d70).
4. Sesión de control A con el conjunto actual (v0.5 + Recorder + IPS) que llegue al menú.
5. Para la fase del motor, no para observe-only:
   - identidad binaria del Recorder (build fijado de a190d14 o commit en la cabecera);
   - decisión sobre la IPS legada y v0.5;
   - orden de inicialización acreditado.
