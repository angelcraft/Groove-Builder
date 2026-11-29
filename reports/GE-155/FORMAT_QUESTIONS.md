# GE-155 — formatos: decisiones de GE-154 (Draft 0.3) y puntos abiertos

Las preguntas de la primera ronda las resolvió GE-154 en `docs/GROOVE_INTEGRATION_V0_DECISIONS.md`
(`coordination/v0.6.0` @ `3642b7e`, copia fijada en `tools/groove_package/vendor/`). Todo está implementado
como **decisiones V0**, no como congelación final: falta la confirmación de conformidad de GE-154.

| # (ronda 1) | Decisión aplicada | Dónde |
|---|---|---|
| A1–A5 slots.json | `groove-slots/1`; capacidad 2..256; casillas ≥ 2 con `coord`/`id` nulos; coords de 3 enteros (no bool/float); ids `fullmatch` sin dispositivos DOS; ≤ 64 KiB JSON estricto; `generation` 0..2147483647, +1 exacto por cambio efectivo, nunca da la vuelta (`SLOTS_GENERATION_OVERFLOW`); no-op = `unchanged`; escritor único; sin migración silenciosa; offline | `slots.py`, `installer.py` |
| B6–B7 engine.json | `groove-engine/1` con claves exactas `format, engine_version, engine_contract, build_id, capabilities`; build completa `03FF4A3BEC96BDE3A2E37CE3AA4CAA0CAE8935A8`; capacidades requeridas para instalar: `package.runtime/1`, `registry.slots/1`, `adapter.multi` y `timeline.gtf`/`timeline.gtl` según el paquete (asignar exige `package.runtime/1` + `registry.slots/1`); ≤ 4 KiB; override CLI solo en `plan` | `engine.py`, `cli.py` |
| C8–C12 timeline/versiones | `start` y `results exit` explícitos obligatorios en GTF y GTLM; duplicados/conflictos, `match` y `results native` → error; id no v4 → aviso; mismo contenido con otro ZIP → idempotente; **sin downgrade ni purga** en V0 (flags eliminados) | `timeline.py`, `installer.py` |
| D13–D14 ZIP | sin comentarios (archivo y miembro); nombres ASCII exactos; extras restringidos; version needed ≤ 20; descriptores solo si coinciden; la allowlist exacta de 2 miembros manda | `zipreader.py`, `validator.py` |
| E15–E16 transacciones | diario no fiable (esquema estricto, rutas derivadas, sin listas de rutas, hashes; si hay manipulación se rechaza y se conserva la evidencia); lock exclusivo del SO, nunca se borra un lock vivo; lock antes de leer/comprobar/asignar y durante `recover`; sin symlinks/junctions/reparse points; lecturas acotadas; `tx-*` desconocidos nunca se borran | `installer.py`, `lock.py`, `safefs.py` |
| F17 | se mantienen `gtf.py` y `engine_contract.json` fijados de GE-151 @ `9b56aab` hasta la integración | `vendor/PIN.json` |
| F18 | TASKS.md (@ `1e9855c`) ya registra GE-155 → Grok, `tools/groove_package/`, `tools/groove_install.py`, `tests/package/` | — |

## Revisión GE-154 de `d3c971f` (PR #8, comentario 7239548049) — aplicada
| Punto | Implementación | Pruebas |
|---|---|---|
| Capacidades futuras desconocidas, bien formadas y únicas | **Aceptado por GE-154**: se ignoran; nunca sustituyen a una requerida ni permiten contrato/build desconocido | `test_review_7239548049.FutureCapabilities` |
| `assign` revalida el paquete instalado | lectura acotada bajo el mismo lock + `validate_installed` (manifest, id, archivos, timeline) + `check_compat` (contrato, `engine_min`, adaptador, build, capacidad `timeline.<fmt>`) | `AssignRevalidation` |
| Contrato en `check_registry_capable` | `ENGINE_CONTRACT_UNSUPPORTED` | `RegistryCapable` |
| Lock: fallo al adquirir, escrituras completas, sin borrar el lock ajeno, carrera release/reacquire (orden Windows) | `lock.py` reescrito | `LockAcquireFailure`, `LockRelease`, `LockMultiProcessRace` |
| Coherencia barrera lock/diario | el archivo de lock se conserva si queda diario, `journal.json.tmp` o la operación se interrumpe | `GateCoherence` |
| Hashes del diario = detección, no autenticación; FS de confianza; sin promesa TOCTOU | documentado en `tools/groove_package/README.md` («Modelo de confianza») | — |
| Recuperación conserva evidencia y no exige marcador retirado; sin nuevas asignaciones sin marcador | `groove/backups/recovery-<tx>/`; `recover`/`uninstall`/`unassign` sin marcador, `install`/`assign` lo exigen | `RecoveryEvidence` |
| Matriz Windows/macOS/Linux solo con autorización; mientras, Windows local con SD sintética | workflow manual sin ejecutar; `tools/groove_sd_sim.py` + `WINDOWS_VALIDATION.md` | `test_sd_sim` |

Es **conformidad provisional para integrar en V0, no congelación final**.

## Modo diagnóstico — GE-154 comentario 7257065167 (contrato de Codex `5c16651`) — implementado
| Punto pedido | Implementación | Pruebas |
|---|---|---|
| Modo explícito CLI/GUI, raíz nueva `groove-diag` exclusiva; nunca reutilizar/borrar existente ni redirigir el modo normal | `diag.py`; `diag-*` en CLI y «Modo diagnóstico...» en la GUI; el modo normal no conoce `groove-diag` | `InstallLayout`, `CliAndGui.test_normal_commands_never_touch_groove_diag`, sim `diag-lifecycle` |
| Solo paquetes A/B sintéticos validados (corpus 3/113) + registro compatible | ids A/B fijos con ranura por id; contenido corpus o kit 1.2.0 fijado por SHA-256 (ver «IDs A/B, ranuras…» más abajo); máx. 2, sin duplicados, sin mezclar; `--allow-package-id` solo con `GROOVE_DIAG_DEV_IDS=1`; `slots.json` `groove-slots/1` revalidado | `PackageGates` (113 inválidos rechazados sin tocar la SD) |
| Mutex/journal locales | `groove-diag/.installer.mutex` + `.installer/lock` (centinela) + `journal.json`; barrera «centinela O diario»; independiente del modo normal | `Locking`, sim `diag-lock-contention` |
| `profile.txt` exactamente 14 bytes `groove-diag/1`+LF, publicado último tras validar archivos/hashes | `_verify_layout` antes y después; reemplazo atómico como último archivo | `InstallLayout.test_exact_files_profile_last_and_isolation` |
| Sin `engine.json`, módulos, IPS ni saves | no se escribe ninguno; el `.spec` solo empaqueta 2 JSON vendor | `NoBundledBinaries` |
| Rollback selectivo por inventario/hash y `rmdir` vacío; preservar evidencia | inventario SHA-256 en el PC (escrito **antes** de la primera escritura); todo se verifica antes de borrar; solo `rmdir`; logs del motor copiados y conservados | `Uninstall`, `Faults` |
| Rechazo reparse/junction y colisión sin distinguir mayúsculas | `safefs` (`check_chain`/`check_tree`) + `casefold` sobre el nombre de la raíz | `Leftover.test_link_or_junction_is_not_followed`, `test_case_collision_sibling_refused`, `NormalModeLinks` (también en Windows CI) |
| Fallos inyectados en staging/publicación/retirada y concurrencia | corte y error de E/S en **cada** paso de instalar, recuperar y retirar | `Faults`, sim `diag-*-every-step` |
| SD simulada con `groove/` preexistente idéntico antes/después, perfil ausente/incorrecto, raíz diagnóstica preexistente | 8 escenarios `diag-*` | `tools/groove_sd_sim.py`, `test_sd_sim` |
| Resto previo: copiar, listar y parar sin borrar | `preserve_leftover` → carpeta nueva en el PC con copia + `listing.tsv` (hash por archivo); `DIAG_ROOT_EXISTS` | `Leftover` |

Decisiones propias a confirmar con GE-154/Codex: (1) la retirada **conserva** los logs del motor (`groove-diag/log/`) tras copiarlos al PC salvo
`--remove-collected-logs`; (2) `groove-diag/.installer.mutex` (vacío) es infraestructura que el motor debe ignorar, como en modo normal;
(3) el inventario es el único registro de qué es «nuestro»: sin él no se retira nada; (4) un `save/` vacío creado por el motor se quita solo si está vacío.

## IDs A/B, ranuras y compatibilidad con el motor (GE-154 7260260959 / PR #9 / auditoría 4e50fdd) — verificado contra el cargador nativo
Motor leído (solo lectura): `origin/grok/engine-b2-integration` @ `4e50fdd` (kit 1.2.0 desde `874f9e6`; `engine/src/v0_loader.cpp`, `sd_profile.hpp`,
`main.cpp`, `tools/make_v0_custom_remixes.py`, `tools/stage_v0_diag_test.py`). El cargador nativo se compila en `tests/package/test_engine_native.py`
(con `GROOVE_ENGINE_SRC`; en CI sobre un commit fijado) y lee los árboles que escribe el instalador.

| Aspecto | Motor (Codex) | Instalador (nosotros) | Veredicto |
|---|---|---|---|
| Ids A/B | kit 1.2.0 con `e291e52f…` (A) / `2247d7d8…` (B) | los mismos (`testkit.SLOT_IDS`) | compatibles |
| Ranura | índice 0/1 del registro, `[0,9,i]` | **por id** (A=e291e52f, B=2247d7d8), no por orden de argumentos; B solo → ranura B | corregido en esta ronda (antes `B A` intercambiaba ranuras en silencio) |
| Contenido | corpus 1.0.0/1.1.0 ≠ kit 1.2.0 (mismos ids) | kit fijado por SHA-256 (`bd70212d…`/`fb8e72ac…`), 1.2.0 reservado; no se mezcla con el corpus | compatible |
| Kit en modo normal | — | `install`/`plan` lo rechazan (`PACKAGE_DIAG_ONLY`): saves compartidos entre niveles distintos | corregido |
| Raíz y perfil | `ht3sd:/groove-diag`, `profile.txt` exacto 14 bytes | idéntico, publicado el último | idéntico |
| `manifest.json`, `timeline.gtf` | manifiesto de 11 claves exactas; `results:"custom"`, `adapter:"multi"`, … | bytes idénticos a `loader-fixture`; reflejo `engine_loader_problems` rechaza antes de escribir (`DIAG_ENGINE_CONTRACT`) | idéntico |
| `slots.json` | `groove-slots/1`, capacidad ≥ 2, `generation` libre | mismo registro; `generation` 2 frente a 0 del fixture artesanal | única diferencia; usar el árbol instalado real |
| Barrera | `.installer/lock` o `.installer/journal.json` ⇒ no carga | centinela + journal | idéntico (test nativo) |
| `.installer.mutex` | ignorado | permanente | idéntico |
| `log/`, `save/` | los crea el motor | artefactos del motor: se copian al PC y se conservan | corregido |
| Árbol parcial | — | el cargador nunca acepta un árbol parcial (corte en cada paso + `recover`) | cerrado |
| IDs sintaxis | `validId` | `valid_id_syntax` | paridad comprobada |
Abiertos para Codex/PR #9: `GROOVE_ROMFS_ROOT` del perfil diagnóstico apunta a `groove-diag/romfs`, que el instalador **no** crea;
`tools/stage_v0_diag_test.py` fija `PIN` en un commit anterior del instalador (debe apuntar al commit que contenga estos cambios); un árbol físico
persistente de modo normal con los ids antiguos debe regenerarse con el instalador; `profile.txt` no autentica.

## Abiertos (requieren GE-154 / otros dueños; no decididos aquí)
1. ~~Capacidades desconocidas~~ — resuelto (ver arriba).
2. **Aprobación final de GE-154** sobre estas dos correcciones antes de congelar.
3. **Productor del marcador** `engine.json`: pertenece a GE-151, que solo debe producirlo junto con un cargador funcional. Aquí solo se lee.
4. **Corpus compartido**: GE-153 debe usar el corpus **de este SHA** y ejecutar `tests/package/fixtures/` (3 válidos + 113 inválidos, `corpus.json`) contra su exportador.
5. **Pruebas en Windows y Android reales** pendientes (lock `msvcrt`, junctions, GUI). El workflow manual no se ha ejecutado (requiere autorización).
6. **SAF**: no hay adaptador; no se afirma nada sobre SAF.
7. **FAT/exFAT**: no se afirma durabilidad; la inyección de fallos en Linux no es prueba para FAT/exFAT.
