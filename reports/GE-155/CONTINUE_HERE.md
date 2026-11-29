# CONTINUE_HERE — GE-155 modo diagnóstico (BORRADOR, PR #8 Draft)

Estado: modo diagnóstico implementado y probado en host/CI; **sin pruebas físicas, sin instalación en SD real**.

- Código: `tools/groove_package/diag.py`, `fsops.py` (`mkdir_new`, `rmdir`), `cli.py` (`diag-*`), `tools/groove_gui/{controller,diag_window,app}.py`.
- Pruebas: `tests/package/test_diag.py` (43) y `tools/groove_sd_sim.py` (escenarios `diag-*`). Ejecutar: `python3 tests/package/run_all.py` y `python3 tools/groove_sd_sim.py`.
- Procedimiento Windows con SD simulada: `reports/GE-155/WINDOWS_VALIDATION.md` §4c (JKSV primero).
- Contrato leído (solo lectura): `reports/GE-151/DIAG_INSTALLER_CONTRACT.md` en `origin/grok/engine-b2-integration` @ `5c16651`.

Inventario efectivo que produce el instalador (formato `groove-diag-inventory/1`, en el PC): lista ordenada de `{path,size,sha256}`
de `slots.json`, `levels/<id>/{manifest.json,timeline.*}` y `profile.txt` (último), más `infra: [".installer.mutex"]`.

Pendiente / abierto (no hacer sin autorización del dueño):
1. GE-151 (PR #9): confirmar que el motor ignora `groove-diag/.installer.mutex` y los directorios `.installer/`, `log/`, `save/`.
2. Windows real: junctions, uso interactivo de la GUI, FAT32/exFAT (el CI de Windows cubre unitarias, SD simulada y la CLI congelada).
3. Ninguna instalación en hardware hasta revisar los bloqueos de GE-151/GE-154.
