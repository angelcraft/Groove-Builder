# Auditoría independiente del motor — PR #9 @ bd8a5be (Codex)

- Auditor: Grok Bot (GE-152). Sigue a GE-154 #9 7245553760 y #5 7245554161.
- Objeto: `bd8a5be` "GE-151 arbitrate final-frame retry at B2 and isolate read-only observation", sobre `affbff8`.
- No se modifica código de motor. Sólo se tocan el harness, los informes y una herramienta de inventario de solo
  lectura.
- La propuesta alternativa `grok/v0-retry-proposal` (`f65c778`) se conserva como referencia y **no** se borra.

## Cómo se verificó (ELF definitivo de bd8a5be)

- Build local en cuatro perfiles: producción, `--emulation`, `--emulation --volatile-diagnostic` y
  `--observe-only`.
  - Los SHA-256 de ELF y NSO se registraron **sólo en local**; no se publican.
  - No se sube ningún módulo.
- `tools/run_engine_tests.py`: rc 0.
- `verify_engine_artifacts.py`: pasa en los cuatro perfiles.
- `check_v0_arm64.py`: pasa en producción, emulación y volátil.
- `check_observe_arm64.py`: pasa (93 firmas, cuatro casos, sólo escrituras en pila y en el registro propio).
- `tests/emulation/b2int.py` (T10) sobre la imagen main privada (SHA-256 `6b2f77bf…34c5`, no publicada). Codex no
  pudo ejecutarlo, porque no tenía la imagen; ésta es la primera ejecución real de sus casos nuevos.
  - **Emulación:** **62 casos, 0 fallos**:
    - los 54 anteriores;
    - 4 de Codex: immutable-B, finish-frame B y bit obsoleto A/B;
    - 4 nuevos de esta auditoría (abajo).
  - **Volátil** (sólo V0): A→B→A da fases 6/6/6, desvío en las tres y ninguna escritura en SD.
    - Los 13 "fallos" son exclusivamente las aserciones del perfil persistente: "H9 Pending" y "segundo
      lanzamiento rechazado mientras H9 Pending".
    - Son esperables en el perfil volátil. Los cuatro casos nuevos también pasan en volátil.
- Detalle: `PR9_bd8a5be_RESULTS.json`.

## Casos nuevos de auditoría (`V0/<slot>/finish-frame retry xN -> finish (Grok audit)`)

- Variantes: A×1, B×1, A×3 y B×2.
- Secuencia: Retry en el mismo frame que el final, N veces, y después dejar terminar el último intento y volver al
  mapa.
- Se exige:
  - cada Retry recarga el **mismo** Custom Remix, sin safe-stop;
  - N+1 `construct ok` con la misma id;
  - teardown B2 correcto;
  - cursor en la celda de la ranura;
  - H9 en Pending (persistente) o VolatileClosed;
  - **cero** escrituras GSV/SD;
  - blob nativo intacto salvo la palabra de selección;
  - ningún `svc Break`.
- Complementan el caso de Codex, que abandona tras el Retry.

## Estado de los hallazgos de la auditoría anterior (d7dba85)

| Hallazgo | Estado en bd8a5be | Verificación |
|---|---|---|
| **B1** Retry en el frame final → safe-stop | **Corregido.** `b2DestroyPending` captura la petición **antes** de la barrera y `b2PostBarrier(retry)` marca `aborted = retry \|\| !finished`. `Execution::retry` ya no rechaza `finished` y reinicia `finished/aborted/quiet/returned/intentReady/pending`. `SessionState::quiesced` borra `finishConfirmed` si es abort | finish-frame A/B (Codex) y A×1/B×1/A×3/B×2 (auditoría) pasan |
| **B2** caso de Retry de Codex imposible | **Corregido** (`tick 2` y `native_retry`) | immutable-A/B pasan |
| **N1** detección sólo por bit | **Aplicado** como recomendado: `bit0 && seq+8 == seq+0x18 == mgr+0x18`. Si no se puede leer → safe-stop | bit obsoleto con petición Quit A/B → safe-stop, sin Remix 21 |
| **N2** rechazo en vez de safe-stop | **Se mantiene el safe-stop** (vida de Stage/Seq no acreditada). Coherente con GE-154 | ctor sin Retry aprobado → safe-stop |
| N3 causa del safe-stop sin volcar | sin cambios | pendiente (no bloqueante) |
| N5 tx-ID entre reinicios | sin cambios | pendiente antes de persistir |

## Observaciones nuevas (no bloqueantes)

**O1. Orden en el Retry.**
- `groove_v0_retry_bound` se llama **después** de `b2DestroyHook.orig` y de cerrar `gB2`. Si falla, hay safe-stop
  antes del siguiente ctor, así que nunca se ejecuta un Remix 21 nativo. Es correcto.
- El intento descartado se clasifica como abort, sin H9 propio. El test host persistente da `plays=1, clears=0`.

**O2. `flushLog()` tras la barrera en el Retry.**
- Se escribe en la SD entre dos intentos. Está permitido (post-barrera, rev3 §5.4).
- En una raíz de diagnóstico aislada debería ir a esa raíz (protocolo §0.3).

**O3. Observe-only.**
- Verificado sobre el ELF:
  - `__module_entry__` → `initModuleList` (sólo lectura, `QueryMemory`) → `hkMain`;
  - sin `installAtOffset`, `mapRw` ni `nn::fs`;
  - el único `init_array` es el ctor estático de `hk::sm`, que llama a `hk_atexit`, un `ret` vacío; no hay IPC.
- Limitación ya reconocida por Codex: el resultado es efímero en RAM y necesita un lector acreditado.

**O4. Fallback "log-only" del perfil de producción.**
- Instala un hook en el ctor HT2 cuando fallan las firmas. No es observación pura.
- El protocolo ya no lo usa como fase 1. Valorar si debe seguir existiendo, por GE-154 "sin hook encubierto".

**O5. Compatibilidad.**
- Orochi `dd58f3f` se solapa en `0x4EFE80` (activo; nuestro hook de títulos se omite) y en `0x216530` (comentado en
  Orochi).
- HoopDX sigue siendo desconocido. Ver `reports/GE-151/OROCHI_HOOPDX_COMPAT.md`.

## Pendiente antes de hardware

1. Lector acreditado del registro observe-only, o aceptar sólo observación externa en la fase 1.
2. Perfil de diagnóstico con raíz aislada y modo de instalación sin marker de producción (Codex + GE-155).
3. Inventario real de solo lectura: exefs, versión de Orochi y hooks de HoopDX (`OROCHI_HOOPDX_COMPAT.md` §7).
4. syncDirectory, tx-ID durable, exclusión multinúcleo, join Horizon y pila transitiva.
5. Revisión GE-154 y autorización explícita del propietario. Ver `reports/GE-151/PHYSICAL_VALIDATION_PROTOCOL.md`.
