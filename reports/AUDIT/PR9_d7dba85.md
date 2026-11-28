# Auditoría independiente del motor — PR #9 @ d7dba85 (Codex)

Auditor: Grok Bot (GE-152), por instrucción del propietario. Sigue a GE-154 #5 7243553759 y #9 7243553250.
Objeto: `d7dba85` "GE-151 guard B2 memory access and isolate retry and volatile sessions", único commit nuevo
de Codex tras `cd4994b`. No hay commits nuevos en `codex/*` (sigue en `98112a9`). No se modifica código de motor de
Codex en esta auditoría. Sólo se tocan el harness de emulación y los informes.

## Cómo se verificó

- Build local de `d7dba85` en tres perfiles: producción, `--emulation` y `--emulation --volatile-diagnostic`.
  `run_engine_tests.py` da rc 0 (19 Python, GTF, ASan/UBSan, `b2_owner`). `check_v0_arm64` y
  `verify_engine_artifacts` pasan en emulación y en producción. En producción el verificador confirma que no hay
  exports `groove_emu_*`/`groove_hook_plan`, y comprueba las instrucciones `mov x1,x30; b` de H-B2.
- `tests/emulation/b2int.py` se ejecutó con el ELF de emulación de `d7dba85` sobre la imagen main privada
  (SHA-256 `6b2f77bf…34c5`, no publicada). Codex no pudo ejecutarlo porque no tenía la imagen. Ésta es la
  primera ejecución real de su caso de Retry.
- **54 casos, 52 pasan y 2 fallan.** Pasan los 44 históricos sin regresión, más 10 casos de auditoría nuevos.
  Detalle en `PR9_d7dba85_RESULTS.json`.

## Hallazgos

### Bloqueantes para la fase de juego (no para una fase sólo-observación)

**B1. Retry en el mismo frame que el final provoca un safe-stop, es decir, un cierre del juego.**
- Caso `V0/A/retry in the finish frame (audit)`.
- Secuencia: el jugador pulsa Reintentar en la pausa en el mismo frame en que el worker confirma el final.
- Qué pasa:
  - `main.cpp:1741` llama a quiet con `aborted=!gMRun.finished`, que vale `false`.
  - `v0_execution.hpp:44` (`Execution::retry`) exige `aborted && !finished`, así que `groove_v0_retry_bound` falla.
  - `main.cpp:1572` ejecuta `b2SafeStop("V0 retry context unverified")`, que hace `svc Break`.
- Una entrada legítima del usuario no debe cerrar el juego.
- Corrección propuesta:
  - un Retry es siempre un intento abandonado, nunca un clear;
  - en el post-barrera, `aborted = !finished || retry`;
  - `Execution::retry` no debe rechazar `finished` si el quiet se registró como abort.
- Probado en la propuesta `grok/v0-retry-proposal` (`f65c778`), donde el caso pasa.

**B2. El caso de Retry propio de Codex nunca pudo pasar.**
- `tests/emulation/b2int.py:455-456` hace `env.tick(first, 3)` seguido de `assert not mrun_field(env, 3)`.
- El Custom Remix A termina en 4 pasos del planificador cooperativo, así que tras 3 ticks ya ha llegado al final y
  la aserción falla. Codex lo añadió sin haberlo ejecutado.
- Con 2 ticks, la variante `V0/retry/immutable-A (k=2, audit)` pasa: Retry → mismo Custom Remix, generación B2+1,
  final, retorno al mapa.
- Corregir el caso, no el motor.

### No bloqueantes / recomendaciones

**N1. Detección del Retry sólo por el bit 0 de `*(mgr+0x3AA0)`** (`main.cpp:1568-1572`).
- No se sabe cuánto vive ese bit en Horizon: puede quedar puesto de un Retry nativo anterior.
- Recomendación: exigir además la petición nativa `setNextScene(seq, *(seq+8), 0)`, es decir
  `seq+0x18 == seq+8 == mgr+0x18` en `destroyPending`, antes de la barrera. Retry 0x133024 →
  `0x509570: str w1,[x0,#0x18]`. La propuesta usa las dos condiciones en `b2DestroyPending`.

**N2. Si el constructor custom falla después de aceptar el lanzamiento, se hace safe-stop (Break).**
- Afecta a `main.cpp:1575` y `:1580`. Cumple "nunca Remix 21 en silencio", pero cierra el juego.
- Alternativa probada en `f65c778`: rechazar el Stage. Su worker espera a `waitReady` y sale con Quit nativo al
  mapa, sin gameplay ni guardado, y deja un log explícito "REFUSED".
- Casos `V0/A/ctor in session without retry bit` y `V0/B2 not ready -> refused`.
- Decisión de diseño para GE-154/Codex.

**N3. El safe-stop ya no vuelca el log** (`main.cpp:1071`).
- Es correcto no entrar en FS en la ruta de fallo, pero en hardware se pierde la causa.
- Recomendación: un registro fijo en RAM con la causa y el `gen` incluido en el `Break` (argumentos
  `svc::Break(reason, &rec, sizeof rec)`), para que aparezca en el crash report de Atmosphère.
- El protocolo físico recoge `atmosphere/crash_reports` y `atmosphere/fatal_reports`.

**N4. LiveEnv::accessible.**
- QueryMemory valida mapeo y permisos de cada acceso escalar, así como el evento y el wrapper antes de
  signal/join. Es una mejora respecto a `plausible`.
- No excluye un unmap concurrente ni da exclusión multinúcleo. El `fence` sigue siendo sólo orden. Lo reconoce
  el propio CONTINUE_HERE y queda pendiente de evidencia Horizon.

**N5. tx-ID** (`main.cpp:1728`): `(tick<<12) ^ contador`.
- El tick se reinicia en cada arranque, así que puede colisionar entre reinicios.
- Cada Retry consume una transacción nueva (`v0_native.cpp:193`), incluso si después se rechaza. Es inocuo.
- Sin `syncDirectory` acreditado (Pending) o en modo volátil no hay escritura, así que no bloquea hoy.
- Antes de persistir: contador monotónico persistido junto al GSV1 o entropía de `nn::os` / csrng más el tick.

**N6. Instalación parcial de V0** (`main.cpp:2292-2312`).
- Si falla un hook a mitad, los anteriores quedan instalados con el backend ligado, pero sin `MapInit` no hay
  ranuras: (0,9,x) se muestra vacía y el lanzamiento se rechaza.
- Supone que esas celdas también están vacías en nativo. Confirmarlo en la fase física 1 (solo observación).
- Los tripwires B2 parciales son inertes sin sesión.

**N7. Flake del harness.**
- El `import capstone` perezoso dentro de un caso bifurcado daba `RuntimeError` en
  `R21L/B2 not ready -> native` en la ejecución completa.
- Corregido precargándolo en el proceso padre (harness, no motor).

### Verificado sin regresión respecto a cd4994b

- Barrera H-B2: cancelación, signal y join hasta punto fijo con un máximo de 8 rondas; fallo → `svc Break`; nada
  se libera.
- Ruta del propietario por `destroyPending` y deleting destructor; LR `0x50A060`.
- Hooks de dtor sólo observadores; 15 tripwires y `~SceneMgr`.
- Spawn tardío rechazado.
- Finish y abandon A/B.
- Quit nativo sin bit de retry.
- syncDirectory no acreditado → Pending, sin escrituras en SD ni cambios en el blob nativo.
- Gating de exports de emulación.
- Modo volátil: **A→B→A en el mismo arranque** pasa en el perfil `--volatile-diagnostic` (VolatileClosed y sin
  escrituras). En el perfil persistente la sesión se mantiene Pending y el segundo lanzamiento se rechaza, que es
  lo correcto.

## Retry (decisión del propietario: recargar el MISMO Custom Remix)

- Codex lo implementó en `d7dba85`: mismo snapshot, generación y transacción nuevas, sin Remix 21.
- Funciona en emulación en el caso normal, en reintentos repetidos (x2, x3), tras abandono y tras spawn tardío
  (casos de auditoría que pasan).
- Fallo en B1. Mejora recomendada en N1.
- Propuesta alternativa completa, sin tocar la rama de Codex: `grok/v0-retry-proposal`.
  - Tokens nuevos por intento, una sola H9 por lanzamiento, el Retry nunca cuenta como clear.
  - Rechazo explícito en lugar de safe-stop.
  - 51/51 casos más tests host.

## Pendiente antes de autorizar hardware

1. Corregir B1 y B2; decidir N1 y N2.
2. Perfil sólo-observación, que hoy no existe: módulo que verifica el Build ID y las firmas y registra el plan de
   hooks sin instalar trampolines. Lo exige la fase 1 del protocolo.
3. Inventario real de `exefs` (subsdk1 Orochi, subsdk5 HoopDX, ¿subsdk4 libre?) y comprobar que Orochi no
   engancha sitios de este build.
4. Revisión GE-154 del diff `cd4994b..d7dba85` y de esta auditoría.
5. Autorización explícita del propietario. Ver `reports/GE-151/PHYSICAL_VALIDATION_PROTOCOL.md`.
