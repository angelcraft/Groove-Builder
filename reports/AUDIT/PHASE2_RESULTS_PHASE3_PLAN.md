# Fase 2 física (RAM-only): resultado y plan de fase 3 (GE-154 7286492090)

Datos privados (`.bin`/`.json` del propietario) no se publican. Este documento sólo usa las cifras agregadas ya
verificadas por GE-154 en #9/7286492090 y evidencia estática reproducible con
`tools/phase2_reachability.py <main.img privado> <build A/B>` (sólo imprime offsets y hechos sí/no; PASS).

## 1. Resultado verificado (GE-154)

- 2 capturas idénticas byte a byte (2736 B, SHA-256 `ae7a4c31…5ad1`): una sola medición.
- status 0x100, installed 39, 38 backups RX y 77 palabras main conformes al lector.
- 25 363 llamadas, 0 inválidas, 0 STOP, 24 sitios PASS. Veredicto del decodificador: INCONCLUSIVE, sólo por los
  15 no visitados (índices 1-3, 5-9, 11-15, 28, 29).
- Menor margen: saveState, clase 64 KiB, minFree 64 624 frente a 30 880 (+33 744). R21Worker 65 360 frente a
  29 936. Todos los demás sitios visitados tienen un margen mayor o igual.
- Cobertura: B2 3/16 (seq0, seq4, r21Deleting), H-B2 1/1, R21 3/3, V0 17/19.
- Remix 8 con override musical preexistente (Love Me Forever): ejecución NATIVA, no A/B.

## 2. Los 15 sitios no visitados

N = necesidad del handler A/B (grupo). Umbral = N + 8192. Ningún sitio es requerido y a la vez imposible de acotar,
así que **no se propone ninguna medición física nueva**.

| Índ. | Sitio | Rol | ¿Lo alcanza A/B (mapa→A→mapa→B→mapa→A)? | Hilo | Pila | Conclusión |
|---|---|---|---|---|---|---|
| 1-3 | seqDel1-3 `0x2ABA50/0x2ABEB0/0x2AC310` | B2 tripwire Seq | No. Seq1-3 sólo salen de la fábrica `0xB660` (tipos 5/7/6); REMIX_21 (stage `0x6C`, escena `0x70`) sólo de `0xB5B0` → Seq0/Seq4 (ambos medidos) | El que borre el Seq (SceneMgr) | Camino sin disparo: hoja, sin SP, salto de cola al original (+0 B). Disparo = pánico deliberado (10 880 B propios) | Estático. Sin medir |
| 5-9 | ht2Deleting y 4 thunks HT2 `0x4291A0…0x429260` | B2 tripwire Stage HT2 | No. El perfil A/B no instala el ctor HT2 ni abre sesiones HT2; la escena de A/B no construye HT2 (stage `0x43`) | Idem | +0 B sin disparo; no pueden coincidir con un stage R21 vivo | Estático |
| 11-14 | thunks REMIX_21 `0x420C70…0x420D00` (ajustes 0x2978/0x2990/0x29B0/0x3548) | B2 tripwire Stage R21 | No en el teardown nativo: sólo por vtable de base secundaria; el teardown nativo de REMIX_21 usa el deleting primario (índ. 10, medido). Tras la barrera (`passed=1`) nunca disparan | Idem | +0 B | Estático |
| 15 | `~SceneMgr` `0x509640` | B2 tripwire | No: sólo desde el deleting dtor de SceneMgr (vtable), o sea, el fin de la aplicación | Idem | +0 B | Estático |
| 28 | campaignA `0x4A30` | V0 (contador +0xBB3) | **Posible**, según el estado del save: desde launch `0x1D3228` y desde `0x1D42A0:0x1D43D8`. Con la sesión armada el dispatcher devuelve 0 (no toca el contador) | Mismo hilo y cadena que launch/confirm (medidos) | Contador hoja. Libre ≥ minFree(launch) − 3 872 (SP V0 hasta el orig) − 0x70 ≥ 60 640; o ≥ minFree(confirm) − 0x40 ≥ 64 560. Umbral 30 880 | Requerido; acotado por razonamiento de hermanos medidos |
| 29 | campaignB `0x4A70` | V0 (contador +0xBB4) | **Posible** desde launch `0x1D3264` | Idem launch | ≥ 60 640 frente a 30 880 | Requerido; acotado |

Detalles:
- Los 13 tripwires siguen siendo necesarios **instalados** (`gB2Installed` condiciona toda sesión custom), pero no se
  **ejecutan** en el flujo A/B. Si se ejecutaran, su camino normal no añade pila: el nativo ve la misma pila que sin
  hook (comprobado en el ELF A/B `a965d565…`).
- campaignA/B: launch (frame fijo 0x70, un único llamador) y `0x1D4010` (frame 0x70, un único llamador; llama a
  confirm, de un único llamador, desde el mismo frame) son la misma cadena del mapa que A/B recorre. La cota usa el
  peor SP del grupo V0 hasta una llamada externa (3 872 B) y la N completa del grupo (22 688 B), ambos
  conservadores.
- Valores medidos (GE-154 7286792751, clase 64 KiB): confirm 65 184 B y launch 65 104 B, ambos ≥ 64 624. Cotas:
  campaignA por `0x1D42A0` ≥ 65 184 − 64 = 65 120 B; por launch ≥ 65 104 − 3 872 − 112 = 61 120 B. Umbral 30 880 B.
  Condición: misma cadena del mapa y mismo estado. `phase2_reachability.py` comprueba ahora además que, entre la
  entrada y cada llamada, el SP sólo cambia en el prólogo (epílogos de cola aparte), que todas las peticiones de stage
  0x6C del switch de escenas van a la fábrica Seq0/Seq4, y que los llamadores de Seq0 están dentro del switch.
  Límites que siguen abiertos: no es un CFG exhaustivo, no cubre el dispatch indirecto ni las rutas de
  retorno/retry/ABA, y el camino de disparo de un tripwire no queda acotado por el +0 B del camino normal.

## 3. Criterio de fase 3 acotado (propuesta)

Entrar en fase 3 (A/B volátil, ELF `a965d565…`, NSO `032d94c6…`) **sólo** si se cumple todo:
1. GE-154 acepta este análisis: 24 sitios medidos; 13 tripwires inalcanzables o +0 B; campaignA/B acotados por
   launch/confirm. No se exige 39/39 ni se declara GO por la cobertura parcial.
2. Autorización expresa del propietario para la fase 3.
3. Fase 2 cerrada: `Status` = ORIGINAL (`db172f3c…`) y arranque normal confirmados. GE-154 lo marca pendiente.
4. JKSV reciente, copia completa y actual de la SD, y volumen e inventario cotejados.
5. Árbol GE-155 1.2.0 (A = RING, B = KAERU) con `diag-status` correcto (6 ok, mutex, sin journal ni sentinel).
6. Procedimiento revisado para cambiar `subsdk4` al NSO A/B y restaurarlo (ver §4).

GO o éxito de fase 3, todo ello en `groove-diag/log/ht3.log`:
- `B2 hooks … ACTIVE` y `v0 hooks … ACTIVE`;
- `v0: construct ok` para A y para B;
- una `B2 barrier: … passed=1` por sesión;
- sin `B2 SAFE STOP` ni `tw:`;
- recorrido A→mapa→B→mapa→A completo y cues correctas (RING / KAERU);
- save nativo intacto (sin fault del detector WriteSave) y restauración byte a byte.

STOP inmediato, restaurar y avisar, ante cualquiera de estos:
- cuelgue, error de Atmosphère o pánico;
- `B2 SAFE STOP`, tripwire, `v0: … FAILED/refused/disabled` o `B2 open failed`;
- cualquier diferencia en celdas nativas;
- progreso o resultados escritos para A/B;
- un archivo inesperado en la SD;
- una restauración que no verifique.

## 4. Lo que falta para fase 3

| Pieza | Estado |
|---|---|
| Datos GE-155 en Windows | Cubiertos: `KIT_AB_GE155_WINDOWS.md` (842a931), CLI `groove_install.py` en 27fa78a (rama `grok/groove-package-validator`, existe), `diag-install/status/uninstall/recover`. Ensayado sólo en directorio temporal de Linux; PowerShell y SD real nunca ejecutados. No hace falta otra tarea Codex para el árbol de datos. ZIP `GE151-GE155-AB-1.2.0-validacion-local.zip` (`0965fd6d…`) en poder del propietario (no está en la caja) |
| Cambio de módulo A/B | **Falta.** GE-155 no respalda `subsdk4`. `phase2_inert_probe.ps1` fija el SHA de la sonda y exige `groove-diag` idéntico en Restore, así que no sirve tal cual con el árbol GE-155 y los logs. Cambio mínimo, pendiente de aprobación: un pin A/B alternativo (`032d94c6…`) y excluir `groove-diag` del inventario (lo gestiona GE-155), con el orden Install-módulo → `diag-install` → juego → `diag-uninstall --collect-dir` → Restore-módulo |
| Cierre de fase 2 | Falta la confirmación de `Status` y del arranque final |
| Revalidación local del `.bin` | Pendiente: los adjuntos no están accesibles en la caja |
| Kit privado de fase 3 | No preparado: faltan los puntos 1, 2, 3 y 6 de §3 |

## 5. Transacción de módulo para fase 3 (2026-12-01)

`tools/windows/phase2_inert_probe.ps1 -Profile AB` usa la misma transacción revisada en la fase 2 con el pin A/B:
- NSO `032d94c61c4a642472ba57bb700b8c1f104cbe013c674acdf23438e70f470a65`, ELF
  `a965d565656c38ea30e03d34e65717821af576b70922f91ddf080f774b4ee1b2`, `build-manifest.json`
  `88c81fca781ad651ddce3bd0ff952f95530d28777f06e248cb7c4862cb1a28ac` (`ab_only`, `volatile_diagnostic`). El motor no
  cambia desde ef5d11f. Las recompilaciones son idénticas.
- Se mantiene todo lo de la fase 2: SHA original completo, compat report real, copia externa verificada,
  volumen/UniqueId, inventario SHA de exefs/IPS/groove, estado antes de mutar, rollback, pre-check de Restore sin
  mutar y ningún borrado recursivo.
- Estado NUEVO en `%USERPROFILE%\GrooveCompat\phase3-ab`; el respaldo de la fase 2 (`phase2-ram`) no se toca.
- `groove-diag`: debe estar AUSENTE en Install. Restore exige que siga ausente, es decir, que GE-155
  `diag-uninstall` lo haya retirado y no queden restos. Este script nunca lo crea ni lo borra. Collect queda
  rechazado y sys-botbase no hace falta.
- Pruebas: `tools/test_phase2_script.py` 36/36 (12 casos AB) y `tools/test_phase3_cycle.py` 9/9. El segundo es un
  ensayo integrado sobre SD simulada con el CLI GE-155 real en 27fa78a y los paquetes A/B fijados: Install
  módulo → diag-install → diag-status (6 ok) → Restore rechazado → logs → diag-uninstall con recogida → Restore byte
  a byte. También cubre archivo ajeno en groove-diag (GE-155 lo conserva y el Restore del módulo se niega) y
  groove-diag preexistente. El ensayo es en Linux con pwsh; no hay ensayo Windows/FAT real.
