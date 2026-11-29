# Análisis de compatibilidad con los mods instalados del propietario (GE-152, t172u)

Autor: Grok (auditor). Base: `18c5ab1`. **Sin instalación ni pruebas físicas.** Este documento no reproduce el
informe del propietario: sólo resume datos saneados (offsets, nombres de función públicos, severidades). Ningún
binario del juego, de Orochi ni de HoopDX se publica.

## 1. Orochi Recorder instalado (no coincide con ninguna versión pública)

- Estado: **pendiente de completar con el resumen saneado del informe** (`compat_report.json`, bloque
  `modules.subsdkN.orochi`). La herramienta del propietario (v1) sólo daba la versión más cercana y las listas
  `missing`/`extra` contra ella.
- Para un veredicto completo, `compat_analyze/2` (este commit) añade, sin bytes del módulo:
  - comparación con **las 8 versiones públicas** (`per_version`: coincidentes, faltan, extra);
  - hooks **por símbolo Sail** (hash Murmur3 en el código) y su diferencia con cada versión;
  - **sitios movidos** (`possibly_moved`: un sitio que falta y uno extra a ≤0x100);
  - `fork_or_unpublished=true` cuando no hay coincidencia exacta;
  - nombre de cada sitio enganchado (`hook_sites_named`) y qué funciones **que el motor llama** engancha
    (`engine_called_functions_hooked`) o llama (`engine_called_functions_also_called`);
  - con `--detail`: SHA-256 por segmento (identifica un build sin publicarlo), imports y todas las referencias a `main`.
- Criterio de veredicto: coincidencia exacta de offsets y símbolos con un commit → esa versión; si no, la más
  cercana más la lista de sitios añadidos/quitados/movidos, y se trata como **fork o build local** (no se infiere
  nada de upstream).

## 2. Las cuatro direcciones

Las cuatro son funciones que el motor **llama** (no engancha): están en `sigs.hpp` con `hookSite=false`
(`kSigs`/`kSigsMulti`) o en `cuefns.hpp`. Si otro módulo las engancha, `checkSigList`/`checkCueFns` lo aceptan
("calling it is fine") y nuestras llamadas pasan por su hook. Ninguna versión pública de Orochi las engancha;
Orochi `dd58f3f` llama a `startupBGM`, `initSubScene` y `SeqThread::wait` por import Sail (no a `hoop`). Los `main` HoopDX v0.1–v0.7 no
cambian ninguna (sus rangos son `0x4296CC–0x42B25C` y `0xA66C50–0xA66E50`).

| Offset | Función (tablas públicas / investigación) | Quién la usa | Alcance (emulación T10, envoltorio passthrough) | Severidad si un mod la **engancha** | Mitigación / qué confirmar |
|---|---|---|---|---|---|
| `0x139140` | `Stage::startupBGM(SeqThread*, WavMarkId, …)` (motor: `playBgm`) | Motor: arranque de HT3/Double Hell y de la sesión Multi/V0 (`main.cpp` 630, 1479). Juego: todos los stages. Orochi `dd58f3f`: lo llama | Sesión Custom Remix: **sí**, una vez por intento (también tras Retry). B2/teardown, mapa: no | **MEDIA** (audio/arranque de la sesión; un hook que no llame a `orig` deja la sesión sin BGM o bloquea el `wait` posterior) | Firma aceptada aunque esté enganchada. Confirmar con el informe qué módulo la engancha y si llama a `orig`; fase 2 sin sesión custom |
| `0x4D9DC0` | `StageRemix::initSubScene(int,int,bool)` (motor: `queuePreload`) | Motor: precarga de escenas Multi/V0 (`main.cpp` 1421, 1461). Juego: Remixes. Orochi `dd58f3f`: lo llama | Sesión Custom Remix: **sí** (ctor del worker, también tras Retry). Cambios de escena dentro del remix: sí. B2: no | **ALTA** si lo engancha un módulo (gestiona las subescenas que H-B2 libera; un hook con estado propio puede retener punteros de escena tras el teardown) · INFO si sólo lo llama | Si aparece enganchado: revisar que no guarde punteros entre stages; añadir el sitio a `kSigsMulti` como hookSite ajeno = desactivar Multi/V0 (fail-closed) hasta revisarlo |
| `0x217960` | `SceneRing::hoop(SeqThread*, int)` | Motor: cue `RING`/`hoop` de los charts GTF (`main.cpp` 565, `cuefns.hpp`). Juego: HT2 y escenas Ring. HoopDX modifica el script HT2 que la usa (sin cambiar la función) | Sólo si el chart custom contiene cues RING; el chart V0 A de prueba no las tiene (0 llamadas). B2: no | **MEDIA** (comportamiento de juego en escenas Ring; HoopDX ya cambia el HT2 nativo) | `checkCueFns` acepta el hook; probar en la fase 2 un chart con RING y el HT2 nativo con HoopDX tal como está |
| `0x514D70` | `SeqThread::wait(int)` | Motor: cada espera de los workers (`tWait`). Juego: todos los hilos Seq, cada frame. Orochi `dd58f3f`: lo llama desde su chart | Sesión Custom Remix: **sí** (7 llamadas en el escenario; cada frame en consola). En el modelo no se alcanza durante B2; en consola, los hilos que salen en la barrera vuelven de su `wait` | **ALTA** si lo engancha un módulo (corre en todos los hilos durante la sesión y en la salida cooperativa de la barrera; un hook que bloquee o acceda al stage rompe el teardown) · INFO si sólo lo llama | Si aparece enganchado: detener la aprobación, leer su cuerpo y repetir en emulación las pruebas de barrera con el envoltorio |

Comprobado además en emulación (casos nuevos `Foreign/*` en `tests/emulation/b2int.py`):
- **InitGameplay `0x137050` llamado desde otro módulo** (lo hace el Remix 20 de Orochi `dd58f3f` por import Sail),
  sin sesión y después de una sesión terminada: passthrough puro (el original corre una vez con los mismos
  argumentos), 0 faults, sin safe-stop, sin escrituras en SD ni en la partida.
- **InitGameplay de otro stage durante una sesión en juego** (no alcanzable en el flujo normal, un stage cada vez):
  fail-closed esperado (no se ejecuta el original, un fault V0), teardown limpio.
- **Envoltorios passthrough** en las cuatro direcciones y en `0x137050` durante una sesión A con Retry: la sesión,
  ambos teardowns B2 y el retorno al mapa no cambian; ninguna de las cinco se alcanza durante el teardown B2 ni en el
  mapa en el modelo.
- Límite: planificador cooperativo y código nativo parcial; no sustituye a la fase 2.

## 3. Información que falta antes de aprobar la compatibilidad

`compat_analyze/2` genera esta lista en `missing_inventory`. Lo mínimo:

1. **Segunda ejecución** con la herramienta actualizada:
   `python tools/compat_analyze.py <copia-SD> --out <carpeta-nueva> --detail` (y `--reference-main <main original>`
   si el `main` instalado no es uno conocido). Enviar sólo `compat_report.json`.
2. Orochi Recorder: origen (fork, release o commit/rama), y la **primera línea** y la fecha de `sd:/Orochi/log.txt`
   (o del log del Recorder) para fechar la versión. Copiar `sd:/Orochi/` a la copia.
3. `atmosphere/exefs_patches/` **completo** en la copia (aunque esté vacío, indicarlo), para que se analicen IPS y
   pchtxt con Build ID exacto.
4. Todos los `exefs/` del título (`main`, `main.npdm`, `subsdk*`, `rtld`, `sdk`) sin modificar; módulos con
   `error` o sin instalador reconocido requieren `--detail` o revisión manual.
5. HoopDX: indicar si está instalado como `exefs/main` parcheado (y qué versión) o como módulo `subsdk5/6`; en el
   segundo caso sus hooks salen del informe `--detail`.
6. Hashes desconocidos (módulos o `main`): confirmar su procedencia.
7. Versión de Atmosphère y firmware (I7).
8. **Orden real de carga**: no se puede obtener de forma estática. Se acredita en la fase 2 (líneas "already hooked"
   del motor) o con los logs de los mods; hasta entonces se presume por índice de slot.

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

- Completar §1 con el bloque `orochi` saneado del informe del propietario (sin rutas ni bytes).
- Revisar el informe `--detail` cuando llegue y reclasificar §2 según quién engancha cada dirección.
