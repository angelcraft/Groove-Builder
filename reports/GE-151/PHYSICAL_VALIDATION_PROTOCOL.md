# Protocolo de validación física reversible — Groove Engine (Custom Remixes A/B)

**Estado: BORRADOR. NO EJECUTAR.** Requiere la autorización explícita del propietario, que todavía no existe, y la
revisión GE-154. Lo prepara Grok (auditor GE-152), siguiendo GE-154 #5 7243553759.
Este documento no contiene recursos propietarios. No se publican binarios del juego, romfs, NSO/ELF, IPS ni volcados.

## 0. Alcance y reglas

- Título `0100D9F01D474000`, Build ID `03FF4A3BEC96BDE3A2E37CE3AA4CAA0CAE8935A8`.
- Avance por fases. No se pasa de una fase a la siguiente sin que se cumplan todos sus criterios.
  Cualquier criterio de aborto lleva a §9 (rollback) y se detiene el protocolo.
- Un solo módulo propio, en un slot `exefs` verificado como libre. **Nunca** se sustituyen, renombran ni borran
  `subsdk1` (Orochi), `subsdk5` (HoopDX), `main` ni `main.npdm`.
- Sólo se usan binarios del **perfil de producción**: sin `--emulation`, con el `--volatile-diagnostic` que indique
  cada fase. Sólo hashes aprobados en el comentario de autorización.
- Partidas: copia JKSV antes de empezar. El experimento no restaura ni modifica partidas, salvo el rollback de §9
  si se detecta un cambio.

## 1. Prerrequisitos (todos obligatorios)

| # | Requisito | Evidencia que se guarda |
|---|---|---|
| P1 | Versión de Atmosphère y del firmware anotadas | foto o texto de la pantalla del sistema |
| P2 | Versión del juego cuyo Build ID es `03FF4A3B…`. El módulo lo comprueba y lo registra; si no coincide, no instala nada | estado final del registro RAM de fase 1 |
| P3 | Copia JKSV de la partida del título exportada a la SD **y copiada al PC**, con su hash | `jksv/<título>/<fecha>/`, más `sha256sum` |
| P4 | Copia completa al PC de `atmosphere/contents/0100D9F01D474000/` | ZIP más `inventory-before.txt` |
| P5 | Inventario con hash de cada archivo de `exefs/` (subsdk1, subsdk4 si existe, subsdk5, main.npdm…) y de `romfs/` si existe | `inventory-before.txt` (ruta, tamaño, sha256) |
| P6 | Slot propio confirmado como libre: no existe en P5. Si `subsdk4` está ocupado, **parar** y acordar otro slot | nota en el comentario de autorización |
| P7 | Hashes exactos del módulo y de los paquetes aprobados (`build-manifest.json` del commit aprobado; `.groove` A/B del kit) | tabla en el comentario de autorización |
| P8 | Árbol de `sd:/groove/` antes de empezar: idealmente no existe | `groove-before.txt` |
| P9 | SD respaldada y con espacio libre. Batería por encima del 50 % | — |
| P10 | Comparar el inventario de hooks de Orochi (subsdk1) con los sitios de este build. Ningún sitio compartido sin revisión | lista de sitios de Orochi (publicada por su autor) frente a `kSigsB2`/`kSigsV0` |

## 2. Registros que hay que recoger en cada fase

- Sólo para los perfiles activos posteriores, `sd:/groove/log/ht3.log`, copiado al PC tras cada fase y renombrado `F<n>-ht3.log`.
- `sd:/atmosphere/crash_reports/` y `sd:/atmosphere/fatal_reports/`: listado y archivos nuevos. Si aparece alguno,
  se aborta.
- Inventario con hash de `atmosphere/contents/0100D9F01D474000/` y de `groove/` tras cada fase. Se compara con el
  anterior; sólo pueden cambiar los archivos esperados de la fase.
- Notas de lo observado: pantalla, música, retorno al mapa y posición del cursor. Grabar vídeo es opcional y no
  debe publicarse si muestra recursos del juego.
- Al publicar: sólo extractos anonimizados del log y hashes. Ningún binario ni captura del juego.

## 3. Fase 0 — línea base de fábrica (sin módulo Groove)

1. Comprobar que el inventario coincide con P5 y que no existe el slot propio.
2. Arrancar el juego. Jugar un nivel nativo: finalizar y reintentar desde la pausa. Jugar el **Remix 21 nativo**:
   finalizar y salir.
3. Anotar el estado visual de las celdas (0,9,0) y (0,9,1) del mapa: vacías o lo que se vea.

**Pasa si:** todo funciona y no aparecen crash reports nuevos. **Aborta si:** el juego ya falla sin módulo. En ese
caso no se continúa.

## 4. Fase 1 — sólo observación (sin autorización física)

El perfil aislado se compila con `--observe-only`. Su único resultado es
`groove_observation` en la RAM propia del módulo. Contiene cinco u32
(version, status, checked, mismatches, firstMismatch). Status 4 indica que el
prefijo esperado de Build ID y todas las parejas de instrucciones coincidieron
durante hkMain. Status 1, 2 y 3 indican respectivamente main ausente, identidad
distinta y discrepancia de firmas. Status 0 carece de resultado completo.

No genera ht3.log ni usa nn::fs. El registro es efímero. Antes de autorizar
la fase física se necesita un lector acreditado para esa misma instancia,
vinculado al hash del módulo y al símbolo del ELF exacto. El arranque normal
por sí solo no confirma el resultado. Una coincidencia durante hkMain tampoco
excluye que Orochi instale algo más tarde. Conservar las condiciones P1–P10.

## 5. Fase 2 — hooks instalados, sin paquetes (motor inerte)

- Módulo de producción aprobado (P7), sin paquetes instalados y sin `engine.json`.

1. Arrancar. Jugar un nivel nativo: finalizar, abandonar y Reintentar. Jugar el Remix 21 nativo: finalizar y
   Reintentar.
2. Mirar (0,9,0) y (0,9,1): deben verse como en la fase 0, porque V0 sin ranuras las devuelve vacías.

**Pasa si:**
- el log muestra `B2 hooks … ACTIVE` y `v0 hooks … ACTIVE`;
- todas las decisiones B2 son NoSession;
- no hay `SAFE STOP`;
- los niveles nativos y el Remix 21 nativo funcionan, incluido el Retry nativo;
- las celdas se ven igual que en la fase 0;
- no aparecen crash reports;
- sólo cambia `groove/log/`.

**Aborta si:** hay cualquier safe-stop o crash, el Remix 21 nativo cambia, o (0,9,x) se ve distinta (hallazgo N6).

## 6. Fase 3 — Custom Remix A (perfil `--volatile-diagnostic`: sin progreso persistente)

**Preparación:**
- Instalar los paquetes A (ranura 0) y B (ranura 1) con Groove Installer (GE-155) desde el kit con hash aprobado.
- Escribir `engine.json` sólo si la autorización lo indica expresamente; no hay herramienta oficial todavía.

**Pasos:**

1. **3a Finalizar.** Lanzar (0,9,0) y jugar hasta el final.
   - Log esperado, en orden: `v0: map init … configured=1`, `v0: construct ok id=<A>`, `B2 open … kind=r21`,
     `v0: finish confirmed=1`, `exit: quit to return scene`, `B2 barrier … passed=1`, `v0: quiesced=1 aborted=0`.
   - Debe volver al mapa con el cursor en (0,9,0).
2. **3b Abandonar.** Pausa → Salir. Mismo log con `aborted=1`. Vuelve al mapa.
3. **3c Reintentar** (decisión del propietario: debe recargar el MISMO Custom Remix).
   - Pausa → Reintentar a mitad de canción.
   - Esperado:
     - log `v0: quiesced=1 aborted=1`;
     - un **segundo** `v0: construct ok id=<A>` con la misma id;
     - `B2 open` con `gen` +1;
     - la misma música y el mismo timeline de A, **nunca** el Remix 21 original.
   - Después, Reintentar **dos veces más** y terminar el último intento.
4. **3d Reintentar justo al final** (riesgo B1 de la auditoría).
   - Sólo si B1 está corregido en el build aprobado. Si no lo está, **no ejecutar** este paso.

**Pasa si:**
- todo lo anterior se cumple;
- no hay `SAFE STOP`, `REFUSED` ni crash reports;
- en el log no aparece ninguna línea "native REMIX_21" durante la sesión;
- los récords nativos del Remix 21 no cambian en el juego;
- sólo cambian `groove/log/` y los archivos del instalador.

**Aborta si:**
- suena o se juega el Remix 21 original tras lanzar A o tras Reintentar;
- hay un cuelgue de más de 30 s, un crash o un safe-stop;
- se pierde el retorno al mapa;
- cambian récords o medallas nativas;
- aparece una escritura en SD inesperada.

## 7. Fase 4 — Custom Remix B y A→B→A

1. Repetir 3a–3c con (0,9,1) y `id=<B>`.
2. Sin reiniciar la consola, hacer A → B → A. Esto sólo es válido en el perfil volátil (VolatileClosed).
   - En el perfil persistente, el segundo lanzamiento se rechaza mientras H9 esté Pending. Ese rechazo es correcto
     y se anota como tal, no como fallo.

**Pasa si:** se cumplen los mismos criterios que en la fase 3 y se juegan las tres sesiones.

## 8. Fase 5 — retorno a estado de fábrica (rollback ensayado)

Ejecutar §9 completo y repetir la fase 0. Debe dar el mismo resultado que la línea base.

## 9. Rollback exacto (restaura el estado de fábrica)

Se ejecuta con el juego **cerrado** y siempre que se cumpla un criterio de aborto.

1. Calcular el sha256 del archivo del slot propio. Si coincide con P7, borrar **sólo** ese archivo.
   - Si no coincide, o si hay archivos ajenos nuevos, **parar** y no borrar nada más.
   - Si P5 tenía un archivo en ese slot (no debería, por P6), restaurarlo desde la copia del PC.
2. Comparar `atmosphere/contents/0100D9F01D474000/` con `inventory-before.txt`. Debe coincidir byte a byte.
   Cualquier diferencia se restaura desde el ZIP de P4.
3. Datos Groove:
   - Desinstalar A/B con Groove Installer. Respeta su mutex y su journal; no se borra `.installer/lock` a mano.
   - Para volver al estado anterior a P8, mover `sd:/groove/` completo al PC como evidencia, incluidos el log, los
     custom-saves, los recibos y los datos corruptos si los hay. Así queda como en `groove-before.txt`.
4. Partida:
   - Exportar con JKSV la partida actual y comparar el progreso visible (récords y medallas del Remix 21, niveles).
   - Si cambió algo atribuible al experimento, restaurar la copia JKSV de P3 con JKSV → Restore.
   - Conservar ambas copias en el PC.
5. Reiniciar la consola y ejecutar la fase 0. Debe ser idéntica a la línea base, sin crash reports nuevos.
6. Publicar el resultado: hashes, inventario antes/después y extractos del log. Ningún binario.

## 10. Bloqueos conocidos antes de autorizar

- Hallazgos B1 y B2 de `reports/AUDIT/PR9_d7dba85.md`.
- Captura física del registro RAM de observe-only pendiente.
- syncDirectory no acreditado: sólo el perfil volátil permite A→B→A.
- tx-ID no único entre reinicios.
- Exclusión multinúcleo y join Horizon no acreditados.
- Pila transitiva no acotada.
- Visibilidad de (0,9,x) e IPS sin verificar.
- Inventario real del slot y coexistencia con Orochi (P6, P10).
