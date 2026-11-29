# Protocolo de validación física reversible — Groove Engine (Custom Remixes A/B)

**Estado: BORRADOR rev3. NO EJECUTAR.** Requiere autorización explícita del propietario (todavía no concedida) y
aprobación de GE-154. Lo prepara Grok (auditor GE-152).
- La rev2 aplica GE-154 #5 7245554161 / #9 7245553760 y la instrucción del propietario de **preservar los niveles,
  guardados y archivos Groove que ya existen en su Switch**.
- Se basa en `bd8a5be` (Codex), que ya cambió la fase 1 al registro RAM de `--observe-only`. Esta revisión conserva
  ese cambio en §4.
- rev3 (Grok, GE-154 #5 7248355567, sobre `5c16651`): raíz aislada obligatoria **conservando** lo anterior (§0.3),
  sin allowlist de desplazamientos en las fases custom (§1, §6, §9.6) y análisis de módulos con
  `tools/compat_analyze.py` en la fase 1a. El protocolo de restauración selectiva (§9) no cambia de espíritu.
- No contiene recursos propietarios ni binarios.

## 0. Principios

1. **Preservar, no limpiar.** La consola del propietario ya tiene contenido propio: niveles, packages instalados,
   `groove/` (HT3, Multi, saves, stages, logs), `subsdk4` Groove anterior, Orochi, HoopDX, IPS, partidas.
   - Todo se inventaría con hash y se copia al PC **antes** de cualquier paso.
   - El rollback sólo quita lo que añadimos nosotros, verificado por hash. Sólo restaura byte a byte lo que cambió.
   - **Nunca** se borra ni se mueve un directorio completo, nunca se desinstala un package preexistente y nunca se
     toca un archivo ajeno no inventariado.
2. **La línea base es la configuración actual con sus mods, no "de fábrica".** El objetivo final es volver
   exactamente a esa configuración.
3. **Raíz aislada obligatoria.** El perfil volátil de GE-151 usa exclusivamente
   `sd:/groove-diag/`. El contrato dedicado de GE-155 está en DIAG_INSTALLER_CONTRACT.md.
   Si Installer no soporta ese modo, quedan bloqueadas las fases activas. No usar
   la raíz del propietario como alternativa.
   - Si ya existe `sd:/groove-diag/` (de una prueba anterior), **no** se borra, vacía ni reutiliza: se copia al PC,
     se inventaría con hash y se para hasta que el propietario decida. Lo mismo para cualquier archivo previo del
     propietario: se conserva siempre.
   - `sd:/groove/` del propietario queda fuera de las fases activas: cualquier cambio allí es hallazgo y aborto.
4. **Sin marcadores ni capacidades fabricadas.**
   - No se escribe `engine.json` a mano.
   - El perfil de diagnóstico debe declararse como tal: sin marker de producción, sin progreso persistente, sin
     afirmar sync ni commit.
5. Un solo slot exefs propio. `subsdk1` (Orochi), `subsdk5` (HoopDX), `main` y `main.npdm` no se tocan.
   - Si el slot propio (`subsdk4`) ya contiene el motor Groove anterior del propietario, se sustituye
     temporalmente.
   - Ese archivo se respalda y se restaura **byte a byte** (§9.2).
6. Cualquier criterio de aborto lleva a §9 y detiene el protocolo.

## 1. Inventario y copia de seguridad previos (P0) — sólo lectura

Con el juego cerrado, generar `baseline/` en el PC:

| # | Ámbito (recursivo, todos los archivos) | Qué se guarda |
|---|---|---|
| I1 | `atmosphere/contents/0100D9F01D474000/` (exefs: subsdk*, main.npdm…; romfs; cheats) | copia completa + `inv-contents.tsv` (ruta, tamaño, sha256) |
| I2 | `atmosphere/exefs_patches/` (todas las carpetas, incluida `GrooveHT3/03FF4A3B….ips` si existe) | copia + `inv-patches.tsv` |
| I3 | `sd:/groove/` **completo**: `levels/`, `slots.json`, `stages/`, ficheros HT3/Multi, `custom-saves/`, `log/`, `.installer*`, `engine.json` si existe | copia + `inv-groove.tsv` |
| I4 | Datos de otros mods del título: `sdmc:/Orochi/` (log de Orochi) y cualquier carpeta de HoopDX u otros mods (el propietario las indica) | copia + `inv-othermods.tsv` |
| I5 | Partida: exportación **JKSV** del título | carpeta JKSV + `inv-save.tsv` (hash de cada archivo exportado) |
| I6 | Lista de packages instalados (ids, versión, ranura) leída de `slots.json` y `levels/` | `packages-before.txt` |
| I7 | Versión de Atmosphère, firmware y juego (Build ID `03FF4A3B…`) | texto/foto |

- Dos copias en el PC, en discos distintos. Un `MANIFEST.sha256` firma todo `baseline/`.
- **Control de volatilidad (Fase 0b).** Determina qué archivos cambian por sí solos con la configuración actual,
  por ejemplo el log de Orochi, logs de Atmosphère o la propia partida al jugar un nivel nativo:
  1. Arrancar el juego sin cambiar nada y jugar un nivel nativo.
  2. Cerrar y volver a inventariar.
  3. El resultado es `volatile-allowlist.txt`: rutas y, para la partida, desplazamientos de bytes que cambian en
     uso normal.
  - Sin esta lista no hay forma de distinguir el progreso normal de un cambio causado por la prueba.
  - **Alcance (rev3, GE-154):** la allowlist sólo sirve para las fases sin sesión custom (0, 1, 2 y la fase 0 de
    control tras el rollback) y sólo para rutas ajenas al juego Groove (p. ej. `sdmc:/Orochi/log.txt`). En las fases
    custom (3 y 4) **no** se aceptan cambios de progreso nativo por estar en la lista de desplazamientos: cualquier
    cambio en la partida nativa, en un archivo de guardado o en `sd:/groove/` es hallazgo y aborto.

## 2. Registros por fase

- `ht3.log` del motor: sólo en los perfiles activos (fase 2 y siguientes). Sólo se admite `sd:/groove-diag/log/ht3.log`. El perfil observe-only no lo genera.
  Se copia al PC como `F<n>-ht3.log`. Si el propietario ya tenía un `ht3.log`, se restaura en §9.
- `atmosphere/crash_reports/` y `fatal_reports/`: archivos nuevos. Si aparece alguno, se aborta.
- Inventario completo I1–I5 tras cada fase y diff contra la fase anterior y contra `baseline/`.
- JKSV: exportación al **inicio y al final** de cada fase. Comparación **byte a byte** de cada archivo exportado,
  además del progreso visible (récords y medallas del Remix 21 nativo, HT2, Remix 8). Las diferencias fuera de
  `volatile-allowlist` son hallazgo y aborto.
- Al publicar: sólo extractos anonimizados y hashes. Ningún binario, captura de recursos del juego ni partida.

## 3. Fase 0 — línea base de la configuración actual

Con los mods existentes y sin módulo nuevo:
1. Jugar un nivel nativo (finalizar y reintentar), el Remix 21 nativo y el contenido propio del propietario
   (sus niveles HT3/Multi y lo que aporten Orochi y HoopDX).
2. Anotar las celdas (0,9,0) y (0,9,1).

**Pasa si:** todo funciona como siempre. **Aborta si:** ya falla antes de cambiar nada.

## 4. Fase 1 — observación (sin hooks)

- `hkMain` se ejecuta en la inicialización de rtld, **antes de `nninitStartup`**. Ahí no se puede usar `nn::fs` y
  no se acepta un hook encubierto para volcar el log.
  - Un fallo de firma en el motor también retorna sin instalar el antiguo hook log-only.
- **1a (permitida en cuanto se autorice):** observación externa sin módulo nuevo.
  - Leer en el PC, sin escribir nada, el inventario I1/I2/I4.
  - Ejecutar sobre la **copia** del PC, con un único comando, `tools/compat_analyze.py <copia> --out <carpeta nueva>`
    (opcional `--reference-main <main original>`). Extrae hooks de `subsdk*`, identifica Orochi, analiza IPS/pchtxt
    y cruza todo con los sitios del motor (`COMPAT_ANALYZE_ES.md`). Se envía sólo `compat_report.json`/`.md`.
  - `tools/compat_inventory.py` queda como inventario mínimo (rutas, tamaños, hashes, IPS).
  - Hacer el análisis estático de `OROCHI_HOOPDX_COMPAT.md` §7.
  - No se carga ningún binario nuevo.
- **1b (condicional):** perfil `--observe-only` de Codex (`bd8a5be`, `engine/src/observe.cpp`).
  - Su único resultado es `groove_observation`, en la RAM propia del módulo. Son cinco u32: `version`, `status`,
    `checked`, `mismatches` y `firstMismatch`.
  - Valores de status:
    - **4**: el identificador GNU completo de 20 bytes y las 93 parejas de firmas coinciden durante `hkMain`;
    - **1**: falta main;
    - **2**: el Build ID es distinto;
    - **3**: hay discrepancias de firmas;
    - **0**: no hay resultado completo.
  - Lo verificó la auditoría GE-152 sobre el ELF de `bd8a5be`:
    - **cero** hooks, trampolines o escrituras de código;
    - sin `nn::fs`;
    - sin alias RW del loader;
    - sólo lectura de `.text` de main;
    - un `QueryMemory` de solo lectura en `initModuleList`;
    - el ctor estático de `sm` sólo registra un `atexit`, que es un `ret` vacío, y no hace IPC.
  - El registro es **efímero**: no genera `ht3.log` ni escribe en la SD. Sin un lector acreditado para esa misma
    instancia, vinculado al hash del módulo y al símbolo del ELF exacto, la fase 1b sólo aporta "arranca y se
    comporta igual".
  - Un status 4 durante `hkMain` tampoco excluye que un módulo cargado después (HoopDX en `subsdk5`) o un hook
    tardío de Orochi modifique esos sitios.
  - Lector preparado: tools/read_observe_result.py recibe el directorio de compilación
    observe-only y la IP privada de un sys-botbase ya instalado. Comprueba el manifiesto,
    el ELF/NSO, la lista RTLD con main y SDK fijados, la identidad del título, todo RX
    antes y después y dos muestras del símbolo. No toma una dirección de otra sesión.
    Se probó con transporte sintético; fase 1b bloqueada hasta revisión GE-154.
  - El módulo observe-only ocupa el slot propio. El `subsdk4` anterior se respalda y se restaura igual que en
    §9.3.

**Pasa si:** el comportamiento es idéntico a la fase 0 y los inventarios sólo difieren en `volatile-allowlist`.

## 5. Fase 2 — hooks instalados, motor inerte

- Módulo de producción aprobado (hash P7 de la autorización) en el slot propio.
- `subsdk4` anterior respaldado. Sin paquetes nuevos y sin `engine.json` nuevo.

1. Repetir la fase 0 completa, incluidos los niveles propios del propietario.

**Pasa si:**
- el log muestra `B2 hooks … ACTIVE` y `v0 hooks … ACTIVE`, o el aviso de hook ajeno en los hooks cosméticos
  (`OROCHI_HOOPDX_COMPAT.md`);
- todas las decisiones B2 son NoSession;
- no hay `SAFE STOP` ni crash reports;
- el Retry nativo funciona;
- (0,9,x) se ve igual que en la fase 0;
- el diff de inventario se limita a `volatile-allowlist` y al log del motor.

**Aborta si:** se cumple cualquier otra condición.

## 6. Fase 3 — Custom Remix A (perfil de diagnóstico explícito)

- **Requisito previo:** un perfil de diagnóstico con raíz aislada y declaración explícita (§0.3/§0.4).
  Sin marker fabricado.
- Si GE-155 no permite instalar sin `engine.json` de producción, esta fase queda **bloqueada** hasta que exista un
  modo de diagnóstico revisado.
- Los paquetes A/B usan ids propios del kit. Si las ranuras 0/1 ya tienen packages del propietario, **no** se
  reasignan; se usa la raíz aislada o se para.

**Pasos:**

1. **3a Finalizar.**
   - Log esperado: `construct ok id=<A>`, `B2 open … r21`, `finish confirmed=1`, `exit: quit`, `B2 barrier …
     passed=1`, `quiesced=1 aborted=0`.
   - Vuelve al mapa con el cursor en (0,9,0).
2. **3b Abandonar.** Pausa → Salir. Mismo log con `aborted=1`.
3. **3c Reintentar.** Pausa → Reintentar a mitad de canción.
   - Debe aparecer un segundo `construct ok id=<A>` con la misma id y `gen` +1.
   - Debe sonar y jugarse **A**, nunca el Remix 21 original.
   - Después, dos Retry más y terminar.
4. **3d Reintentar en el último compás.**
   - B1 está corregido en `bd8a5be`: la emulación pasa A/B y x1/x2/x3 (`reports/AUDIT/PR9_bd8a5be.md`).
   - En la consola se confirma con el ELF exacto aprobado.

**Pasa si:**
- no hay `SAFE STOP` ni crash reports;
- no aparece "native REMIX_21" durante la sesión;
- la partida JKSV es idéntica byte a byte, **sin** aplicar la allowlist de desplazamientos (rev3);
- no hay escrituras GSV en el perfil de diagnóstico;
- `sd:/groove/` del propietario no cambia (raíz aislada).

**Aborta si:** suena el Remix 21 original, hay cuelgue de más de 30 s, crash o safe-stop, se pierde el retorno al
mapa, cambia la partida o aparece una escritura inesperada.

## 7. Fase 4 — Custom Remix B y A→B→A

1. Repetir 3a–3d con (0,9,1).
2. Hacer A→B→A sin reiniciar: sólo en el perfil de diagnóstico volátil.
   - En el perfil persistente, el segundo lanzamiento rechazado mientras H9 está Pending es lo correcto.

**Pasa si:** se cumplen los mismos criterios que en la fase 3.

## 8. Fase 5 — rollback ensayado

Ejecutar §9 y repetir la fase 0. El resultado debe ser igual que la línea base.

## 9. Rollback selectivo y verificado (con el juego cerrado)

1. **Inventario post-prueba** de I1–I5 (`post/`).
   - Se compara con `baseline/` y se clasifica cada ruta en una de cuatro categorías: **añadida**, **modificada**,
     **borrada** o **igual**.
2. **Archivos añadidos.**
   - Se borran **sólo** si su ruta y su hash están en `test-added.tsv`. Esa lista contiene los archivos que copiamos
     nosotros (módulo con hash P7, paquetes del kit) y los que generaron el motor o el instalador en la raíz de
     diagnóstico.
   - Un archivo añadido que no está en la lista **no se borra**. Se para y se consulta al propietario.
   - Nunca se borra una carpeta completa. Se borran las carpetas que hayan quedado vacías **sólo** si no existían en
     `baseline/`.
3. **Archivos modificados**, por ejemplo `subsdk4`, `ht3.log`, `slots.json` o cualquier archivo de `groove/` del
   propietario:
   1. Copiar la versión post-prueba al PC como evidencia.
   2. Restaurar los bytes de `baseline/`.
   3. Verificar el sha256.
4. **Archivos borrados.** Restaurar desde `baseline/` y verificar el hash.
5. **Packages.**
   - Los packages A/B de prueba se desasignan con Groove Installer y sólo si no estaban en `packages-before.txt`.
   - Los packages preexistentes **no se desinstalan nunca**. Si su estado cambió, se restauran sus archivos por hash
     (paso 3).
   - El estado interno del instalador (`.installer.mutex`, `.installer/lock`, `journal.json`) no se edita a mano.
     Si hay transacción pendiente, se para y se usa la recuperación revisada de GE-155.
   - Si al final hace falta, se restauran byte a byte desde `baseline/` sólo con el instalador inactivo y sin
     journal pendiente.
6. **Partida.**
   - Se exporta con JKSV y se compara byte a byte con la exportación previa a la primera fase con módulo.
   - **Sólo si cambió** fuera de `volatile-allowlist` se restaura la exportación de P0 con JKSV → Restore. Antes se
     conservan ambas versiones en el PC.
   - Si cambió durante una fase custom (3/4), el cambio ya es hallazgo aunque caiga en la allowlist; se registra y
     se restaura igual (rev3).
   - Si no cambió, no se restaura nada.
7. **Verificación final.**
   - Nuevo inventario I1–I5 tras el reinicio y la fase 0 de control.
   - Debe coincidir **exactamente** con `baseline/`, salvo las rutas de `volatile-allowlist`.
   - Cualquier otra diferencia deja el rollback como **no completado**: se repite el paso 3 o se consulta.
   - Se publica `rollback-verify.txt`: diff vacío o sólo rutas permitidas, con hashes.

## 10. Bloqueos antes de autorizar

- ~~B1/B2~~: corregidos en `bd8a5be` y verificados en emulación (`reports/AUDIT/PR9_bd8a5be.md`).
- Lector acreditado del registro RAM de observe-only (§4), o aceptar sólo la observación externa. Codex propuso
  `tools/read_observe_result.py` en `5c16651` (lectura por red, sólo `peek`): pendiente de revisión GE-154.
- Perfil de diagnóstico con raíz aislada: hecho en el motor (`5c16651`, verificado por Grok: el ELF volátil sólo
  contiene rutas `ht3sd:/groove-diag/…` y exige `profile.txt`). Falta el modo de instalación de GE-155
  (`DIAG_INSTALLER_CONTRACT.md`).
- `OROCHI_HOOPDX_COMPAT.md`:
  - inventario real de sólo lectura del exefs con `tools/compat_analyze.py` sobre la copia del PC;
  - hooks de HoopDX (desconocidos);
  - versión efectiva de Orochi.
- syncDirectory, tx-ID entre reinicios, exclusión multinúcleo, join Horizon y pila transitiva.
- Aprobación GE-154 y autorización explícita del propietario con hashes exactos.

### Lector de fase 1b (preparación offline)
En Android/Termux instalar Python con `pkg install python clang`. En PC usar Python 3.
Desde el directorio del kit, preparar el lector con
`python -m pip install pyelftools==0.33 lz4==4.4.5`. Comprobar
`sha256sum -c SHA256SUMS` y `python tools/verify_engine_artifacts.py .`.
Una vez autorizada la fase física y cargado el módulo exacto, usar exclusivamente
el endpoint LAN de confianza ya existente, sin exponer el puerto 6000.
Ejecutar `python tools/read_observe_result.py . IP_PRIVADA > lectura.json`.
Aceptar el JSON solo con salida 0. Un error deja la captura inconclusa.
El cliente permite tres consultas de identidad y lecturas de hasta 128 bytes,
direcciones de 39 bits, 4 segundos por operación y 90 segundos en total.
El servicio remoto tiene otras capacidades. Conservar el JSON localmente.

El protocolo revisado de sys-botbase (olliz0r, ae13548c) no proporciona el PID
del proceso adjunto en estas consultas. Reiniciar el título invalida la sesión,
incluso si reutiliza bases. El lector comprueba identidad, bases, RTLD y RX
en ambos extremos. getBuildID aporta ocho bytes; hkMain compara veinte.
Los SHA del perfil RTLD identifican las fuentes del perfil. El estado 4 registra
las 93 firmas observadas durante hkMain; otro módulo puede intervenir después.
