# Continuación GE-151 (Codex)

Rama: `codex/engine-v0.5.1-hardening`. PR #6:
https://github.com/angelcraft/Groove-Builder/pull/6
Base: `61873906f016d46ac1d47d7a5016ec6e3fe93fa9`.
Código probado: `ff2adc2a186cfc3e1a15ca1957d673cf7f230dc2`; el commit siguiente añade únicamente este informe/documentación.

Leer el AGENTS/TASKS/ROADMAP/CONTINUE/GROOVE_SPEC de la coordinación actual antes de retomar. No modificar sus archivos compartidos desde GE-151. GE-152 publica investigación en #5; no incorpora cambios runtime. GE-153/154/155 deben revisar los límites nuevos antes de usar el contrato del parser, sin convertirlo en un contrato `.groove` congelado.

Implementación, compatibilidad, comandos, hashes y limitaciones: [README.md](README.md).
Resultados verificables: [test-results.json](test-results.json).

Ya realizado: parsers acotados, máscaras/perfiles/layouts documentados, cadenas persistentes con rollback/deduplicación, metadatos validados, protección del buffer de entrada, guardado con backups y rollback de rename, bloqueo de toResults directo Multi, comprobación de asignación de trabajadores y conservación del contexto hasta después del destructor original. No rehacer estos cambios.

Verificaciones: `python3 tools/run_engine_tests.py` exit 0; 13 métodos unittest, 19 casos GTF y 3 binarios C++ con ASan/UBSan. 2 builds ARM64 completos byte-idénticos. Auditor ELF/NSO pasa; hashes en informe. No pruebas nativas del juego ni físicas.

Siguiente paso exacto: revisión del PR #6 por coordinación. Después, GE-156 necesita el harness privado/SDK o evidencia física dirigida para acreditar destrucción de hijos, ausencia de commits de progreso en Multi exit y cota de pila transitiva. No confundir la supresión de toResults con prueba de aislamiento: GE-152 identifica beginPlay/setPending/commitResult. No preparar instalación desde esta rama sin esa revisión. Mantener #3 y #6 como borradores.

Build reproducible: Clang 19.1.7 en PATH; `python3 -m venv` y `pip install -r tools/engine-build-requirements.txt`; loader a321204 con submódulos exactos de tools/loader_pin.json; stdlib verificado por tools/engine_build_pin.json. tools/build_engine.py exige salida nueva y verifica pins. No subir `.nss`, `.nso`, subsdk o IPS al repo público. Workflow engine-hardening.yml es manual y no ha sido lanzado.

## Seguimiento del ciclo nativo

Ver NATIVE_LIFECYCLE_FOLLOWUP.md y stack-diagnostic.json. Nuevo auditor
ARM64 tools/audit_engine_stack.py: 114 registros locales, NO cota LTO ni
nativa. La batería ahora pasa 15 métodos unittest; runtime sin cambios.
PR #5 recibió solicitud concreta de cadena de destrucción (0x4290F0 /
0x4207F0) y aislamiento ANTES de beginPlay 0x48B0, que ya incrementa plays
antes del ctor custom. Esperar evidencia de GE-152; omitir toResults NO
basta. No candidato instalable. No volver a pedir capturas generales.


## Última continuación: GE-152 @ 8e11d7b

Leer el último apartado de NATIVE_LIFECYCLE_FOLLOWUP.md antes de reutilizar el runtime.
Join es posterior al dtor del Stage; el supuesto anterior NO queda validado.
Exit tampoco aísla progreso/perfectos. No implementar F0–F4 sin la validación dirigida
pedida por coordinación en #5. Falta imagen/harness privado en este entorno.
Se corrige saved para reflejar éxito real y registrar contención/SD ausente.
15 pruebas Python, 19 GTF y tres ASan/UBSan pasan; nuevo build ARM64 y auditor pasan.
Resultados/hashes en SAVE_FOLLOWUP_RESULTS.json. No candidato instalable ni prueba física.
Siguiente paso: traza de reap/join/último acceso y diferencias de guardado desde antes
del launch, normal/abort/reinicio. No confundir objetos host ni capacidad 64 KiB con
vida útil o cota de pila nativas verificadas.

## V0 en curso — decisiones 3642b7e / GE-155 d3c971f

Entradas ARM64 reales en v0_entries.S y dispatcher en v0_native.cpp, enlazados en
el módulo final (sin instalación ni binding desde hkMain). v0_session.hpp contiene
H0/generación, A/B exactos, contexto confirm, cursor, identidad de sesión copiada,
resultado/quiescencia y confirmación de persistencia por ID/token. No confundir la
notificación groove_v0_quiesced con un join real: todavía NO tiene proveedor nativo.
No hay nuevo hook instalado. Legacy sigue separado.

Prueba reproducible: python tools/run_engine_tests.py; después construir mediante
build_engine.py con pins previos y ejecutar tools/check_v0_arm64.py <build>.
Requiere Unicorn 2.1.4 y pyelftools del entorno Python; no usa main privado.
Resultado V0_ARM64_RESULTS.json: ejecuta entradas del ELF FINAL, 180 coordenadas,
178 delegaciones, LR/SP/callee-saved y llamada original única, flags restaurados.
Originales y memoria son fixtures sintéticos. 336 bytes observados son solamente
este recorrido de callback; NO cota transitiva del juego. La prueba host integrada
también cubre retorno de mapa, A/B sucesivos en el mismo proceso, IO fallida y retry.

Pendiente, NO implementado: lector nativo estricto slots.json/manifest/timeline,
adaptador SD con lock/journal, conexión del constructor Multi por paquete, proveedor
real de retención Stage/registro exclusivo/join, persistencia durable H9 y guardas
completas de instrucciones/IPS/visibilidad. No generar engine.json: decisiones
3642b7e prohíben marcador para investigación sin loader funcional. .gsv160 no aprobado.
Siguiente paso: lector acotado conforme a docs/GROOVE_INTEGRATION_V0_DECISIONS.md
de coordinación, contrastar corpus GE-155 d3c971f y conectar al dispatcher existente.
No recrear las entradas ARM64 ni presentar sus pruebas sintéticas como Horizon.

Batería final: 15 métodos Python, 19 casos GTF y cuatro binarios ASan/UBSan
(incluido el dispatcher V0) pasan. El verificador opcional ARM64 se llama
check_v0_arm64.py para no exigir Unicorn al descubrir pruebas host con unittest.


## Incremento lector V0 — revisión 7239745290

Leer V0_LOADER.md, V0_LOADER_RESULTS.json y V0_LOADER_STACK.json. El lector ya existe:
engine/src/v0_loader.{hpp,cpp}; no rehacer JSON/registro ni dispatcher. Admite snapshots
acotados A/B, corpus GE-155 d3c971f y guardas lock/journal/generación. Entrada SD retenida
main.cpp::groove_v0_load_sd_levels, sin llamada automática ni hooks nuevos. Falta validar
esa ruta nn::fs en contexto seguro; loader y SessionState/constructor siguen separados.

18 métodos Python, 19 GTF y cinco binarios sanitizados pasan; 3 paquetes positivos,
64 rechazos manifest/timeline y 10000 mutaciones. ELF final/NSO auditados y ejecutado
parseRegistry ARM64 real además del dispatcher; originales sintéticos, no Horizon.

Se corrigieron guardado global en contención, retorno post, consumo de cursor y
supresión de siguiente partida nativa con IO pendiente. Faltan postcondiciones de
confirm/reverse/bits bajo contención y proveedor all-or-none del cursor; no binding vivo.
Siguiente: conectar snapshot/constructor solo tras frontera Stage/Runner retenida en
éxito Y fallo; verificar no append tardío, tokens por generación y worker real. H9 durable
pendiente, .gsv no congelado; no engine.json, hooks, instalador ni prueba física.


## Incremento constructor de pruebas y GSV1/H9 — revisión 7240144273

Leer GSV1_H9_PROPOSAL.md, V0_GSV_RESULTS.json y V0_GSV_STACK.json. Nuevos módulos:
v0_execution.hpp (snapshot→constructor/adopción en harness, cinco ints originales,
StageToken por sesión, gates finish/abort/retorno/quiescencia) y v0_gsv.hpp (160 B,
CRC/LE/ID/cotas, journal GJ01, recibos por seq/token, retries y recuperación explícita).
No rehacer el lector ni dispatcher. Tests usan Loader::load real, no valid=true ficticio.
Seis binarios sanitizados, 18 pruebas Python y 19 GTF pasan; ARM64 y auditor pasan,
decoder GSV1 ejecutado en ELF final con encoder Python independiente. IO sintética;
no nn::fs durable, Stage real, GPU ni Horizon.

Snapshots y callback tokens ya se prueban, pero Execution sigue separado del binding
vivo SessionState/r21CtorHook. GSV1/GJ01/retención de recibos requieren revisión GE-154.
IO pending no suprime siguiente sesión nativa. Corrupción se conserva; backup se
restaura solo explícitamente. No inventar score/rank/perfect ni congelar .gsv160.
Siguiente: proveedor IO/locks reales, finalizar post-lease y conectar Execution al
binding cuando el propietario Stage/join esté probado. La consulta PR #5 no tenía
respuesta nueva al revisarla en esta iteración; no se ha esperado para desarrollar H9.
Sin engine.json, instalador, hooks nuevos, Actions ni instalación.


## Incremento nn::fs + binding + Custom Remixes A/B

Leer V0_NNFS_BINDING.md y V0_NNFS_BINDING_RESULTS.json. Ya están conectados en harness
Backend/SessionState/Execution/Loader/constructor/H9 para A y B; no reimplementarlos.
La API de arm exige identidad durable separada de token de callback. Legacy H9 sin
token se bloquea si existe Execution. Proveedor V0NnFiles y FileIO compilan: IO prestada,
scoping por ID, FlushFile real, centinela/journal; .installer.mutex permanente ignorado.
No hay syncDirectory acreditado: devuelve false y H9 Pending, NO éxito ficticio.

Loader ahora aísla manifest/timeline inválido por paquete. 19 métodos Python +19 GTF
+6 binarios sanitizados pasan, build ARM64 y auditor pasan. Generador
make_v0_custom_remixes.py crea 2 .groove propios reproducibles, aceptados por GE-155
4ef9746. Kit es para validación, sin marker ni módulo instalable.

B2 rev2 d2cc779 leída. GE-154 7240789328 exige rev3 con corrección scheduler budget
exhaustion antes de aceptar evidencia; origin/grok/stage-owner aún rev2 al comprobar.
No se instala destroyPending ni se omiten dtors. Próxima revisión: V06_DISTRIBUTION_DRAFT
para estructura/rollback y datos privados requeridos. No esperar a Grok para IO/tests,
pero no activar hasta evidencia; siguen pendientes sync, tx-ID nativo y retención.


## Continuación posterior al commit 80df6db — revisión 7240789328

V06_DISTRIBUTION_DRAFT.json y V06_RESTORE_ES.md preparan estructura, exclusiones,
restauración y rutas privadas exactas. No es un ZIP instalable. Kit de remixes de
validación preparado localmente con hash documentado; se regenera con el generador.
Nueva consulta git fetch grok/stage-owner confirma aún d2cc779 rev2; rev3 corregida
no disponible, así que no integrar/activar B2 todavía. No se ha detenido trabajo
independiente ni se han solicitado nuevas capturas.


## Continuación interina Grok — rama grok/engine-b2-integration (base 98112a9)

Codex sin cuota; el propietario autorizó a Grok a continuar GE-151 temporalmente siguiendo
GE-154 7241433453. La rama codex/* NO se modificó. Leer B2_INTEGRATION.md y
B2_INTEGRATION_RESULTS.json. Ya hecho (no rehacer): H-B2 C++ (b2_owner.hpp, b2_entries.S),
15 tripwires + firmas kSigsB2/kSigsV0, dtors sin I/O, tStop antes de spawn, salida Quit
nativa sin retry implícito, gate syncCapable antes de mutar SD, binding vivo V0
(r21CtorHook→Execution, bindV0/installV0) y guard InitGameplay corregido (launchA pone
mgr+0x2904=modo). run_engine_tests rc 0; check_v0_arm64/verify_engine_artifacts pasan;
b2int.py 44/44 con ELF final + main privado (cooperativo, no Horizon, no Switch).

Siguiente paso para Codex: revisar el diff 98112a9..HEAD (sobre todo main.cpp B2/V0),
decidir si integrarlo en su rama (sin reescribir autoría). Pendiente: syncDirectory
acreditado (hoy H9 Pending = una partida custom por arranque), diseño de retry de pausa
V0, tx-ID entre reinicios, herramienta de engine.json, IPS/visibilidad, y evidencia
Horizon/física (GE-156) cuando se autorice. No candidato instalable; no hardware.
No subir main.img, .nss/.nso, subsdk, IPS ni romfs.

## PR 9 — revisión posterior a cd4994b, GE-154 7243553250

El constructor custom exige B2 y adopción. Un fallo tras aceptar el lanzamiento
termina en safe-stop sin fallback a REMIX_21 ni segundo constructor. La ruta de
fallo conserva el log en RAM. LiveEnv comprueba cada lectura/escritura escalar
mediante QueryMemory, incluidos permisos, alineación y extensión dentro de una
misma región. Comprueba también la región del evento y del wrapper antes del
signal/join. Esto no concede propiedad del grafo ni excluye un unmap concurrente.

Retry conserva Package (ID, versión y timeline), coordenadas y baseline GSV1.
Abre una generación y transacción nuevas tras cancelación y B2. Exige el bit de
retry en el constructor siguiente, antes del retorno al mapa. El instante real en
que Horizon/juego conserva ese bit sigue por verificar. Un cierre normal o un
callback antiguo no puede rearmar la sesión. En el perfil opcional
`--volatile-diagnostic`, terminar devuelve VolatileClosed y libera la sesión sin
crear intent ni escribir progreso. El perfil persistente conserva Pending cuando
no hay sincronización SD acreditada. Quedan pendientes el identificador durable
entre reinicios y la retención. Ningún perfil genera marker.

Se ejecutaron 19 métodos Python, 19 casos GTF y siete ejecutables host con
ASan/UBSan (detección de fugas desactivada en esa ejecución). La prueba enlazada
del dispatcher hace A → B → A en el mismo proceso, reintenta cada partida, cambia
los bytes del paquete del loader durante el reintento y verifica que los ficheros
permanecen idénticos. El fixture opcional multi_prueba.gtl no estaba disponible.
Los ELF/NSO ARM64 de emulación y diagnóstico volátil pasaron la auditoría de
segmentos e imports. El auditor comprueba las dos instrucciones de H-B2 y su
destino en el ELF enlazado. El perfil sin --emulation excluye las tres entradas
reservadas al harness. Unicorn ejecutó el dispatcher del ELF en 180 coordenadas
con originales sintéticos. Los 688 bytes de pila observados en esa prueba no
acotan la ruta de join ni los trabajadores.

**Reanudación privada.** Los 44 casos históricos de Grok siguen en
B2_INTEGRATION_RESULTS.json. El intento de repetirlos en esta revisión se detuvo
antes del primer caso por falta de la imagen privada. Se añadió V0/retry/immutable-A.
Proporcionar localmente `/workspace/private/groove/main.img`, imagen plana en layout
de memoria usada por Grok, SHA-256
`6b2f77bfb3111ebb58b5554254a8a5564384db2f91e081b1bc498191cbd734c5`.
El harness verifica el hash antes de ejecutar. En el workspace actual:

```sh
/workspace/toolchain/venv/bin/python tests/emulation/b2int.py \
  /workspace/private/groove/main.img /workspace/pr9-final-emu/build/GrooveHT3.nss \
  /tmp/pr9-fixture /tmp/pr9-results.json
```

El tercer argumento es una raíz SD privada de pruebas con groove/levels y
groove/slots.json del generador GE-155. Para reconstruir el ELF del harness
usar tools/build_engine.py con --build --emulation. La compilación volátil
usa --build --volatile-diagnostic. Ningún binario está autorizado para instalar.
Comparar el inventario de hooks de la versión efectiva de Orochi con los sitios de
esta compilación, verificar la instalación parcial, exclusión/vida del grafo,
join y pila transitiva antes de autorizar una prueba. Para el inventario y
restauración se mantienen V06_DISTRIBUTION_DRAFT.json y V06_RESTORE_ES.md.

## GE-154 7245553760 — revisión sobre affbff8

H-B2 captura la petición antes de cancelar: bit Retry y coincidencia entre
ID de la Seq actual, petición de Seq y destino pendiente del SceneMgr. Tras
quiescencia, Retry prevalece frente a finish. Tras el destructor original se
rearma el snapshot con nueva generación y transacción. El intento se clasifica
como abandono y no llega a H9. El siguiente constructor ya recibe Armed; un
constructor inesperado conserva el safe-stop. No se depende de volver a leer
el bit después de destruir la Seq. Se reinician las confirmaciones, quiet,
returned e intent. N2 sigue bloqueado por la vida útil no acreditada.

Pruebas ejecutadas con la herramienta local:
* 19 unittest Python, 19 casos GTF y siete binarios host ASan/UBSan (LSan
  desactivado). Se omite el roundtrip opcional de multi_prueba.gtl ausente.
* Host A/B: finalizar y reintentar en el mismo intento, generación nueva,
  callback viejo rechazado, finalizar o abandonar el siguiente. Con IO
  persistente inyectada, reintento seguido de abandono da plays=1, clears=0
  en cada ID incluso tras repetir H9. A→B→A volátil no modifica GSV.
* ELF de emulación: dispatcher ARM64, 180 coordenadas y delegación nativa
  simulada en 178, preservación LR/SP/registros. No prueba funciones del main.
* Observe-only: fuente y startup separados, sin alias RW prematuros, sin
  nn::fs ni trampolines. tools/check_observe_arm64.py ejecuta hkMain del ELF
  contra la tabla de módulos sintética con cuatro casos, comprueba las 93
  firmas y vigila escrituras (sólo pila y registro propio). Consultar
  PHYSICAL_VALIDATION_PROTOCOL.md para interpretar el registro efímero.
* SD: syncCapable es obligatorio para cada proveedor. FileIO comprueba la
  capacidad también al crear, renombrar y borrar un archivo. No hay prueba de
  commit de directorio real ni de IDs durables entre reinicios.

T10 privado: se intentó repetir la auditoría, bloqueada antes del primer caso
por ausencia de /workspace/private/groove/main.img. No se ha actualizado el
resultado histórico 52/54 de Grokki. Se conservan los 54 casos y se añaden cuatro:
pausa temprana B, colisión con finish B y bit obsoleto A/B. Comprobar la matriz
completa en la máquina que conserva el main.img plano del SHA-256
6b2f77bfb3111ebb58b5554254a8a5564384db2f91e081b1bc498191cbd734c5.
En este workspace, desde la raíz del checkout:

```sh
/workspace/toolchain/venv/bin/python tests/emulation/b2int.py \
  /workspace/private/groove/main.img /workspace/ge151-arbitration-final/build/GrooveHT3.nss \
  /tmp/pr9-fixture /tmp/ge151-private-results.json
```

Para repetir sólo A→B→A volátil usar un ELF construido con --emulation y
--volatile-diagnostic y el filtro B2INT_ONLY='V0/A->B->A'. Sólo el perfil
--observe-only usa el loader sin alias y excluye el motor de la compilación.
No hay autorización física ni publicación de binarios.

## GE-152 auditoría de bd8a5be (Grok)

- `reports/AUDIT/PR9_bd8a5be.md`: T10 en emulación con 62/62 casos. B1/B2 corregidos y N1 aplicado. En volátil,
  A→B→A da 6/6/6. Las herramientas pasan en los cuatro perfiles.
- Casos nuevos: `V0/<slot>/finish-frame retry xN -> finish (Grok audit)`.
- Protocolo rev2 (`PHYSICAL_VALIDATION_PROTOCOL.md`): preserva el contenido existente del propietario, con
  inventario/hash y rollback selectivo verificado.
- `OROCHI_HOOPDX_COMPAT.md` y `tools/compat_inventory.py`: inventario de solo lectura sobre una copia de la SD.
- La propuesta `grok/v0-retry-proposal` (`f65c778`) se conserva como referencia.

## Después de 6edc0fd — raíz diagnóstica y observación

Se conserva la auditoría de Grokki: 62/62 del perfil persistente en su entorno.
La raíz de --volatile-diagnostic es ht3sd:/groove-diag. Sólo se habilita tras
leer profile.txt exacto en el contexto normal del juego. Los 29 paths SD del
ELF final pertenecen a esa raíz, incluidos loader, registro, gates, logs,
recursos y rutas legacy. No hay fallback a la raíz de la tarjeta. GSV1 queda
volátil y los escritores legacy deshabilitados. El motor de producción mantiene
su raíz. El fallo de firma ha dejado de instalar el hook de logging anterior.

El contrato de staging y retirada está en DIAG_INSTALLER_CONTRACT.md.
Se han parametrizado las expectativas de fase y segundo lanzamiento del harness
con el perfil del manifiesto vinculado al ELF. FakeSD rechaza accesos fuera de la
raíz y prepara la fixture con el generador de paquetes sintéticos. Falta repetir
esa integración con main.img privado; no se atribuyen los 62 casos al perfil nuevo.

Validación local: 21 unittest Python, 19 casos GTF, ocho ejecutables host con
ASan/UBSan (sin LSan), incluidos A→B→A y rutas de escape. Falta el roundtrip
opcional multi_prueba.gtl. Ambos perfiles ARM64 compilan. hkMain observe-only
comprobó 93 firmas sintéticas y el ID GNU completo; el lector pasó cuatro casos
offline (éxito, proceso cambiado, RX cambiado, muestra inestable). Las pruebas
están en check_diag_profiles.py y check_observe_arm64.py. No se habló con ninguna
consola. Ni el nombre del proceso ni el transporte acreditan hardware por sí solos.

Fase 1a: compat_inventory.py sobre COPIA de SD; el JSON debe ser nuevo y estar
fuera de la copia. Para 1b, el lector localiza el módulo sin escaneo mediante
la lista RTLD validada, comprueba ELF/NSO y exige dos lecturas coincidentes.
No hay log en SD ni GDB. Faltan revisión del lector para este build, inventario
efectivo de Orochi/HoopDX/IPS y aceptación del modo separado por GE-155. No
se reserva subsdk4 ni se emite marker/ZIP instalable. Siguen pendientes la pila,
instalación parcial y exclusión del Runner en Horizon. No hay prueba física.

## Grok t171u (2026-11-29) — análisis local Orochi/HoopDX y auditoría de 5c16651

- `tools/compat_analyze.py` (+ `compat_symbols.json`, `test_compat_analyze.py`): un comando sobre la copia de la SD
  en el PC → `compat_report.json/.md` con tabla de conflictos. Guía: `reports/GE-151/COMPAT_ANALYZE_ES.md`.
- `OROCHI_HOOPDX_COMPAT.md` rev2 (Orochi verificado con binario local, historia de versiones, HoopDX main parcheado,
  MenuColumn), protocolo rev3 (raíz aislada conservando lo anterior, sin allowlist de desplazamientos en fases custom).
- Auditoría `reports/AUDIT/PR9_5c16651.md`: 62/62 persistente y 62/62 volátil (contrato propio), checks ARM64 OK.
- Pendiente: informe real del propietario, acreditación del lector RAM, modo diagnóstico de GE-155, test negativo
  sin `profile.txt`. **Sin autorización de instalación ni pruebas físicas.**

### Seguimiento de PR #9 desde a239eb6
El lector exige el rango de 39 bits y un plazo total de 90 segundos. El protocolo
físico incluye el procedimiento Termux/PC y el límite de identidad sin PID.
Todos los estados finales del observador se publican con release. Un prefijo
instalado de los wrappers V0 delega al original hasta la publicación del grupo
completo. Esto presupone un trampoline válido; queda por acreditar la seguridad
del instalador de bajo nivel ante fallo dentro de una escritura de instrucciones.
No cubre la instalación de los grupos anteriores Multi/B2.

Pruebas locales: suite de host completa, 29 rutas SD, nueve escenarios del lector,
cuatro etiquetas inválidas/ausentes en el inicializador ARM64 final (SDK
inyectado), InitGameplay ajeno sin sesión y cuatro escenarios de hkMain.
ELF/NSO verificados en ambos perfiles. El dispatcher en Unicorn recorre las
180 casillas y observa 688 bytes de pila con callbacks sintéticos. Los 62/62
de cada perfil corresponden a la auditoría anterior. Falta una cota de pila que
incluya originales y servicios y la revisión efectiva de coexistencia de Grokki.
GE-155 debe acreditar staging y restauración antes del ZIP de instalación.
Ninguna sesión física en esta revisión. El kit offline carece de árbol SD.

## Grok t172u (2026-11-29) — análisis del informe del propietario, cuatro direcciones, compat_analyze/2

- `reports/GE-151/COMPAT_USER_ANALYSIS.md`: 0x139140/0x4D9DC0/0x217960/0x514D70 (funciones que llamamos), casos
  `Foreign/*` en `b2int.py` (65/65 en ambos perfiles sobre `18c5ab1`), lista de inventario que falta.
- `compat_analyze/2`: `--detail`, comparación con las 8 versiones de Orochi, símbolos Sail, `ENGINE_CALLS`,
  `missing_inventory`. §1 del análisis pendiente del resumen saneado del bloque `orochi` del informe.

### Integración del Installer de GE-155 desde 1ec8779

El par sintético RING/KAERU usa los IDs A/B admitidos por GE-155 y la versión
1.2.0 para distinguir estos contenidos de los fixtures existentes. Uso en SD
de pruebas únicamente. No migrar niveles existentes. Con el checkout limpio
de GE-155 en 1c019d20d745ae097a40ecd0c57f51871cbfceaf ejecutar
`python tools/stage_v0_diag_test.py /ruta/installer /ruta/nueva`.
El resultado contiene el inventario externo que requiere diag-uninstall;
pasar el subdirectorio sd al T10 volátil. Se eliminó el fallback que
fabricaba la raíz diagnóstica al faltar. No generar engine.json.
Paquetes .groove SHA-256 A bd70212d84c5c442d06ce0d3df6ff3f039057cf15cad4016ff35419130985ce4
y B fb8e72aced4ef7065d3f1f46597ec00a25604f692cfb833efb3fc2413a70adf4.

Installer real y cargador C++ de host: staging, compilación A/B/A, mutex,
directorios internos, rechazo con lock o journal, recarga y retirada con
inventario. GE-155 test_diag.py: 42 casos incluidos cortes y recuperación.
Unicorn: check_v0_arm64.py acepta --installed-registry y contrasta ambos IDs
del slots.json publicado. Esta compilación A/B/A no ejecuta las partidas.
Grokki debe repetir los 65 casos T10 de cada perfil con main.img privado y
devolver el resultado de Retry y A/B/A con este árbol. 65/65 en 1ec8779 es
evidencia previa. El inventario saneado del fork Orochi sigue pendiente.

En el loader fijado, Trampoline.cpp prepara backup antes de instalar.
Hook.h (HookNInstr::installAtOffset) borra su estado ante Result fallido;
RoModule.cpp (writeRo) comprueba mapeos/rango antes de memcpy y después
llama a clearCache. No hay recuperación de excepción de CPU durante memcpy
ni prueba de exclusión de ejecutores concurrentes entre escritura y
publicación de caché. No confundir el passthrough del dispatcher con rollback
de ese intervalo. El máximo observado de 688 bytes en el ELF con callbacks
sintéticos excluye funciones originales Runner/SDK y capacidad de pila por
hilo. No se aprueba entregar un módulo instalable.

### GE-152 t172u/t174u (Grok)

- `COMPAT_USER_ANALYSIS.md` rev2. El Recorder del propietario (`subsdk1`) es un **fork** de Orochi y engancha las
  cuatro direcciones (ALTA `wait`/`initSubScene`, MEDIA `startupBGM`/`hoop` y 24 cues). `main` retail sin
  modificar, sin HoopDX. `compat_analyze --reanalyze`.
- Repetido en `874f9e6` con el árbol de `stage_v0_diag_test.py` (PIN `1c019d2`, hashes iguales):
  - T10 volátil 65/65, Retry y A→B→A incluidos (fase 6 en las tres vueltas);
  - T10 persistente 65/65;
  - `check_v0_arm64 --installed-registry` OK;
  - `test_v0_loader` 4/4.
- Pendiente de coordinar: orden de ranuras y reutilización de ids (§3b).

## GE-152 t175u: revisión Orochi Recorder a190d14

Ver OROCHI_RECORDER_REVIEW.md. Compatible según el código fuente de ambos proyectos (ningún ALTA/MEDIA; residuales BAJA/INFO).
wait/initSubScene bajan de ALTA a BAJA solo para a190d14. b2int foreign_recorder: T10 66/66 en ambos perfiles.
Pendiente: el JSON `--detail` del usuario (comandos exactos en §9; herramienta fijada en 5c0694a), la identidad del subsdk1 (`recorder_headers`) y HoopDX.
Build de Orochi no reproducido (LTO lld 19 segfault). Sin pruebas físicas ni instalación.

### GE-154 · revisión de publicación y pila desde 874f9e6

Observe-only: ver OBSERVE_PHASE1B_ES.md. Cota local demostrada de 32 bytes
desde hkMain. El grupo activo sigue bloqueado por separado.

Hakkun prepara el trampoline y publica su caché antes de escribir el sitio.
HookNInstr rechaza un objeto ya instalado. RoModule::writeRo rechaza los
mapeos ausentes y los rangos inválidos antes del memcpy. En caso de Result
fallido HookNInstr limpia su bookkeeping; esto no revierte prefijos anteriores.
Tras el callback opcional writeRo escribe por el alias RW y llama clearCache
con la dirección RX. En el ELF activo __clear_cache contiene DC CVAU, DSB ISH,
IC IVAU, DSB ISH e ISB. El indicador TLS de mantenimiento pertenece al hilo
actual. Ninguno de estos pasos demuestra exclusión de otros ejecutores, ni
recuperación de una excepción dentro de memcpy o de la publicación. El flush
por la dirección RX tampoco establece por sí solo la coherencia de los alias
en la configuración física. Arrancar antes de nnMain no acredita que todos los
demás módulos estén inactivos.

B2 instala primero los observadores y finalmente destroyPending; una cadena
corta puede dejar un prefijo instalado. HT2 y Multi instalan destructor,
trabajador y constructor consecutivamente. Los hooks opcionales se instalan
individualmente. V0 publica gV0Live después del último sitio; su passthrough
depende de un trampoline íntegro. Ningún grupo acredita una transacción
de escritura/retirada frente a hilos ya ejecutando. No probar el motor activo.

T10 admite B2INT_STACK=1 para registrar en el JSON la profundidad observada
por hilo en las llamadas del planificador, incluidas reanudaciones. Se ha probado
la atribución con dos funciones ARM64 controladas. El planificador crea pilas
sintéticas y modela CreateThread/WaitThread/DestroyThread. La salida no mide
el interior del SDK ni el margen por hilo en Switch. Para cerrar el activo se
necesitan cuerpos SDK y resolución de callbacks de las rutas efectivas, capacidad
y SP disponible al entrar en cada hilo, y justificación del peor recorrido.
El main.img privado y el SDK del título no están presentes en este checkout.

### Protocolo de primera lectura y revisión separada del rollback activo

PRIMERA_PRUEBA_ANDROID_ES.md fija el ZIP ya descargado, el hash de manifiesto,
los controles A/B, las salidas y la retirada. Quedan pendientes inventario
efectivo --detail, JKSV/respaldo, ruta cargable, endpoint y autorización GE-154.

En el build volátil examinado, build.ninja fija HK_HOOK_TRAMPOLINE_LEVEL=1.
Hook.h define por tanto N=2 instrucciones para TrampolineStaticBase. installAtOffset
guarda N palabras pero escribe instrs.size(); uninstall restaura N palabras.
Cuando la instalación produce un salto de una sola palabra, la restauración
alcanza también la instrucción adyacente. HookNInstr::uninstall no vuelve a
comparar el contenido vigente con el publicado antes de restaurarlo. Un cambio
posterior de otro módulo podría perderse incluso si el sitio principal siguiera
intacto. HookOneInstr tiene N=1. Evidencia de código del loader fijado, sin
desinstalación ejecutada. El gate V0 tampoco resuelve esta diferencia de rangos.
Antes de considerar retirada en caliente del activo habría que acreditar
propiedad del intervalo exacto, exclusión y publicación en todos los ejecutores.
La retirada del observador se efectúa con el proceso cerrado y la consola apagada.

Inventario revisado por GE-154 en 7266377927: preparar sólo el intercambio
temporal de subsdk4, con copia externa y SHA completo de modules.subsdk4.
FASE1B_WINDOWS_ES.md reemplaza la hipótesis anterior de destino libre para
esta SD. Procedimiento condicional, pendiente de autorización. Nuevo cruce
offline observe_recorder_overlap.py: seis firmas nominales del Recorder más
las coincidencias del inventario privado. Estado 3 válido prueba que hkMain
terminó su recorrido; se conserva la discrepancia. No se hizo prueba física.

## GE-152 t176u: veredicto de inventario observe-only

Ver OBSERVE_ONLY_INVENTORY_VERDICT.md.
- SD real: main retail 494c35e7, Recorder 4529038f (58/58 cabeceras con la configuración completa de a190d14; binario no reproducido), v0.5 db172f3c en subsdk4, npdm f9e0f494, sin HoopDX.
- IPS legada 2aff392f: solo datos kGrid w1c9, sin solapes; mantenerla para observe-only.
- Destino propuesto: sustitución temporal de subsdk4 con copia de seguridad y hash.
- Observador esperado: status 4, o 3/6/0x514d70 si el Recorder se inicializa antes (check_observe_recorder.py).
- Sin autorización de instalación ni pruebas físicas.

### Primera lectura física y reducción de pila de B2

GE-154 recibió evidencia del propietario en #9 comentario 7266847120.
Switch OLED: version=1, status=4, checked=93, mismatches=0, first_mismatch=0,
ELF y NSO del observador coincidentes. Falta confirmar restauración de subsdk4,
cotejo de ExeFS/IPS/groove y control de arranque; no se solicita otra lectura.

Motor activo: B2 compacta la lista privada de trabajadores y conserva sólo el
estado validado y la presencia del handle para cada candidato. Mantiene el
orden cancelación → fence → señales → joins → nueva lectura de la lista.
Rechaza una ronda que superaría la capacidad acumulada antes de tocar trabajadores.
El marco local del punto de entrada enlazado groove_b2_destroy_pending pasa de
2752 a 1600 bytes en el perfil volátil ARM64. La prueba host ASan/UBSan incluye
nodos terminados intercalados y dos nuevos trabajadores aparecidos al hacer join.
No incluye en la medida local los callees del juego ni Horizon.

hkMain deja de instalar grupos dependientes si installB2 falla. En Unicorn,
tools/check_b2_install_stop_arm64.py ejecuta el ELF final con las firmas
sintéticas correctas salvo destroyPending. Verifica llegada al rechazo B2,
retorno, cero llamadas de instalación y cero escrituras en main. El mismo test
detecta la continuación indebida con el ELF anterior al retorno temprano.
No revierte un prefijo instalado ni resuelve una excepción durante publicación.

Build ARM64 volátil ELF/NSO verificado; check_v0_arm64 pasó. Pendiente T10
privado sobre la revisión nueva, pila transitiva y exclusión/publicación.
Los 66/66 por perfil de Grokki preceden a este cambio. Sin paquete activo.

### Perfil experimental volátil limitado a las ranuras A/B

El propietario confirmó restauración del subsdk4 original y coincidencia de
ExeFS, IPS y groove/. El arranque final posterior a la restauración no figura
en esa confirmación. No repetir la lectura OLED.

Desde 1e74549, build_engine.py --ab-only implica diagnóstico volátil.
Usar --emulation adicional sólo para T10. Ambos perfiles ARM64 compilados.
El constructor R21 sólo adopta el remix en la ruta V0 armada; la entrada
ordinaria delega directamente al constructor del juego. No instala los tres
trampolines legacy HT2 ni los nueve opcionales de títulos, gráficos y mapa.
Conserva los 17 de B2 (incluidos sus detectores HT2), tres de R21 y 19 de V0.
Esto reduce los sitios de instalación posibles de 51 a 39; no acredita exclusión
o publicación segura en ninguno de los 39. No cambiar flags del perfil completo.

Pruebas: check_ab_profile_arm64.py sobre el ELF de emulación comprobó 39 offsets
únicos contra los tres grupos de firmas. verify_engine_artifacts en ambos
perfiles. check_b2_install_stop_arm64, check_diag_tag_arm64 y check_v0_arm64
--installed-registry sobre ELF final. Marco propio de destroyPending: 1600 B.
No mide subllamadas de Runner ni SDK. T10 privado pendiente por falta de
main.img fijado; usar B2INT_STACK=1 en el perfil reducido, incluidas dos pruebas
de no adopción legacy con FORCE y el recorrido V0 Retry/A→B→A. Para cotejar
1e74549 conservar por separado los resultados del perfil completo. Adjuntar
picos por hilo con procedencia y callees modelados; no sumarlos como cota.
La seguridad física sigue dependiendo de exclusión/publicación durante init y
de la pila total por hilo. No se ha creado un ZIP instalable.

### Auditoría Grok de 1e74549 + 3a55df7 (2026-11-30)

Informe: reports/AUDIT/PR9_1e74549_3a55df7.md. Ambos commits son correctos y coherentes con los
invariantes. Hallazgo: el harness T10 no modelaba getScenePtr (0x4D9EA0), así que los cues V0 se
descartaban (calls=0, callsSkipped=2) y los 66/66 anteriores no probaban la reproducción de la
carta. Corregido en tests/emulation/b2int.py. Ahora se exigen los cues exactos (A hoop ×2,
B frog3 ×2), con la escena del slot y callsSkipped=0, en finish, Retry y A→B→A.

Resultados en 3a55df7 con B2INT_STACK=1: AB-only 28/28, volátil 66/66, persistente 66/66.
Picos de SP: principal 11,8 KB (volátil/AB) y 13,3 KB (persistente); worker 10,3/11,9 KB, sin los
marcos SDK. Pendiente: comprobación estática del plan de 39 sitios en el ELF real AB, cota de pila
con los marcos SDK reales, y la prueba física (no autorizada; copia JKSV previa).

### Segunda pasada Grok (2026-11-30): plan estático AB y pila

- tools/check_ab_profile_arm64.py tiene ahora un modo para el ELF real (`emulation=false`). Ejecuta el hkMain real con
  installAtOffset interceptado. Resultado: 39 sitios, orden por grupos con el disparador al final, BL perfect correcto,
  0 escrituras de juego y 0 lookups. Falla cerrado en 6 fronteras. PASA sobre la build real `--ab-only` local.
- tools/stack_bound_arm64.py (con entradas privadas `--main`/`--sdk`, nunca commitear las imágenes) da una cota estática propia de
  22,7 KB en AB (camino V0 MapInit → GTF anidado 17 niveles → snprintf). `printf_core` tiene un marco de 8 240 B.
  El SP propio en cualquier llamada externa es ≤ 3,9 KB. El hilo principal tiene 1 MiB y los hilos del juego 64 KiB.
  Resumen saneado en reports/AUDIT/PR9_afdbdd4_STACK.json.
- Faltan los marcos SDK: el módulo `sdk` no está disponible. Persistir el fallo B2 no es trivial; la propuesta está en el informe.

### Tercera pasada Grok (2026-11-30): SDK

- SDK privado validado: nnSdk 21.4.0, 252/252 importaciones y 18/18 símbolos. No se commitea.
- Fondo de hilo: 176 B. SDK `nn::fs`: 4,9 / 10,6 / 15,0 KB según la heurística virtual.
- Callbacks en 64 KiB: ≤ 15,3 KB. Hooks: 22,7 KB + D nativo sin medir (cabe D ≤ 41,8 KiB en 64 KiB).
- Formateador entero: no se implementa. Detalle en reports/AUDIT/PR9_afdbdd4_SDK_STACK.json y
  tools/sdk_stack_bound_arm64.py.
- Pendiente: D por sitio y el hilo de cada hook (prueba física no autorizada; copia JKSV previa).

### Cuarta pasada Grok (2026-11-30): fase 2 preparada

- Build: `tools/build_engine.py --inert-probe`. Comprobación: `tools/check_inert_probe_arm64.py <build>` (PASS).
- Decodificar el resultado: `tools/decode_stack_probe.py stack_probe.bin`.
- Instalar, recoger y restaurar en Windows: `tools/windows/phase2_inert_probe.ps1`.
- T10 con cues ordenadas (fn, slot y args) y negativos: AB 31/31, volátil 69/69, persistente 69/69.
- El motor A/B no cambia (artefactos idénticos).
- Pendiente: autorización del propietario para la fase 2 física (JKSV antes), devolución de `stack_probe.bin` y
  decisión GO/STOP. Después, la fase 3 (A/B volátil `a965d565…`).

Desde d01ec0c: KIT_AB_GE155_WINDOWS.md documenta GE-155 27fa78a y el kit
1.2.0, inventario fuera de la SD, recuperación y retirada. Ensayo CLI en
directorio temporal de Linux: seis archivos inventariados correctos, mutex
presente, cero problemas; retirada root_removed=true, kept=[], sin cleanup
pendiente. PowerShell y hardware no ejecutados. Handoff RAM-only solicitado
a Grokki en #9/7281315382; esperar SHA y verificador corregidos antes de
integrar. No usar el perfil con pintado/volcado de d01ec0c.

### Quinta pasada Grok (2026-11-30): sonda RAM-only (GE-154 7281227806)

- La sonda ya no escribe en la SD ni pinta la pila ni usa `svcQueryMemory`: bloque `groove_probe` GRVPRB02 (2736 B,
  `.data`) leído por sys-botbase con `tools/read_probe_result.py` (RTLD fijado + RX verificado, sólo peeks).
- Decodificador por clase de pila con minFree y umbral N + 8192; no visitados/inválidos = INCONCLUSIVE;
  PASS-MEASURED no es GO automático. Tests: `tools/test_decode_stack_probe.py`, `tools/check_probe_reader.py`,
  `tools/test_phase2_script.py` (pwsh, SD simulada).
- Script Windows con Install/Collect/Restore/Status; NSO de la sonda `14f6d8f9…` fijado en el script.
- Motor A/B intacto (`a965d565…` idéntico); T10 31/31, 69/69, 69/69.
- Pendiente: revisión de GE-154 y autorización expresa del propietario. Sin autorización física.

### Sexta pasada Grok (2026-11-30): RX post-instalación (GE-154 7281913524)

- El lector ya no exige el RX estático: `tools/probe_rx_model.py` predice los 38 backups de Hakkun (w0 + B de retorno),
  el BL perfect y las palabras de main; `check_probe_reader.py` lo valida contra el código real de Hakkun en Unicorn.
- Script Windows: SHA original completo fijado, compat report real, `-ExternalCopy` obligatorio, volumen e inventario
  comprobados antes de Restore. Mock-SD 24/24.
- Kit privado `GE154-phase2-ram-probe-14f6d8f9-rx.zip` `0811fda6…f678` (NSO de la sonda sin cambios `14f6d8f9…`).
- Motor A/B intacto (`a965d565…`); T10 31/31, 69/69, 69/69. Sin autorización física.

### Séptima pasada Grok (2026-11-30): fase 2 física hecha (GE-154 7286492090)

- 24 PASS, 0 STOP, 0 inválidas; INCONCLUSIVE sólo por 15 no visitados. `reports/AUDIT/PHASE2_RESULTS_PHASE3_PLAN.md`
  + `tools/phase2_reachability.py` (PASS): 13 tripwires inalcanzables en A/B o +0 B; campaignA/B requeridos pero
  acotados por launch/confirm. Sin nueva medición física.
- Fase 3 pendiente de: aceptación GE-154, autorización del propietario, cierre Status/arranque de fase 2 y
  procedimiento revisado del módulo A/B (pin `032d94c6…`; GE-155 gestiona `groove-diag`). Sin kit de fase 3.

### Octava pasada Grok (2026-12-01): transacción de módulo A/B para fase 3

- `phase2_inert_probe.ps1 -Profile AB` (pin NSO A/B `032d94c6…`, estado nuevo `phase3-ab`, groove-diag ausente en
  Install y Restore; GE-155 lo gestiona). Mock 36/36; ciclo integrado con GE-155 27fa78a 9/9
  (`tools/test_phase3_cycle.py`). Reachability reforzada (SP hasta call sites). Kit privado de fase 3 preparado fuera
  del repo. Sin instalación: la ejecución física espera autorización expresa del propietario y la revisión de GE-154.

Fase 3C desde 6dc1bdd: PHASE3C_ES.md registra A/B/A físico y recuperación
reportados. Custom Remix C 1.0.0, ID nuevo, GE-155 27fa78a en SD simulada.
El NSO A/B exacto se reutiliza sin cambios. check_remix_c_arm64.py verifica en
el ELF instalado 12 cues y dos cortes con callees modelados, stop y reentrada
del trabajador. Pila de 112 B por trabajador en la muestra, sin Runner/SDK
transitivo. Pendientes T10 privado, comprobación Windows y revisión del
contrato de instalación de C antes de un ensayo físico.

Revisión GE-154 7377128618: modo privado B2INT_PHASE3C=1 añade nueve ensayos
dirigidos al chart C, incluido orden temporal sin ordenar el log, Retry y Quit
a ambos lados de los cortes y picos SP con B2INT_STACK=1. Validada la sintaxis.
El intento T10 se bloqueó al inicio por main.img privado ausente del entorno.
Procedimiento y límites en PHASE3C_ES.md. No se recompiló el motor. Sigue
pendiente la aprobación GE-155 por ID y hash de C para cualquier SD física.

### Corrección del pin retail y de la equidad del planificador

T10 exige ahora el flatten retail 87e4650afe8ec3c35c462a6ef3d20f3f818808c788815b6c456cc48853a5f722,
tamaño 0x1400000 y las 93 firmas de sigs.hpp antes de instalar sus parches.
Según CODEX_VISUAL_HANDOFF.md de 509102d, el anterior 6b2f77bf… corresponde
a un NSO modificado con diferencias sólo en 0x429910–0x42B226 y
0xA66BF0–0xA66DD0. RO/RW y layout coinciden. El harness sigue usando las
mismas tablas/vtables y PLT, con verificación adicional de las entradas.
Las regiones alteradas pertenecen a HT2 y a la cueva; cualquier regresión
legacy HT2 bajo retail debe evaluarse sobre este perfil. El JSON etiqueta
image_profile=retail-87e4650a para no mezclar los resultados históricos.

Se reprodujo con una regresión sintética que el primer hijo preemptado recibía
otra vez el turno antes de ejecutar el segundo hijo runnable. Sched ahora
reanuda desde el siguiente hijo elegible, preservando bloqueos, auto-clear,
join y límite de cuatro presupuestos por hijo. test_scheduler_fairness falla
antes y pasa después; test_stack_sampling también pasa. Esto corrige la
equidad observada del modelo. No establece que sea la causa única de los
nueve fallos de C ni acredita la cronología Horizon. El orden del oráculo C
sigue comparándose sin ordenar los eventos.

El main.img privado no está presente en este Cloud. No se pudieron repetir
los nueve casos ni comprobar las dependencias contra sus bytes. Ejecutar el
mismo comando T10 local con el checkout actualizado, ELF y manifiesto existentes.
No se recompiló el motor. Pendiente resultado privado y revisión del desfase
por frame en la creación de hijos si aún falla el oráculo.

### Instrumentación del adelanto de cortes comunicado en C

Con retail y firmas 93/93, el propietario observa 2,5,8,16,11,18,21,24,32,27,34.
Se añade chart_clock_traces al resultado de cada caso C, incluidos los que
fallan. Captura pasiva en constructor 0x514A90 (padre en x5), append 0x5153A0,
STEP 0x514E00, wait 0x514D70, push/pop/restore, inicio de cada worker y cues/cut.
Registra entrada y retorno nativos con clave hilo OS/SP/LR. Cada fila contiene
frame global de Env.tick, trabajador que se está avanzando, intento, reloj
absoluto +0x278, deuda +0x10, origen y tick relativo. frame es ordinal de
barrido; no se le asigna duración ficticia. El reloj común del Runner sigue
sin offset acreditado.

spawnR21 crea trabajadores secuencialmente con el mismo parent y añade cada
uno al Runner. mSwitchThread y mCueThread capturan su propio +0x278 al entrar.
Env.tick toma una instantánea del listado por barrido; los hijos añadidos
durante ese barrido esperan al siguiente. El orden de listado y las esperas
nativas pueden distinguir el inicio lógico del inicio de ejecución. La nueva
traza permite comprobar si los orígenes/deudas difieren al crear o arrancar,
o si STEP/Wait adelantan de forma distinta al trabajador switch. No se altera
ese comportamiento ni se ordenan eventos para conseguir PASS.

Pruebas sintéticas: entrada/retorno de wait, reloj relativo vs absoluto,
frame constante durante la llamada y overflow explícito de 16000 filas.
Pendiente repetir los nueve T10 localmente con el main privado. Sin sus
trazas no está determinada la atribución harness/motor. No recompilar.
El JSON es evidencia privada y puede contener direcciones de la emulación.
Compartir sólo un resumen saneado.

### Vencimientos compartidos en T10 C desde la traza de 858fb68

El JSON privado recibido tiene nueve fallos y confirma que todos los workers
arrancan con origen cero. En los frames 6/10, STEP reanuda el corte cuya
espera programó 7680/15360 mientras otros workers siguen en 5280/12960.
wait publica +0x278 antes de bloquear; STEP retorna al cuerpo de wait.
Por tanto una ronda de STEP por nodo no representa un intervalo musical
común. El fallo demostrado está en ese modelo de avance del harness.

RunnerTime modela el dominio de vencimientos: elige el menor +0x278 de los
trabajadores activos, avanza su tiempo de simulación y llama a STEP de los
que vencen allí. Conserva el orden de lista en empates, descubre nuevos
hijos al siguiente avance (que puede ser del mismo instante) y reinicia el
dominio cuando se construye una nueva Seq/Runner en Retry. No escribe
+0x278, +0x10, señales ni estados. Un vencimiento atrasado hace fallar el
caso con ambos tiempos, sin reajustarlo. La traza incluye runner_time para
compararlo con origen, reloj individual, deuda y frame ordinal.

Se activa en los nueve casos de C con B2INT_PHASE3C=1. Los escenarios previos
mantienen su modelo para evitar atribuirles validación nueva. Barrera y
join conservan la ruta existente y despiertan trabajadores cancelados
mediante los eventos nativos. Los oráculos de orden, final, Quit, Retry,
pila y trabajadores vivos se conservan.

Regresión sin main: esperas de 960/1440 frente a 1920, empates, nuevo hijo
al mismo vencimiento y rechazo de retroceso (3 tests). Pasan también los
2 tests de traza y sintaxis. Esta corrección modela los vencimientos
evidenciados por las esperas originales. No ejecuta el bucle superior del
Runner original ni acredita su campo de reloj o frecuencia de actualización.
Pendiente repetir T10 C con main retail privado para comprobar las nueve
rutas nativas y cualquier deuda heredada adicional. El motor y el chart
permanecen en las revisiones previas.

### Oráculo IO de C tras T10 cc408c7

El propietario aportó t10-corrected.json: nueve casos llegan al assert de
mutaciones después de las comprobaciones cronológicas, final/Quit/Retry y
teardown. La comparación del blob estaba después del assert que fallaba;
queda pendiente su ejecución local completa.

FakeSD conserva resultados de cada mkdir, incluidos intentos sin cambio.
El oráculo permite exactamente groove-diag, groove-diag/log y
groove-diag/save durante mapInit, y exige rc 0 o 0x402, existencia como
directorio y ausencia de symlink. Verifica correspondencia de todos los
intentos con sus resultados. Fuera de mkdir sólo acepta create/write/flush
en log/ht3.log. Rechaza creación/escritura/rename/delete de saves incluso
cuando el archivo se haya eliminado antes del inventario final. save y
custom-saves deben estar vacíos. Se mantienen comparación de archivos y
blob nativo (con excepción previa del contador nativo de retorno).

Cuatro regresiones host pasan: inicialización/log, operaciones de guardado,
errores mkdir/fase/ruta/resultado ausente y save no vacío/operación log
inesperada. Sintaxis b2int pasa. T10 con originales sigue siendo local.
Picos comunicados por el propietario: main 11840, controlador 10256,
cues/cortes 208 B, observaciones del harness que excluyen callees modelados.

Coordinación GE-155 en PR8 comentario 7388369549: solicitar allowlist
específica ID C 4a7bccde… / paquete SHA 9b5e6c7d… / versión 1.0.0, C solo
en A, verificación de contenido y rechazo de mezcla A/B. Pendiente respuesta
y contrato revisado antes de cualquier instalación física.

### Cierre de T10 fase 3C y candidato Windows

JSON privado del propietario desde 1dbe371: 9/9 PASS, FAILURES vacío,
orden/final/Quit/Retry/barrera/guardados vacíos y comparación del blob
aprobados. El contador nativo de guardado de retorno cambió en los nueve
casos, conforme a la excepción explícita del harness. Resumen sin direcciones
en PHASE3C_T10_RESULT.json. No repetir T10 nominal.

Al no existir actualización GE-155 en la rama al retomar, se implementó en
codex/ge155-phase3c, 10f3c5b (Draft PR #11), el gate exacto del ID+versión+
SHA del paquete C, sólo diagnóstico, solo en slot A, sin mezcla con A/B.
Suplantaciones del ID, alteraciones y modo normal se rechazan.
150 tests y 1520 subtests pasados en Linux; GUI omitida sin pantalla.
El oráculo nativo del cargador, omitido inicialmente por variable ausente,
se ejecutó por separado: 5/5 PASS con GROOVE_ENGINE_SRC fijado.

Kit privado GE151-Custom-Remix-C-Windows-Candidate.zip:
540ed8e4ddb3ef3c1ba95468b00cc83e1abbba0bbe677dfc18f72afe152a09a5.
Incluye fuentes Installer del commit fijado, NSO físico A/B 032d94c6…
y ELF cuyos segmentos se cotejaron, paquete C 9b5e6c7d…, script
phase2_inert_probe.ps1 en modo AB con StateDir nuevo, guía Windows,
manifiesto y SHA256SUMS. Verificación de hashes y archivo ZIP completa.
CLI del kit ensayada en raíz temporal: instalación sin modo dev, recogida
de log y retirada completa. El motor conserva sus bytes.
Guía exacta en PHASE3C_WINDOWS_CANDIDATE.md.
Pendiente revisión de GE-154 del gate y procedimiento para autorizar el
ensayo físico C. PowerShell actualizado con C pendiente de Windows.
JKSV pendiente de comparación. C todavía sin prueba física ni cota GPU.

Remix C físico reportado: 12/12 cues, 2/2 cambios, 0 skipped/late.
Remix D inicia en REMIX_D_MUSIC.md. Preparación host remix_music.py lee
audio PCM WAV desde el .groove editor existente, compila GTF y calcula
muestras por BPM/offset con racionales. 3 tests pasados. La vinculación
nativa bgm_id/recurso/tempo sigue pendiente de los cuerpos privados.
native_music_report.py preparado para main retail local. Se solicitó
song/BPM/origen beat0. Sin modificaciones de motor ni runtime package.

Honeybee WAV y primer music-native-roots recibidos por canal privado.
Validados PCM16 estéreo/48k, duración102.876s, 137BPM, offset+0.070.
Proyecto de autoría D generado fuera de Git y reimportado con editor442cd5a,
con audio19752240B y patrón C (12 cues/2 cortes). Generador reproducible
make_remix_d_project.py, test1/1. La cadena nativa sigue pendiente de
1309A0 / 1392C0 / 128E40 y deriva initSm a128510/128580. Se corrigió
analizador --chain con CFG (2 tests) para ver instrucciones de argumentos
y campos, ausentes en el informe inicial. REMIX_D_MUSIC.md documenta el
comando local ampliado y el bloqueo exacto. Sin intervención en Switch.

Cadena musical55 nodos recibida y revisión GE1547391657590 aplicada.
Recuperados CWV y dos WMB reales de Drive; no pedirlos de nuevo.
Nuevo native_music_assets.py convierte audio desde el .groove editor por
cwvtool MIT externo bbc0460c…, DPCM, y produce preescucha/manifiesto privado.
Honeybee CWV generado ec81e258…eb23d0; 4938049frames/48k/estéreo, RMS22.4051.
10 tests PASS incluyendo conversor real; sin playback nativo acreditado.
CWV/WMB/audio/JSON privados fuera de Git; NSO C sin recompilar ni instalar.
--bindings en native_music_report.py resuelve específicamente formatoA803F0,
vptrD560A0, continuación4E17F4 y reloj, con hash retail obligatorio.
Siguiente dato externo exacto: ejecutar el comando PowerShell al final de
REMIX_D_MUSIC.md con main.img ya existente en GroovePrivate y adjuntar
music-native-bindings.json privado, o aportar main.img aquí por privado.
No hace falta nueva captura de consola. Sigue bloqueado el descriptor
propio→cargador nativo y el reloj/seek/Pause/Retry; install_allowed=false.
Usar manifest de native-assets-v1 en /workspace/remix-d-private para
calendario137BPM/offset0.070, beat0source3360. No confundir la preescucha
decodificada en host con prueba audible Switch. No repetir T10 C nominal.
