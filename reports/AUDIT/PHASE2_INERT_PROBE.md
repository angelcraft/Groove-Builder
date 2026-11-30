# Fase 2 física: sonda inerte de pila (GE-154, 7268023100)

Preparación solamente. Nada se ha instalado ni probado en la consola. El binario `subsdk4` es privado: no se publica
ni se commitea. Se entrega aparte con su SHA-256.

## 1. Lo que pide GE-154 y dónde se cubre

| Petición | Estado |
|---|---|
| Protocolo mínimo de fase 2: hooks inertes, sin adopción A/B y sin escrituras de saves | §2 perfil `--inert-probe`, §5 procedimiento |
| Medir el SP y los límites reales por sitio, con guardas verificadas ANTES de marcos grandes, sin confundir muestra con cota | §3 |
| Exclusión, publicación, propiedad y rollback de Hakkun (HookOneInstr y fallo parcial) | §4 |
| Criterios de parada y plan reversible exacto, sin instalar todavía | §5 y `tools/windows/phase2_inert_probe.ps1` |
| Aserciones exactas de cues (orden, args y slot) pendientes de 7267490811 | §6 |
| B2 fail-closed | Se mantiene. El motor A/B no cambia: sus artefactos son idénticos byte a byte |
| Prioridad: candidato A/B volátil, sin ampliar alcance | §7 |

## 2. Perfil inerte (`tools/build_engine.py --inert-probe`)

Fuentes: `engine/src/probe.cpp` y `engine/src/probe_entries.S`. Es un ejecutable propio, como `observe.cpp`: no enlaza
`main.cpp`, el motor ni GTF. Usa el loader normal (alias RW).

`hkMain` hace lo siguiente:
- Comprueba el build id 03FF4A3B y las mismas firmas que el A/B (`kSigs`, `kSigsB2`, `kSigsMulti`, `kSigsV0`).
- Instala los 39 sitios A/B en el mismo orden y con las mismas fronteras fail-closed: B2 con H-B2 al final, después
  R21 con el ctor al final y por último V0 con MapInit al final. El BL del sitio perfect se comprueba antes (destino
  `0x2CC0` y rango de ±128 MiB).
- No resuelve símbolos del SDK, no usa FS y no escribe en el juego salvo las 39 instalaciones.

Cada hook, en ensamblador:
- Usa sólo x9-x17 y NZCV, que son scratch del llamador en una frontera de función según AAPCS64. Usa 0 bytes de pila
  en el camino normal.
- Lee `TPIDRRO_EL0+0x1F8`, que es el `nn::os::ThreadType*`. En el SDK 21.4, `+0x50` es la pila en uso y `+0x58` su
  tamaño (verificado en `ThreadManager::CreateThread` y en la entrada de hilo del SDK).
- Registra por sitio: cuenta, D = tope − SP (máximo), libre = SP − base (mínimo) y la clase de pila (64 KiB, 1 MiB u
  otra).
- Si el SP queda fuera del rango, o no hay ThreadType, usa `svcQueryMemory` con un búfer de 96 B en pila y lo registra
  aparte.
- Continúa en el backup del trampolín de Hakkun. En el sitio perfect continúa en el callee original del BL, con
  x30 = sitio + 4.

No hay adopción A/B, ni escrituras de saves, ni lecturas del juego.

El volcado ocurre sólo en V0 MapInit y sólo si se cumplen todas estas condiciones:
- Libre verificado ≥ 192 KiB: por ThreadType o, si falta, por una región de `QueryMemory` ≤ 1 MiB + 64 KiB.
- `ht3sd:/groove-diag/profile.txt` es exactamente `groove-diag/1\n`.
- Han pasado al menos 5 s desde el último volcado.

Cuando se cumplen:
- Guarda x0-x8, x18, x29, x30 y q0-q7 en un marco de 240 B.
- Pinta 64 KiB por debajo del SP, ejecuta las llamadas FS y mide la profundidad SDK real (una muestra).
- Escribe `ht3sd:/groove-diag/log/stack_probe.bin` (2736 B) y nada más.
- Nunca vuelca en un hilo de 64 KiB.

Las llamadas FS son `MountSdCard`, `OpenFile`, `GetFileSize`, `ReadFile`, `CreateDirectory`, `CreateFile`, `WriteFile`
y `CloseFile`.

Verificación (`tools/check_inert_probe_arm64.py`, PASS):
- Plan estático sobre el ELF real: 39 sitios en el orden A/B, cada destino es su entrada, el BL perfect apunta a la
  entrada 37, 0 escrituras de juego, 0 lookups, estado 0x100. Es fail-closed en las 39 posiciones.
- Entradas: las 39 se ejecutan con registros aleatorios. x0-x8, x18-x30, SP y q0-q31 llegan intactos al original.
  Las estadísticas son exactas.
- Ramas de `QueryMemory`: con clobber de x9-x17 modelado y con svc fallido. Una mutación (`mov x0, sp`) se detecta.
- Volcado: el perfil exacto es obligatorio. Con perfil `/2`, sin salto de línea o ausente, no escribe. Tampoco escribe
  en hilos de 64 KiB ni con < 192 KiB libres. La rama `QueryMemory` vuelca sin pintar. No hay escrituras bajo la base
  de la pila ni fuera de módulo, pila o FS falso. La profundidad SDK simulada de 6000 B se mide como 6160 B.
- La compilación es reproducible: dos compilaciones limpias dan el mismo NSO.

## 3. Medición: qué es y qué no es

- D por sitio es el máximo de las ejecuciones muestreadas: una muestra, no una cota.
- La profundidad FS medida es una muestra del camino real usado en ese volcado.
- El necesario por sitio en A/B, N, es el mayor de dos valores: la cota propia estática del grupo, o el SP en la
  primera llamada externa más max(15 024 B, FS medido). Valores de N:

| Grupo | N |
|---|---|
| V0 | 22 688 B |
| H-B2 | 16 784 B |
| B2 tripwires y R21 | 21 744 B |

- Regla en `tools/decode_stack_probe.py`: un sitio es GO sólo con muestra válida por ThreadType y
  D + N + 8 KiB ≤ tamaño de pila.
- GO significa "sin evidencia en contra", no "probado".
- Siguen sin cubrir: los destinos virtuales del SDK, las rutas de error y access-log, y los callees originales del
  Runner (wait/join/signal/destructor), que ejecuta el juego tanto con la sonda como sin ella. Tampoco se cubren los
  sitios no visitados durante la prueba.
- No se usó evidencia de Orochi en esta pasada (repositorio privado y de sólo lectura; no se copió nada).

## 4. Hakkun: exclusión, publicación, propiedad y fallo parcial

- **Exclusión.** Las 39 escrituras ocurren en `hkMain`, dentro de `__module_entry__` de rtld y antes de `nnMain`.
  Todavía no existe ningún hilo creado por el juego: el único creador, `0x4DFA20`, se llama desde código del juego
  posterior a `nnMain`. Los hilos del SDK no ejecutan las funciones del juego enganchadas. Es un argumento, no una
  prueba física.
- **Publicación.**
  - `RoModule::writeRo` copia los bytes al alias RW y llama a `clearCache`, que en aarch64 es
    `__builtin___clear_cache`: limpieza dc/ic en el dominio inner-shareable con dsb e isb.
  - Los hilos del juego empiezan después, al volver del kernel, lo que sincroniza el contexto.
  - El estado de la sonda (`.bss` y `minFree`) se escribe en `hkMain`, antes de cualquier hook.
  - En el A/B, `gV0Live` usa store-release y acquire en el despacho.
- **Propiedad.**
  - Cada `HookNInstr` guarda las palabras originales (`mOrigInstrs`) y podría desinstalarse con `uninstall()`, pero
    nada lo llama.
  - El backup estático del trampolín es exclusivo de su sitio (un array propio de 39 entradas en
    `.text.trampolines_static`).
  - `HookOneInstr` del sitio perfect: la sonda usa un envoltorio out-of-line (`ProbeOneInstr::installAtOffset`) con
    la misma firma que en el A/B, para que la comprobación estática lo intercepte.
- **Fallo parcial.**
  1. Una instalación fallida deja ese sitio intacto: `HookNInstr::installAtOffset` limpia su estado si `writeRo`
     falla. `writeRo` sólo falla por precondiciones deterministas (alias no mapeado o fuera de rango).
  2. Los sitios ya instalados quedan instalados, sin rollback en caliente. Son pass-through por construcción:
     - los tripwires B2 actúan sólo con `gB2.active`, que requiere `gB2Installed`;
     - el worker y el dtor de R21 actúan sólo sobre `gMultiStage`, que asigna únicamente el ctor con `gMultiActive`;
     - el despacho V0 llama al original mientras `installComplete()` (`gV0Live`) sea falso;
     - en la sonda, todos son inertes.
  3. Un `HK_ASSERT` al construir el backup aborta el arranque. Es una parada total y se recupera con la restauración.
  4. El rollback es offline: el script restaura byte a byte el `subsdk4` y verifica el inventario de exefs.
  - Comprobado en emulación: un fallo en cada una de las 39 posiciones no instala nada posterior (estado 5, 7 o 10).

## 5. Procedimiento reversible (Windows). Requiere autorización del propietario

Preparación:
1. En la consola, haz una copia de seguridad del save con JKSV. No es opcional.
2. Copia en el PC el `subsdk4` privado de la sonda y anota su SHA-256 (`09557CDC…4C31`).
3. Con la SD montada, por ejemplo como `E:`, en PowerShell desde la carpeta del repositorio:

```powershell
Get-FileHash -Algorithm SHA256 "E:\atmosphere\contents\0100D9F01D474000\exefs\subsdk4"   # si existe, anota el hash
.\tools\windows\phase2_inert_probe.ps1 -Action Install -Sd E:\ -Probe C:\ruta\privada\subsdk4 `
    -ProbeSha256 09557CDCFC9501E4709D5598B1E6078C718C4C08632F533B28716773354E4C31 -ReplaceSha256 <hash anotado>
.\tools\windows\phase2_inert_probe.ps1 -Action Status -Sd E:\
```

El script sólo cambia `exefs\subsdk4` (con copia en `%USERPROFILE%\GrooveCompat\phase2`) y crea
`E:\groove-diag\profile.txt` si no existe. Verifica que el resto de exefs no cambia.

No toca `exefs_patches` (IPS), ni otros módulos (Orochi), ni `E:\groove`, ni los saves.

Prueba en la consola:
1. Arranca el juego y llega al mapa (primer volcado).
2. Mueve el cursor por varias celdas.
3. Juega un juego normal y un Remix 21 nativo hasta el final, volviendo al mapa después de cada uno.
4. Espera 10 s en el mapa y cierra el juego desde HOME.

Recogida y restauración:

```powershell
.\tools\windows\phase2_inert_probe.ps1 -Action Collect -Sd E:\
.\tools\windows\phase2_inert_probe.ps1 -Action Restore -Sd E:\
.\tools\windows\phase2_inert_probe.ps1 -Action Status  -Sd E:\
```

Qué devolver:
- El `stack_probe_*.bin` recogido (sólo contiene offsets y números).
- Las líneas `INSTALLED`, `COLLECTED` y `RESTORED` (hashes).
- Qué jugaste y si notaste cualquier diferencia.

No devuelvas el `subsdk4` ni copias de la SD.

Resultado esperado:
- El juego se comporta exactamente como sin el módulo. Las funciones Groove previas no están durante la prueba, y es
  normal.
- `stack_probe.bin` tiene 2736 B, magic `GRVPRB01`, estado 0x100, 39 instalados y flushes ≥ 1.
- El decodificador da GO en los sitios visitados.

Criterios de parada (restaurar enseguida y avisar):

| Código | Criterio |
|---|---|
| A1 | Cuelgue, error de Atmosphère o reinicio |
| A2 | Cualquier diferencia de comportamiento (congelación, audio, escena incorrecta) |
| A3 | No hay `stack_probe.bin` después de volver al mapa dos veces |
| A4 | Estado ≠ 0x100 o instalados ≠ 39 |
| A5 | STOP en algún sitio del decodificador |
| A6 | `paintOverflow` > 0 o FS medido > 15 024 B (se reevalúa el margen) |
| A7 | El script no confirma la restauración byte a byte |

El juego guarda su progreso nativo como siempre. La sonda no escribe saves. Si quieres volver al estado previo,
restaura el save con JKSV.

## 6. Aserciones de cues (7267490811)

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

## 7. Camino más corto al primer A/B jugable (sin funciones nuevas)

1. GE-154 revisa este paquete y el propietario autoriza la fase 2 física (sonda inerte). Se decodifica el resultado.
2. Si todo da GO y no se cumple ningún criterio de parada, la fase 3 instala la build A/B volátil actual con el mismo
   script y el árbol GE-155 (niveles A/B, `slots.json` y `profile.txt`). El artefacto es idéntico al auditado
   (`a965d565…`).
   - En la consola: mapa → A hasta el final → mapa → B hasta el final → mapa → A.
   - Se recoge `groove-diag/log/ht3.log` y se restaura.
3. Si algún sitio da STOP, se corrige sólo ese margen con un cambio mínimo (p. ej. bajar `kMaxLoop`/`kMaxCall`) o,
   con evidencia, con el formateador entero. Se repiten la emulación y la fase 2.
4. Lo que queda sin probar antes de la fase 3: los destinos virtuales del SDK, los sitios no visitados y las rutas de
   error FS.

## 8. Resultados en emulación (2026-11-30)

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
