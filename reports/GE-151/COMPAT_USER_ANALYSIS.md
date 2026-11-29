# Análisis de compatibilidad con los mods instalados del propietario (GE-152, t172u)

Autor: Grok (auditor). Base: `18c5ab1`. Revisión 2 (t172u/t174u): datos reales del informe del propietario, re-cruzados con `compat_analyze/2 --reanalyze`. **Sin instalación ni pruebas físicas.** Este documento no reproduce el
informe del propietario: sólo resume datos saneados (offsets, nombres de función públicos, severidades). Ningún
binario del juego, de Orochi ni de HoopDX se publica.

## 0. Resumen

- **No se aprueba la compatibilidad.** Con la lógica actual el informe del propietario da **ALTA=2, MEDIA=26**
  (el informe v1 decía 0/0/0/0: ver §1.3). Todo viene de un único módulo, el Orochi Recorder en `subsdk1`.
- El Recorder **sí engancha las cuatro direcciones** `0x139140`, `0x4D9DC0`, `0x217960`, `0x514D70` (alta
  confianza, patrón `installAtMainOffset`). No engancha ningún sitio que engancha el motor.
- `exefs/main` es el **main retail original** (prefijo `494c35e7`, NSO comprimido; build `03FF4A3B` correcto;
  0 sitios del motor cambiados). No coincide con ningún main HoopDX v0.1–v0.7: **HoopDX no está instalado en exefs**.
- `subsdk4` es nuestro motor anterior (GrooveHT3 v0.5, prefijo `db172f3c`): se sustituye y se restaura.
- La copia contiene marcadores de prueba (un `.txt` placeholder en exefs y romfs, una partida "keepme" y un
  `config.ini` de otro homebrew): **hay que confirmar que es una copia de la SD real** y no un árbol de prueba
  (lo pide también GE-154).

## 1. Orochi Recorder instalado (`subsdk1`, prefijo `4529038f`)

### 1.1 Identidad (datos saneados)

- Esqueleto Orochi: Hakkun (un instalador, `installAtMainOffset`) + base de datos Sail embebida (147 símbolos, sin
  búsquedas por símbolo), cadenas de Orochi. Sin nombre de módulo ni Build ID (ceros).
- Propio del Recorder: montaje SD **`grooverec`** (distinto de `ht3sd` del motor: sin conflicto de montaje),
  escribe ficheros `groove-recorder-<n>.v2` bajo `Orochi/` de la SD; imports `nn::fs` (crear/abrir/escribir) y
  `nn::os` (crea e inicia **un hilo propio**); SVC de bloqueo (`ArbitrateLock/Unlock`), `SleepThread`,
  `OutputDebugString`. Es un **grabador de eventos**, no un contenido de remix.
- Orden de carga presunto: `subsdk1` antes que `subsdk4` → sus hooks ya están puestos cuando el motor comprueba
  firmas, y el motor los acepta en las funciones que sólo llama.

### 1.2 Diferencia con las 8 versiones públicas (por offset; 46 hooks de confianza alta)

| Commit | Fecha | Coinciden | Faltan | Extra |
|---|---|---|---|---|
| `dd58f3f` | 2026-11-03 | 1/4 | 3 (`0x416220` Remix 20, `0x4EFE80`, `0x509E10`) | 45 |
| `abbd95f` | 2026-08-11 | 1/5 | 4 | 45 |
| `f8c4bc8` | 2026-08-09 | 1/23 | 22 | 45 |
| `ee11c56` | 2026-08-08 | 1/21 | 20 | 45 |
| `ddf2c47` | 2026-07-30 | 1/11 | 10 | 45 |
| `2783897` | 2026-07-17 | 1/10 | 9 | 45 |
| `fe8cb01` | 2026-07-11 | 1/15 | 14 | 45 |
| `84bfcec` | 2026-07-10 | **1/2** (más cercana) | 1 (`0x509E10`) | 45 |

- Común con todas: sólo `0x50CBA0` (init de Orochi). **Sin sitios movidos** (ningún par falta/extra a ≤0x100).
  Similitud con la más cercana: 0,021. Hooks por símbolo Sail: ninguno.
- **Añadidos** (45): `Scene::scheduleSFX 0x12BFF0`, `startupBGM 0x139140`, `StageFactory::create 0x488940`,
  `initSubScene 0x4D9DC0`, `SeqThread::wait 0x514D70`, `SceneRing::hoop 0x217960`; **24 funciones de cue** que los
  charts del motor también llaman (BRUSH, CARS, COOKING, CRAB×2, DANCER×2, FLYDISC, HAMMER, HUNGRY, HURDLE, INSECT,
  KAERU, MOON, PARASOL, PUMPUP, PUTILABO, ROLLING, SAMURAI, SOCCER, SOFTCATCH, THUNDER×2, WIPER); 10 funciones de
  escena que el motor no usa (Bacteria, Birds y otras); 2 sin nombre (`0x12A690`, `0x12DD60`).
  Medio (1): `0x299C`, que aparece igual en `subsdk4`: probable falso positivo.
- **Quitados** respecto a `dd58f3f`: la entrada del Remix 20 (`0x416220`), `0x4EFE80` y `0x509E10`. No reemplaza
  el Remix 20 ni llama a `InitGameplay`.
- **Veredicto: fork/derivado ("Groove Recorder")**, no una versión pública ni una variante de una: comparte el
  esqueleto de Orochi y su init, pero el conjunto de hooks es otro.

### 1.3 Por qué el informe v1 decía "0 conflictos"

1. v1 sólo cruzaba los hooks ajenos con los **sitios que engancha** el motor (`ENGINE_SITES`); el Recorder engancha
   sólo funciones que el motor **llama**. `compat_analyze/2` añade `ENGINE_CALLS` (102 funciones, sincronizadas con
   `sigs.hpp`/`cuefns.hpp` por test) → filas `hooked_engine_call`.
2. Corregido ahora: las llamadas de alto riesgo (`SeqThread` wait/stop/ctor/push/pop/restore/append,
   `initSubScene`/getScene/waitSlotLoaded, `setNextScene`, join/signal, `GameNew`, salida a menú/resultados) cuentan como **ALTA**; el resto como MEDIA.
3. Corregido: v1 imprimía la semántica de `dd58f3f` (Remix 20, `InitGameplay`) para cualquier módulo con cadenas
   de Orochi; ahora sólo se dice lo que tiene el binario.
4. Corregido: `main` retail comprimido (`494c35e7`) salía como "desconocido"; ahora se reconoce.
5. Nuevo `--reanalyze <compat_report.json>`: aplica la lógica actual a un informe anterior, sin binarios.
   También avisa de ficheros de exefs que el cargador ignora, de carpetas bajo `contents/<título>` que Atmosphère no
   carga, y de hooks sin nombre.

## 2. Las cuatro direcciones con los datos reales

En el informe, las cuatro son **hooks del Recorder** (confianza alta). El motor sólo las **llama**:
`checkSigList`/`checkCueFns` aceptan el hook ajeno y nuestras llamadas pasan por su hook. Ninguna versión pública
de Orochi las engancha. Los mains HoopDX no las tocan, y aquí no hay HoopDX.

| Offset | Función | Quién la engancha | ¿Solapa un sitio del motor? | Alcance del motor (emulación T10) | Severidad | Qué falta |
|---|---|---|---|---|---|---|
| `0x139140` | `Stage::startupBGM` (`playBgm`) | Recorder | No (llamada, `kSigs` hookSite=false) | Una vez por intento de sesión (también tras Retry); no en B2 ni en el mapa | **MEDIA** | ¿Llama a `orig`? Si no, la sesión queda sin BGM o el `wait` siguiente no avanza |
| `0x4D9DC0` | `StageRemix::initSubScene` (`queuePreload`) | Recorder | No (llamada, `kSigsMulti`) | Precarga de escenas Multi/V0, una vez por intento; no en B2 | **ALTA** | ¿Guarda punteros de escena entre stages? (H-B2 los libera) |
| `0x217960` | `SceneRing::hoop` | Recorder | No (cue `RING`, `cuefns.hpp`) | Sólo si el chart tiene cues RING (el chart A del kit físico sí; el árbol de la prueba T10 persistente no) | **MEDIA** | Si sólo registra el evento y llama a `orig`, sin efecto |
| `0x514D70` | `SeqThread::wait` | Recorder | No (llamada) | Cada espera de cada hilo Seq (7 en el escenario; cada frame en consola) y en la salida cooperativa de la barrera B2 | **ALTA** | ¿Bloquea (toma un lock, espera a su hilo de escritura) o lee el stage? Un bloqueo aquí rompe el teardown |

Los 24 hooks de cue que comparte con nuestros charts son MEDIA (registro de eventos, el mismo análisis que `hoop`).
`StageFactory::create 0x488940` está por encima de nuestros hooks de ctor R21/HT2: es INFO si llama a `orig` con
los mismos argumentos.

Emulación (casos `Foreign/*`, `18c5ab1` + este commit): con envoltorios passthrough en las cuatro direcciones y en
`0x137050`, una sesión A con Retry, los dos teardowns B2 y la vuelta al mapa no cambian. Esto **no** prueba el
comportamiento real del Recorder (su cuerpo es desconocido: lock y hilo propio). Hasta revisarlo, las dos ALTA
bloquean la aprobación con el Recorder activo.

## 3. Información que falta antes de aprobar (refinada con el informe real)

1. **Origen de la copia**: confirmar que es la SD real. Los marcadores (`.txt` en exefs y romfs, una partida
   "keepme", un `config.ini` de otro homebrew) parecen de un árbol de prueba.
2. **Recorder: origen y código** (repositorio, rama o commit), o al menos si sus hooks llaman a `orig` y cómo
   envuelve `wait` e `initSubScene` (¿toma su lock en el hilo del juego? ¿espera a su hilo de escritura?).
3. **Volver a ejecutar** `compat_analyze/2 --detail` sobre la copia completa. Da hashes por segmento, imports y
   todas las referencias a main; sustituye a v1. Se puede reenviar sólo el JSON.
4. `atmosphere/exefs_patches/`: no está en la copia. Confirmar si existe (aunque esté vacía). **Ausente no está
   demostrado.**
5. `sd:/Orochi/` (y lo que escribe `grooverec`): no se copió. Basta con la lista de nombres y la primera línea de
   un log, no el contenido.
6. romfs: hay sustituciones del fondo Ring (tipo 01) y de una canción de Showtime. Son informativas, pero hay que
   confirmar que no chocan con los recursos que usa el motor en Ring. La carpeta romfs alternativa desactivada no la
   carga Atmosphère.
7. HoopDX: no está en exefs (main retail, sin subsdk5/6). Confirmar si se desinstaló o si nunca estuvo.
8. `sd:/groove/` tiene `.installer.mutex` y `engine.json` del motor v0.5: es estado del instalador, **no tocarlo a
   mano**. Confirmar que no hay `.installer/lock` ni `journal.json` pendientes.
9. Versión de Atmosphère y del firmware (I7).
10. Orden real de carga: sólo se acredita en la fase 2 (líneas "already hooked").

No se piden recursos propietarios: basta con listados, hashes y el JSON del analizador.

## 3b. IDs A/B: kit del motor y modo diagnóstico del instalador (t174u; sin cambios en el instalador)

Comprobado en local con `diag.build_plan` de `grok/groove-package-validator` (`1c019d2`) y con el cargador del
motor (`engine/src/v0_loader.cpp` vía `tests/v0_loader_bridge.cpp`), un proceso por caso:

| Paquetes dados al modo diagnóstico | `build_plan` | Cargador del motor (load / A / B) |
|---|---|---|
| Corpus GE-155 `synthetic-a-1.0.0` + `synthetic-b-1.0.0` (`…e291e52f…`, `…2247d7d8…`) | OK | 1 / 1 / 1 |
| Kit anterior a `874f9e6` (`org.groovebuilder.v0.a.4c38ff8c…`, `…v0.b.3a503e65…`) | **rechazado** `DIAG_PACKAGE_NOT_ALLOWED` | — |
| Ese kit con `--allow-package-id` ×2 | OK | 1 / 1 / 1 |
| Kit en orden B, A | OK, **B en la ranura 0** | 1 / 1 / 1 |
| Kit de `874f9e6` (ids del corpus, versión 1.2.0) vía `stage_v0_diag_test.py` | OK (hashes `bd70212d`/`fb8e72ac` = los de `CONTINUE_HERE`) | 1 / 1 / 1 |

- **Discrepancia 1 (ids): corregida por `874f9e6`** (Codex, 2026-11-29 19:14 CET). El kit usa ahora los dos ids que
  admite por defecto el modo diagnóstico.
- Repetido con el árbol preparado por el instalador real (`stage_v0_diag_test.py`, PIN `1c019d2`):
  - T10 volátil **65/65** (19 casos Retry; A→B→A con los ids `e291e52f`, `2247d7d8`, `e291e52f`, fase 6 en las tres
    vueltas, 0 cambios en la SD, 0 faults);
  - T10 persistente **65/65** (árbol persistente anterior, ids antiguos);
  - `check_v0_arm64 --installed-registry` OK en los perfiles volátil y persistente;
  - `test_v0_loader` 4/4.
- **Quedan tres puntos** (sólo informo; el instalador es de otro worker):
  1. **Orden de ranuras:** la ranura sale del orden de los argumentos, no del id. `stage_v0_diag_test.py` fija A y
     luego B, pero un uso manual con B, A cambia lo que se valida sin aviso. Propuesta: ordenar por id conocido o
     mostrar la asignación.
  2. **Mismo id con otro contenido:** el kit 1.2.0 (RING/KAERU) y el corpus 1.0.0/1.1.0 comparten ids. En el perfil
     volátil no se guarda progreso. En el perfil normal, las partidas (`custom-saves/<id>.gsv`) se compartirían entre
     contenidos distintos. Usarlo sólo en SD de pruebas, como dice `CONTINUE_HERE`.
  3. **Árbol persistente con ids antiguos:** el árbol persistente de T10 sigue con los ids antiguos. Para el kit
     físico del perfil normal habría que volver a prepararlo con el instalador en modo normal.

## 4. Auditoría breve de `18c5ab1` (Codex, 2026-11-29 17:24 CET)

- `installComplete` en el backend V0: hasta que la instalación termina y publica `gV0Live` (store release), todo
  hook V0 hace passthrough (`groove_v0_dispatch` → `call`). Cubre la instalación parcial: si `installV0` falla, los
  trampolines ya puestos quedan inertes. Correcto.
- `observe.cpp`: estados 1/2 publicados con store atómico; lector `read_observe_result.py` con lista blanca de
  órdenes, tamaños acotados y plazo; `rtld_observation` limita punteros a 2^39.
- Reproducido en local: 4 perfiles compilados; T10 **65/65** persistente y **65/65** volátil (62 + 3 casos
  `Foreign/*`); `check_v0_arm64` ×3, `check_observe_arm64`, `check_diag_profiles` (29 rutas, 9 escenarios del
  lector), `check_diag_tag_arm64` (4 perfiles rechazados, 0 mutaciones: cubre la observación de la auditoría de
  `5c16651` sobre `profile.txt`), `audit_engine_stack` (pila real por hilo sigue sin establecer),
  `run_engine_tests` 37 unittest + GTF + ASan/UBSan. Hashes sólo en local.

## 5. Pendiente

- Respuesta del propietario a §3 (sobre todo 1–5) y un nuevo `compat_report.json` hecho con `compat_analyze/2 --detail`.
- Revisar el cuerpo de los hooks `wait`/`initSubScene` del Recorder; mientras tanto, ALTA (no aprobar la convivencia con el Recorder activo).
- Ids A/B (§3b): corregido en `874f9e6`. Quedan el orden de ranuras y la reutilización de ids en el perfil normal.
