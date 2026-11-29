# Interfaz gráfica para Windows (GE-155, BORRADOR)

Capa fina en **tkinter** (incluido en el instalador oficial de Python para Windows) sobre el núcleo
`tools/groove_package/`. La lógica legible está en `controller.py` (sin imports de GUI); `app.py` es solo la vista.
El núcleo no importa tkinter ni nada de Windows, así que una app Android (Chaquopy) lo usa tal cual.

## Uso
1. Saca la microSD de la Switch y conéctala al PC (la instalación es **sin conexión**). Haz copia de tu partida con JKSV.
2. Doble clic en `tools/GrooveInstaller.pyw` (o `py -3 tools\GrooveInstaller.pyw`).
3. «Examinar...» → elige el `.groove` (se valida al instante, con errores en español y el código técnico).
4. «Examinar...» de la SD → la raíz de la tarjeta (p. ej. `E:\`). «Estado» muestra motor, casillas y niveles.
5. Elige casilla (Automática / A / B / Sin casilla) → «Instalar».
6. En la lista: «Poner en A/B», «Quitar de la casilla», «Desinstalar...» (el guardado se conserva siempre).
7. «Recuperar» si una operación se interrumpió (cierre, SD extraída...).

### Modo diagnóstico (borrador)
«Modo diagnóstico...» abre una ventana aparte: raíz de la SD, paquete A (y B opcional) **sintéticos ya validados**, e
inventario. «Instalar diagnóstico» crea solo `groove-diag/` (nunca toca `groove/`) y rellena la ruta del inventario (guárdalo);
«Estado» comprueba hashes y `profile.txt`; «Retirar» (con confirmación) quita solo lo que figura en el inventario con hash
idéntico; «Recuperar» termina una operación interrumpida. Si ya había un `groove-diag`, lo copia y lista en el PC y se
detiene sin borrar. Haz copia con JKSV antes de cualquier prueba con la consola.

Sin `sd:/groove/engine.json` (publicado por GE-151 junto con un motor con cargador) **no se puede instalar**: la v0.5.x no lee `levels/`.

## Ejecutable para Windows (no incluido en el repo)
`tools/windows/GrooveInstaller.spec` genera con PyInstaller dos `.exe` de un solo archivo:
`GrooveInstaller.exe` (esta GUI, sin consola) y `GrooveInstall.exe` (la CLI, con `--json`).
- **Oficial**: job `windows-exe` del workflow manual `.github/workflows/package-installer.yml` (artefacto
  temporal de 7 días con los `.exe`, `SHA256SUMS.txt` y los informes). Solo se ejecuta con autorización del dueño.
- **Local**: `powershell -ExecutionPolicy Bypass -File tools\windows\build_windows.ps1` (crea `build-out\`,
  ignorado por git; ejecuta las pruebas, construye y valida la CLI congelada sobre una SD simulada).
Los `.exe` nunca se suben al repositorio. Procedimiento de validación: `reports/GE-155/WINDOWS_VALIDATION.md`.

## Estado de las pruebas
Solo se ha probado en Linux con Xvfb (Python 3.9.25 + Tk 8.6): `tests/package/test_gui.py`. **No se ha ejecutado en Windows real.**
