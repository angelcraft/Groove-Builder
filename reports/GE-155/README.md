# Task report: GE-155 (ronda 4: modo diagnóstico `groove-diag` · ronda 3: revisión 7239548049 + ejecutable Windows + SD simulada)

- Agent: Grok
- Task ID: GE-155 — validador e instalador de paquetes `.groove` (host: Windows / Android)
- Base branch and exact SHA: `work/groove-engine-v0.5.0` @ `61873906f016d46ac1d47d7a5016ec6e3fe93fa9`
- Spec: GE-154 Draft 0.3 `docs/GROOVE_INTEGRATION_V0_DECISIONS.md` + Draft 0.2 perfil/esquema (`coordination/v0.6.0` @ `3642b7e`; TASKS.md @ `1e9855c`)
- Working branch: `grok/groove-package-validator`
- Status: ready for review (BORRADOR; decisiones V0 implementadas, sin congelación final)

## Ronda 5 — compatibilidad exacta con el motor de Codex (GE-154 7260260959, PR #9 7260261386, auditoría 4e50fdd)
`testkit.py` (ranuras por ID; kit 1.2.0 fijado por SHA-256 con los ids del corpus; solo diagnóstico, rechazado en modo normal),
`engine_loader_problems` (reflejo del cargador), `log/`+`save/` como artefactos del motor, fixtures `kit-v0/`, escenario sim
`diag-kit-v0-pinned-and-engine-artifacts`, y `tests/package/test_engine_native.py` (compila el cargador real de `grok/engine-b2-integration`
y lo ejecuta sobre los árboles instalados, incluidos cortes en cada paso). Veredicto de IDs y tabla: `FORMAT_QUESTIONS.md`. Sin pruebas físicas.

## Ronda 4 — Modo diagnóstico del instalador (GE-154 comentario 7257065167; diseño de Codex `5c16651`, solo lectura)
Instalación **separada** en `sd:/groove-diag/`; nunca toca `groove/`, `atmosphere/`, `JKSV/` ni `switch/`. Solo dos paquetes
sintéticos A/B ya validados (3 válidos / 113 inválidos del corpus + registro compatible); sin `engine.json`, módulos, IPS,
subsdk ni partidas; nada del motor ni del juego va en el ejecutable. **Nada probado en hardware.**
| Ruta | Qué |
|---|---|
| `tools/groove_package/diag.py` (nuevo) | `DiagSD.install/status/uninstall/recover`; `profile.txt` exacto (14 bytes) y último; inventario con SHA-256 **fuera** de la SD; retirada selectiva verificada por hash (todo se verifica antes de borrar nada; solo `rmdir` de carpetas vacías); resto previo → se copia y lista en el PC y **se para** sin borrar; rechazo de enlaces/junctions/puntos de reanálisis y colisiones por mayúsculas; diario e inventario como entrada no fiable. |
| `tools/groove_package/fsops.py` | `mkdir_new` (exclusivo) y `rmdir` (solo vacías), ambos con inyección de fallos. |
| `tools/groove_package/cli.py` | `diag-install`, `diag-status`, `diag-uninstall`, `diag-recover` (el instalador normal no llega a `groove-diag`). |
| `tools/groove_gui/controller.py`, `diag_window.py`, `app.py` | Botón «Modo diagnóstico...» (ventana propia, con confirmación al retirar). |
| `tools/groove_sd_sim.py` | 8 escenarios `diag-*` (+1 con la CLI congelada) sobre un `groove/` «en uso» idéntico antes/después. |
| `tests/package/test_diag.py` | 42 pruebas (+ ventana en `test_gui`): corpus 113/3, resto previo (variantes de mayúsculas, perfil ausente/incorrecto/sin LF/CRLF, archivo, enlace), cortes y errores de E/S en **cada** paso de instalar/recuperar/retirar, diario e inventario manipulados, lock (mutex+sentinela independientes del modo normal), junction (Windows), CLI, controlador, ventana (en `test_gui`, un único `Tk` por proceso: un segundo cuelga en macOS), y política «sin binarios/activos en el `.exe`». |
| `reports/GE-155/WINDOWS_VALIDATION.md` | §4c: procedimiento con SD simulada (JKSV primero). |

El **lock** es el mismo mecanismo (mutex OS persistente + centinela retirable; la barrera es «centinela O diario»), pero con
archivos propios `groove-diag/.installer.mutex` y `groove-diag/.installer/lock`: el modo normal y el diagnóstico no se bloquean
ni se crean/borran archivos entre sí. Abierto para GE-151 (Codex): el motor debe ignorar `groove-diag/.installer.mutex` igual que
`groove/.installer.mutex`.

| Python | Pruebas | Fallos/errores | Subpruebas OK | Omitidas |
|---|---|---|---|---|
| 3.13.5 (sistema, sin tkinter) | 136 | 0 | 1489 | 1 (vista GUI) |
| 3.13.18 + Tk 9.0 (xvfb) | 136 | 0 | 1489 | 0 |
| 3.9.25 + Tk 8.6 + jsonschema (xvfb) | 136 | 0 | 1489 | 0 |

SD simulada: 15/15 escenarios (7 normales + 8 `diag-*`); 17/17 con la CLI congelada.

## Ronda 3 (revisión GE-154 de `d3c971f`, PR #8 comentario 7239548049)
| Ruta | Qué |
|---|---|
| `tools/groove_package/installer.py`, `validator.py`, `engine.py` | `assign` revalida el nivel instalado bajo el lock (`validate_installed` + `check_compat`); contrato en `check_registry_capable`; la recuperación mueve la evidencia a `groove/backups/recovery-<tx>/`; el archivo de lock se conserva si queda diario/tmp o hay interrupción. |
| `tools/groove_package/lock.py` | Limpieza completa si falla `ftruncate`/`write`/`fsync`, escrituras completas, token por adquisición, nunca borra el lock de otro proceso (POSIX: inodo; Windows: token). |
| `tools/groove_sd_sim.py` | Validación sobre una SD simulada (7 escenarios + CLI congelada con `--cli`). |
| `tools/windows/` | `GrooveInstaller.spec` (GUI + CLI), `build_windows.ps1`, `requirements-build.txt` (PyInstaller fijado). |
| `.github/workflows/package-installer.yml` | Manual: matriz + SD simulada + job `windows-exe` (artefacto temporal). No ejecutado. |
| `tests/package/test_review_7239548049.py`, `test_sd_sim.py` | 33 pruebas nuevas. |
| `reports/GE-155/WINDOWS_VALIDATION.md` | Procedimiento manual en Windows (JKSV primero). |

| Python | Pruebas | Fallos/errores | Subpruebas OK | Omitidas |
|---|---|---|---|---|
| 3.13.5 (sistema, sin tkinter) | 93 | 0 | 1053 | 1 (vista GUI) |
| 3.13.18 + Tk 9.0 (xvfb) | 93 | 0 | 1053 | 0 |
| 3.9.25 + Tk 8.6 + jsonschema (xvfb) | 93 | 0 | 1053 | 0 |

SD simulada: 7/7 escenarios (3.13.5 y 3.13.18); 8/8 con la CLI congelada por PyInstaller en Linux (3.9.25, solo comprobación; no se publica).

## Cambios de la ronda 2
| Ruta | Qué |
|---|---|
| `tools/groove_package/` | Decisiones A–F de Draft 0.3 y correcciones de la revisión (ver `FORMAT_QUESTIONS.md` y el README del módulo). Nuevos `jsonstrict.py`, `safefs.py`, `lock.py`. `engine.py`, `slots.py`, `installer.py` reescritos. |
| `tools/groove_package/vendor/` | Re-fijado: `gtf.py` + `engine_contract.json` (GE-151 @ `9b56aab`, sin cambios), esquema, `GROOVE_PROFILE_DRAFT_02.md` y `GROOVE_INTEGRATION_V0_DECISIONS.md` (GE-154 @ `3642b7e`); SHA-256 en `PIN.json`. |
| `tools/groove_gui/`, `tools/GrooveInstaller.pyw` | GUI tkinter fina para Windows: `controller.py` (sin GUI, mensajes en español por código) + `app.py` (vista). `GrooveInstaller.spec` opcional (PyInstaller, sin binarios en el repo). |
| `tests/package/` | Corpus regenerado (3 válidos + 113 inválidos), `test_review_fixes.py` (diario malicioso, concurrencia, enlaces, staging desconocido), `test_gui.py`, pureza del núcleo. |

## Evidence (solo host Linux; sin Windows real, sin Android, sin Switch)
```
python3 tests/package/make_fixtures.py --check          # 118 archivos reproducibles, 0 diferencias
python3 tests/package/run_all.py                         # ver TEST_RESULTS.json
xvfb-run -a <python con tkinter> tests/package/run_all.py
```
| Python | Pruebas | Fallos/errores | Subpruebas OK | Omitidas |
|---|---|---|---|---|
| 3.13.5 (sistema, sin tkinter) | 60 | 0 | 729 | 1 (vista GUI: no hay tkinter) |
| 3.13.18 + Tk 9.0 (xvfb) | 60 | 0 | 729 | 0 |
| 3.9.25 + Tk 8.6 + jsonschema (xvfb) | 60 | 0 | 729 | 0 |

- Corpus: 113 inválidos con código exacto (archivo 38, manifiesto 38, timeline 26, conjunto de miembros 11) + 3 válidos.
- Transacciones: corte en cada paso (113), error de E/S en cada paso (113), corte durante `recover` (293) en 8 escenarios; siempre estado exacto antes/después, guardados y archivos ajenos intactos.
- Diario malicioso: 15 manipulaciones + tx ajenos + symlink → rechazo, SD sin cambios, evidencia conservada.
- Concurrencia: otro proceso con el lock → todas las operaciones `LOCKED`, el lock vivo no se borra.
- GUI: controlador (siempre) y vista tkinter con Xvfb (validar, instalar A/B, lista, asignar/quitar, desinstalar con confirmación, recuperar, errores legibles). El `.spec` se probó a construir en Linux (no se sube el binario). **No ejecutada en Windows real.**

## Compatibility and risks
- Proprietary review: solo datos sintéticos; sin binarios, ROMFS, audio, texturas, MSBT ni dumps.
- v0.5.x no lee `levels/`: sin `engine.json` ≥ 0.6.0 el instalador rechaza (`ENGINE_UNKNOWN`).
- Junctions/reparse points y lock `msvcrt` implementados para Windows pero solo probados en Linux.
- FAT/exFAT: sin afirmaciones de durabilidad. Android: sin SAF.
- Rollback: borrar `tools/groove_package/`, `tools/groove_gui/`, `tools/GrooveInstaller.pyw`, `tools/groove_install.py`, `tests/package/`, el workflow y `reports/GE-155/`.

## Dependencies / open items
Ver `FORMAT_QUESTIONS.md` § Abiertos: capacidades desconocidas, conformidad final de GE-154, productor del marcador (GE-151), corpus para GE-153, pruebas en Windows/Android, workflow manual (requiere autorización).
