# GE-155 — Validación en Windows con una SD simulada (BORRADOR)

Objetivo: comprobar en tu portátil Windows (Lenovo IdeaPad 5 2-in-1) el instalador `.groove`
—CLI, GUI y ejecutables— **sin la Switch y sin la microSD real**. Todo se hace sobre una carpeta que imita
una SD con archivos de relleno inventados y los dos niveles sintéticos del repositorio. No se usa ningún
archivo del juego.

> **Antes de nada: haz una copia de tu partida con JKSV** (Switch → JKSV → Rhythm Paradise Groove →
> «Backup») y copia la carpeta `JKSV/` de la microSD a tu PC. Este procedimiento no toca la SD real,
> pero la copia es obligatoria antes de cualquier prueba posterior con la consola.

**No conectes la microSD real durante estas pruebas.** `groove_sd_sim.py` se niega a trabajar en una
carpeta que no esté vacía, precisamente para no poder tocar una SD de verdad. La instalación en hardware
sigue bloqueada hasta revisar los bloqueos pendientes (GE-151 aún no publica `engine.json` con cargador).

## Estado: ya validado en CI de Windows
Run https://github.com/angelcraft/Groove-Builder/actions/runs/46152652111 (commit `1ba1d13`): 94 pruebas OK en
Windows Server 2025 con Python 3.9 y 3.13 (incluye el lock `msvcrt` con 4 procesos reales), SD simulada 7/7 y
8/8 con `GrooveInstall.exe` congelado. Esta guía sirve para repetirlo en tu portátil. (Esa es la versión anterior, sin modo diagnóstico; la versión con modo diagnóstico tiene su propio run, ver el
comentario del PR #8.) Sin cubrir aún en
Windows: junctions, uso interactivo de la GUI, FAT32/exFAT y SD/Switch reales.

### Modo diagnóstico en CI de Windows
Run https://github.com/angelcraft/Groove-Builder/actions/runs/46289668473 (commit `deb968d`): 136 pruebas OK en Windows, Linux y
macOS (Python 3.9 y 3.13), SD simulada 15/15 y 17/17 con `GrooveInstall.exe` congelado (incluye `diag-frozen-cli`).
Probado ahí: perfil, inventario, resto previo, cortes/errores en cada paso, mutex y la junction (`mklink /J`). Sigue sin cubrir:
uso interactivo de la GUI, FAT32/exFAT y SD/Switch reales.

## 0. Requisitos
- Windows 10/11, **Python 3.9 o superior de python.org** (marca «Add python.exe to PATH» y deja «tcl/tk»
  activado). Comprueba con `py -3 --version`.
- El código de la rama `grok/groove-package-validator` (PR #8): `git clone` + `git checkout`, o
  «Download ZIP» de la rama en GitHub y descomprimir, p. ej. en `C:\gb`.
- Opcional: un pendrive USB **vacío** formateado en FAT32 o exFAT, para probar sobre el mismo tipo de
  sistema de archivos que la microSD.

Abre PowerShell en la carpeta del repositorio (`cd C:\gb`).

## 1. Pruebas unitarias
```powershell
py -3 -m pip install jsonschema        # opcional: activa la prueba de paridad del esquema
py -3 tests\package\run_all.py reports-local-tests.json
```
Esperado: la última línea del JSON dice `"ok": true`, `failures: 0`, `errors: 0`. En Windows se ejecutan de
verdad el lock `msvcrt` (incluida la carrera release/reacquire entre 3 procesos) y la detección de junctions.
Los tests de symlinks POSIX se saltan en Windows (normal).

## 2. SD simulada automática (código fuente)
```powershell
py -3 tools\groove_sd_sim.py --report sim-report.json
```
Crea una SD falsa en `%TEMP%` y ejecuta estos escenarios. Esperado: `ALL PASSED: 16/16 scenarios` (los 7 de abajo + 9 del modo diagnóstico, §4c; 18/18 con `--cli`).

| Escenario | Qué comprueba |
|---|---|
| lifecycle | instalar A (casilla A) y B (casilla B), actualizar A 1.0.0→1.1.0, downgrade rechazado, quitar/poner casilla, desinstalar B conservando su `.gsv` |
| assign-revalidation | nivel instalado editado → `INSTALLED_INVALID`; motor sin `timeline.gtl` → rechazado; contrato 2 → rechazado; capacidad futura desconocida → aceptada |
| crash-every-step+recover | «corte de luz» en cada paso de una actualización; la barrera (lock/diario) queda cerrada; `recover` deja la SD exactamente antes o después |
| io-error-every-step | error de E/S en cada paso: si se informa error, la SD queda como estaba |
| lock-contention | otro proceso tiene el lock: las 5 operaciones devuelven `LOCKED` y no cambia nada; al soltarlo, funciona |
| lock-release-reacquire-race | 3 procesos × 100 ciclos de lock: exclusión mutua y nunca se borra el lock de otro |
| marker-withdrawn+recovery-evidence | sin `engine.json`: `recover`, `unassign` y `uninstall` funcionan; `install`/`assign` rechazados; evidencia en `groove/backups/recovery-<tx>/` |

En todos se verifica que `groove/custom-saves/` y los archivos ajenos (atmosphere, JKSV, switch…) quedan
idénticos byte a byte.

### 2b. Sobre FAT32/exFAT (opcional, recomendado)
Con el pendrive vacío en, por ejemplo, `F:`:
```powershell
py -3 tools\groove_sd_sim.py --sd F:\groove-sim --report sim-fat.json
```
(La carpeta `F:\groove-sim` debe no existir o estar vacía; se borra al terminar salvo con `--keep`.)

## 3. Construir los ejecutables
Oficialmente los construye el job `windows-exe` del workflow manual de GitHub (solo se lanza con tu
autorización). Para construirlos tú mismo:
```powershell
powershell -ExecutionPolicy Bypass -File tools\windows\build_windows.ps1
```
El script crea `build-out\venv`, instala PyInstaller fijado (`tools/windows/requirements-build.txt`),
ejecuta las pruebas, genera `build-out\dist\GrooveInstaller.exe` (GUI) y `build-out\dist\GrooveInstall.exe`
(CLI), pasa la SD simulada **también contra la CLI congelada** y guarda `build-out\SHA256SUMS.txt`.
Esperado al final: `ALL PASSED: 8/8 scenarios` y `OK: ...`. `build-out\` está en `.gitignore`: **no subas los
`.exe` al repositorio**. Windows SmartScreen puede avisar porque el `.exe` no está firmado («Más información →
Ejecutar de todas formas»).

Si descargas el artefacto de GitHub en vez de construirlo, comprueba el hash:
`Get-FileHash .\GrooveInstaller.exe -Algorithm SHA256` y compáralo con `SHA256SUMS.txt`, y valida la CLI:
```powershell
py -3 tools\groove_sd_sim.py --cli C:\ruta\GrooveInstall.exe
```

## 4. Prueba manual de la GUI sobre una SD simulada
1. Crea la SD falsa: `py -3 tools\groove_sd_sim.py --make-only C:\sim-sd`
   (los paquetes de prueba están en `tests\package\fixtures\valid\`).
2. Abre `build-out\dist\GrooveInstaller.exe` (o `py -3 tools\GrooveInstaller.pyw`).
3. Paquete → `synthetic-a-1.0.0.groove`: debe validar («Synthetic Pulse A»).
4. SD → `C:\sim-sd` → «Estado»: motor 0.6.0, casillas A y B vacías, sin problemas.
5. Casilla «Automática» → «Instalar»: A queda en la casilla A. Repite con `synthetic-b-1.0.0.groove`: casilla B.
6. Instala `synthetic-a-1.1.0.groove`: «upgrade», sigue en la casilla A. Intenta `synthetic-a-1.0.0.groove`: rechazado (no downgrade).
7. «Quitar de la casilla» con B, luego «Poner en B»: vuelve a la casilla B.
8. Edita a mano `C:\sim-sd\groove\levels\<id de B>\timeline.gtl` (añade una línea `basura` al principio),
   quita B de su casilla e intenta «Poner en B»: debe rechazarse («El nivel instalado en la SD ya no es
   válido…»). Para arreglarlo, desinstala B y vuelve a instalar `synthetic-b-1.0.0.groove` (reinstalar
   encima daría `VERSION_CONFLICT`, porque el contenido instalado ya no coincide).
9. Contención del lock: con la GUI abierta, en PowerShell ejecuta
   `py -3 -c "import sys; sys.path.insert(0,'tools'); from groove_package.lock import InstallerLock; l=InstallerLock(r'C:\sim-sd\groove\.installer\lock', r'C:\sim-sd\groove\.installer.mutex').acquire(); input('pulsa Enter para soltar')"`
   y, mientras espera, pulsa «Instalar» en la GUI: debe decir que otro instalador está usando la SD. Pulsa
   Enter en PowerShell y repite: ahora funciona y `groove\.installer\` queda vacío (el archivo permanente
   `groove\.installer.mutex` se queda: es normal y el motor debe ignorarlo).
10. «Desinstalar...» A y B. Comprueba que `C:\sim-sd\groove\custom-saves\` sigue con sus 4 archivos y que
    `atmosphere\`, `JKSV\` y `switch\` no han cambiado.
11. Cierra la GUI a mitad de una instalación no es reproducible a mano de forma fiable; los cortes los cubre
    el escenario automático `crash-every-step+recover`. Si alguna vez ves «Hay una operación interrumpida»,
    pulsa «Recuperar».

## 4c. Modo diagnóstico (`sd:/groove-diag/`) sobre una SD simulada (BORRADOR, sin hardware)

> **JKSV primero, siempre.** Antes de cualquier prueba posterior con la consola, haz copia de tu partida con
> JKSV y copia `JKSV\` de la microSD al PC. Este apartado **no usa la SD real**: solo carpetas vacías de prueba.

Qué es: una instalación de diagnóstico **separada** que escribe únicamente en una carpeta nueva
`groove-diag\` de la SD. **Nunca** toca `groove\` (niveles, `slots.json`, `custom-saves`, `engine.json`,
paquetes), ni `atmosphere\`, `JKSV\` ni `switch\`. Solo instala **dos paquetes sintéticos A/B ya validados** de uno de los dos kits fijos (ver abajo)
que tú le das (nada del motor, del juego ni de la consola va dentro del ejecutable; no hay `engine.json`,
módulos, IPS ni partidas). Contenido que crea:

```
groove-diag\slots.json          (registro groove-slots/1, A y B)
groove-diag\levels\<id>\...     (manifest + timeline de cada paquete validado)
groove-diag\.installer.mutex    (vacío; el motor debe ignorarlo, como groove\.installer.mutex)
groove-diag\profile.txt         (exactamente 14 bytes: «groove-diag/1» + salto de línea; se publica el ÚLTIMO)
```
El **inventario con hashes SHA-256** se guarda en el PC (por defecto `%USERPROFILE%\GrooveInstaller\diag\`), **fuera**
de la SD. Sin ese inventario no se retira nada.

### Los mismos dos ids, dos contenidos distintos (no confundirlos) — ranuras por ID
Ids A/B: `org.groovebuilder.e291e52f-…` = **ranura A**, `org.groovebuilder.2247d7d8-…` = **ranura B**. La ranura se decide **por el id**, no por el
orden de los argumentos (`B A` e `A B` dan exactamente el mismo árbol; B solo se queda en la ranura B y la A vacía).
| Contenido | versión | Dónde | Para qué | Control |
|---|---|---|---|---|
| `corpus` (Synthetic Pulse A/B) | 1.0.0 / 1.1.0 … | `tests\package\fixtures\valid\synthetic-*.groove` | SD simulada y pruebas unitarias (los pasos 1-9 de abajo); también instalable en modo normal | solo id; **la versión 1.2.0 está reservada** |
| `v0-kit` (Custom Remix A/B, RING/KAERU) | **1.2.0** | `tests\package\fixtures\kit-v0\Custom-Remix-{A,B}.groove` (copia fijada de `tools/make_v0_custom_remixes.py` @ Codex 874f9e6) | el kit que lee el motor diagnóstico de Codex | id **y SHA-256** del paquete (`testkit.py`); no se mezcla con el corpus |

SHA-256 fijados: `Custom-Remix-A.groove` `bd70212d…5ce4`, `Custom-Remix-B.groove` `fb8e72ac…adf4` (completos en `kit-v0\SHA256SUMS` y `testkit.py`).
Mismo id con otro contenido en versión 1.2.0 → `DIAG_PACKAGE_NOT_ALLOWED` (con el hash esperado).
**El kit v0 es SOLO para el modo diagnóstico / SD de pruebas.** Reutiliza los ids del corpus con otro contenido: en el perfil normal las
partidas guardadas se compartirían entre niveles distintos, así que `install` y `plan` en modo normal lo rechazan (`PACKAGE_DIAG_ONLY`)
y `validate` avisa. El kit anterior (`v0.a.4c38ff8c…`/`v0.b.3a503e65…`, 1.0.0) ya no se acepta en diag.
**Árbol de pruebas en modo normal:** un `groove/` físico persistente con los ids antiguos (`v0.a…`/`v0.b…`) o hecho a mano **no sirve**; hay
que volver a prepararlo con el instalador en modo normal (`install` con paquetes del corpus, o con paquetes de ids propios y distintos; el modo
normal no tiene lista de ids), y nunca con el kit 1.2.0. Nunca copiar a mano un `groove-diag/` o `groove/`.
No hay `allow-id` genérico en el ejecutable: `--allow-package-id` solo funciona con `GROOVE_DIAG_DEV_IDS=1` (desarrollo). Ejemplo con el kit
(también en la GUI, mismos dos archivos):
```powershell
py -3 tools\groove_install.py diag-install tests\package\fixtures\kit-v0\Custom-Remix-A.groove tests\package\fixtures\kit-v0\Custom-Remix-B.groove --sd C:\sim-sd
```
El árbol resultante es idéntico byte a byte al `loader-fixture` de Codex (manifiestos y líneas de tiempo); `slots.json` solo difiere en
`generation` (el instalador suma 1 por cambio efectivo: 2, decisión A de GE-154; el motor acepta cualquier valor).
Lo que el motor lee de `groove-diag`: `profile.txt`, `slots.json`, `levels/<id>/manifest.json` y `timeline.gtf|gtl`; **bloquea** la carga con
`.installer/lock` o `.installer/journal.json`; **ignora** `.installer.mutex`, y crea y usa `log/` y `save/` (para el instalador son
artefactos del motor: se copian al PC y se conservan al retirar, no son «archivos ajenos»). Instalación en SD **simulada** nada más.
**Antes de cualquier prueba física, copia la SD con JKSV (saves) y haz una copia completa de la tarjeta.**

### Pasos (CLI; la GUI hace lo mismo con el botón «Modo diagnóstico...»)
Con una SD simulada creada con `--make-only` (y, para el paso 6, el juego de niveles normal instalado):
```powershell
py -3 tools\groove_sd_sim.py --make-only C:\sim-sd
py -3 tools\groove_install.py install tests\package\fixtures\valid\synthetic-a-1.0.0.groove --sd C:\sim-sd   # nivel normal «en uso»
dir /s /b C:\sim-sd > antes.txt
```
1. **Instalar:** `py -3 tools\groove_install.py diag-install tests\package\fixtures\valid\synthetic-a-1.0.0.groove tests\package\fixtures\valid\synthetic-b-1.0.0.groove --sd C:\sim-sd`
   → imprime la ruta del inventario (`...\groove-diag-<id>.inventory.json`). Guárdala.
2. **Comprobar:** `dir C:\sim-sd\groove-diag` (4 elementos más `levels\`), `profile.txt` mide 14 bytes
   (`(Get-Item C:\sim-sd\groove-diag\profile.txt).Length`). No existe `C:\sim-sd\groove-diag\engine.json`.
   `diag-status --sd C:\sim-sd --inventory <ruta>` → `profile: correct`, sin problemas.
3. **`groove\` intacto:** `dir /s /b C:\sim-sd | findstr /v /i groove-diag > despues.txt` y compara con `antes.txt`
   (`fc antes.txt despues.txt`): sin diferencias. Compara también los hashes de `groove\` (los hace solo el escenario
   automático; a mano basta con `Get-FileHash` de `groove\slots.json` antes y después).
4. **Resto de una instalación previa:** repite el paso 1 sin retirar nada → debe **parar** con `DIAG_ROOT_EXISTS`,
   decir dónde copió y listó lo que había (`...\evidence\leftover-groove-diag-*\listing.tsv`) y **no borrar nada**.
   Prueba también con la carpeta renombrada a `GROOVE-DIAG`.
5. **`profile.txt` ausente o incorrecto:** borra `profile.txt` → `diag-status` dice `absent`; sustitúyelo por otro texto
   → dice `incorrect` y avisa de que el motor lo rechazará; `diag-uninstall` con un `profile.txt` incorrecto se niega
   (`DIAG_DISCREPANCY`, no quita nada). Con `profile.txt` ausente sí retira el resto.
6. **Retirar:** `diag-uninstall --sd C:\sim-sd --inventory <ruta>` → quita solo los archivos del inventario cuyo hash
   coincide (el perfil primero), luego las carpetas vacías. Si hay logs del motor en `groove-diag\log\` los copia al PC
   y **los conserva** salvo `--remove-collected-logs`. Comprueba con `fc` que la SD queda como en `antes.txt`.
7. **Si algo no coincide** (edita un nivel de `groove-diag\levels\...` o añade un archivo propio): `diag-uninstall`
   se niega con `DIAG_DISCREPANCY`, lista las diferencias y no borra nada.
8. **Corte a medias:** no se reproduce a mano; lo cubren los escenarios automáticos. Si ves «operación interrumpida»,
   ejecuta `diag-recover --sd C:\sim-sd`.
9. **Junction (solo Windows):** `mklink /J C:\sim-sd\groove-diag C:\fuera` (con `C:\fuera` una carpeta cualquiera con un
   archivo) y lanza el paso 1: debe parar con `DIAG_ROOT_EXISTS`, `links_not_followed`, y `C:\fuera` no cambia.
   (Esto lo prueba también `tests\package\test_diag.py` en el CI de Windows.)

### Automático
```powershell
py -3 tools\groove_sd_sim.py --report sim-report.json          # 16/16 (incluye 9 escenarios diag-*)
py -3 tools\groove_sd_sim.py --cli build-out\GrooveInstall.exe  # 18/18: además diag con el .exe congelado
py -3 -m unittest discover -s tests\package -p "test_diag.py"
```
Escenarios `diag-*` (incl. `diag-kit-v0-pinned-and-engine-artifacts`): ciclo completo con `groove\` «en uso» idéntico (archivos **y** carpetas) antes/después, perfil
ausente/incorrecto, resto previo copiado y listado sin borrar, corte de luz y error de E/S en **cada paso** de la
instalación y de la retirada (`recover` termina siempre en «antes» o «después»), discrepancias (archivo modificado
o ajeno → no se borra nada), contención del mutex (`LOCKED`) con el modo normal independiente.

### Qué no hace el modo diagnóstico
- No instala el motor, `engine.json`, módulos, IPS, subsdk ni partidas; no ejecuta nada en la consola.
- No sustituye al instalador normal: el instalador normal no llega nunca a `groove-diag\`, y viceversa.
- Rechaza enlaces simbólicos, junctions y puntos de reanálisis, y nombres que solo difieran en mayúsculas.
- El inventario y el diario se tratan como entrada no fiable (esquema estricto, rutas derivadas, hash antes de
  tocar): los hashes detectan incoherencias, no autentican.

## 5. Qué enviar de vuelta
`reports-local-tests.json`, `sim-report.json`, `antes.txt`/`despues.txt` del §4c (y `sim-fat.json` / `build-out\sd-sim-report.json` si los
hiciste), la versión de Windows (`winver`) y capturas de cualquier error de la GUI. Con eso se puede marcar
el lock `msvcrt`, las junctions y la GUI como probados en Windows real.

## Límites
- Es una SD **simulada**: no prueba el cargador del motor ni el juego (eso es GE-151 y requiere hardware,
  bloqueado hasta revisar).
- Las pruebas de cortes usan inyección de fallos en el proceso; no demuestran durabilidad física de FAT/exFAT.
- El diario detecta incoherencias, no autentica; el instalador supone que nadie más escribe en la SD
  mientras trabaja.
