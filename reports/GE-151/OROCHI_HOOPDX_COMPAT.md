# Inventario de compatibilidad: Groove Engine × Orochi × HoopDX (build 03FF4A3B)

- Autor: Grok (GE-152, auditor). Estado: **análisis estático**, no validado en hardware.
- Referencias:
  - motor `bd8a5be` (`engine/src/main.cpp`, `engine/src/sigs.hpp`);
  - Orochi público `iestyn129/Orochi` `dd58f3f` (2026-11-03, MIT), leído en local y **no** copiado al repo.
- No se publican binarios de terceros ni del juego. Las direcciones son offsets de `main` (sin base).

## 1. Slots exefs

| Slot | Contenido conocido (docs del repo / propietario) | Lo toca este motor |
|---|---|---|
| `main`, `main.npdm`, `rtld`, `sdk` | juego 03FF4A3B | **no** |
| `subsdk1` | **Orochi** (Hakkun, `TRAMPOLINE_POOL_SIZE 0x10`) | **no** |
| `subsdk4` | **motor Groove anterior del propietario** (GrooveHT3 v0.5), slot propio | **sí: sustitución temporal**, respaldo byte a byte y restauración (protocolo §9.3) |
| `subsdk5` | **HoopDX** (Hakkun, `TRAMPOLINE_LEVEL 1`, Sail; sin fuente pública) | **no** |
| `subsdk6` | posible MenuColumn de experimentos anteriores (`prepare.py` de main) | **no**; inventariar |
| `atmosphere/exefs_patches/GrooveHT3/03FF4A3B….ips` | IPS legada v0.3.x (datos de la rejilla world1 col9) | **no**; se conserva |
| otras carpetas `exefs_patches/GrooveStage68*`… | IPS de sondeo de experimentos | **no**; inventariar |

- `V06_DISTRIBUTION_DRAFT.json` mantiene "nunca sustituir subsdk1/subsdk5" y "no suponer subsdk4 libre".
- Si en la consola `subsdk4` está ocupado por algo que no es Groove, se para y se decide con el propietario.

## 2. Sitios que modifica este motor (bd8a5be, perfil de producción)

Todos se instalan con trampolín Hakkun (`installAtOffset`). Sólo se reescriben las primeras instrucciones del sitio.
Además hay un `BL` reescrito en `0x206A54`. No hay escrituras de datos en `main`.

| Grupo | Offsets | Si la firma no coincide |
|---|---|---|
| HT2 (`kSigs`, hookSite) | ctor `0x428D70`, worker `0x428EF0`, dtor `0x4290F0` | HT3 desactivado. Modo "log-only" con un hook en el ctor HT2 si ese sitio está intacto |
| R21 / Multi (`kSigsMulti`) | ctor `0x4202C0`, worker `0x420720`, dtor `0x4207F0` | sólo se desactiva Multi |
| H-B2 frontera (`kSigsB2`) | `destroyPending 0x5096F0`, `~SceneMgr 0x509640`; tripwires Seq `0x2AB5F0 0x2ABA50 0x2ABEB0 0x2AC310 0x2AC750`; HT2 `0x4291A0 0x4291D0 0x429200 0x429230 0x429260`; R21 `0x420C40 0x420C70 0x420CA0 0x420CD0 0x420D00` | se desactivan **todas** las etapas custom |
| V0 Custom Remix A/B (`kSigsV0`) | `0x1CD9A0 0x1CE200 0x1D2CC0 0x1CBCA0 0x1CD4E0 0x1CC420 0x3F70 0x1D3130 0x48B0 0x4A30 0x4A70 0x4890 0x4860 0x137050 0x1D39D0 0x1D38A0 0x3D60 0x2064A0`; `BL` en `0x206A54` → `0x2CC0` | sólo se desactivan las ranuras V0 (0,9,0)/(0,9,1) |
| Cosméticos (opcionales) | `ringTypeEntry 0x216530`, `GetMessage 0x4EFE80`, `cachedName 0x2BD0`, `stashName 0x206D00`, `prologueCtor 0x206DE0`, `mapInfo 0x1D0130`, `loadComplete 0x504720`, `layoutBake 0x4F40A0`, `mulColor 0x4F3480` | se omite sólo ese hook, con una línea de log |

**Comportamiento ante otro módulo** (`checkSigList`, `looksHooked`):
- Un sitio **propio** (hookSite) que ya empieza por `B` o `LDR literal` cuenta como discrepancia y desactiva el grupo
  correspondiente (fail-closed).
- Una función que sólo **llamamos** se acepta aunque esté enganchada ("calling it is fine").
- `0x216530` y `0x4EFE80` se omiten con la línea "already hooked by another module".
- Todas estas comprobaciones ven sólo a los módulos que se inicializaron **antes** que nosotros.

## 3. Orochi `dd58f3f` frente a este motor

| Orochi | Offset | ¿Coincide con nosotros? | Efecto |
|---|---|---|---|
| `initHook` (MountSdCard `"sdmc"`, `CreateDirectory sdmc:/Orochi`, log `sdmc:/Orochi/log.txt`) | `0x50CBA0` | no | Nuestro mount es `"ht3sd"`, sin choque de nombre. `sdmc:/Orochi/log.txt` cambia en cada arranque: va en `volatile-allowlist` |
| `mainLoopHook` (passthrough) | `0x509E10` | no | No es la función que contiene el call site `0x50A05C` de `destroyPending` (≈`0x509F20`) |
| `stageFactoryCreateHook` (log + `isRemix20 = id==107`) | `StageFactory::create` = `0x488940` (sym Sail) | no | Está por encima de nuestros ctor hooks, llama a `orig` y es compatible |
| `getTextHook` (llama a `orig` y devuelve el mismo puntero) | **`0x4EFE80`** | **sí, = `oGetMessage`** | Ver §3.1 |
| `remix20EntryHook` (chart propio del Remix 20) | `0x416220` | no | Remix 20 (stage 107) no es el anfitrión V0 (REMIX_21). Sin sesión, B2 = NoSession → `orig` |
| comentado: `getGraph*` | `0x1434E0 0x158A00 0x161D40 0x1A9920 0x1D8B60` **`0x216530`** `0x224790` | **`0x216530` = `oRingTypeEntry`** | Si la versión instalada lo activa, se pierde el fondo HT3 custom. No es funcional |
| comentado: `writeBranchLink` | `0x4169C0`, `0x416DF4` | no | — |

### 3.1 Solapamiento en `0x4EFE80` (GetMessage)

- **Orden presunto** (§5): `subsdk1` → `subsdk4` → `subsdk5`.
  - Orochi instala primero, así que vemos `B` en `0x4EFE80` y **omitimos el hook de títulos**.
  - Efecto: sin títulos HT3 custom en los textos que pasan por GetMessage. No es funcional. El título Multi sigue
    por `cachedName 0x2BD0`.
- **Orden inverso:** Orochi engancharía sobre nuestro trampolín. Hakkun reubica un `B` como última instrucción, así
  que el encadenado es correcto y cada uno llama a `orig` una vez.
- **Recomendación** (no bloqueante, para Codex/GE-154): como el hook de Orochi `dd58f3f` es un passthrough,
  podríamos encadenar en vez de omitir si el destino del `B` cae dentro del rango de `subsdk1`.
  - Hoy se prefiere fail-closed.
  - Decidirlo tras leer la versión real.

### 3.2 Riesgos no cubiertos por el análisis estático

- La versión de Orochi en la consola puede no ser `dd58f3f`. En ese caso hay que releer sus `installAtMainOffset` /
  `installAtSym` y escrituras `writeBranch*`.
- Orochi usa `std::string` en GetMessage, con asignación en cada llamada. Es inocuo para nosotros.

## 4. HoopDX (`subsdk5`)

- No hay fuente pública. **Sus hooks son desconocidos.**
- Indicio débil: `sigs.hpp` se generó a partir de 10 imágenes de `main` con HoopDX en las que las regiones de
  nuestras firmas eran idénticas al original. No sabemos si se tomaron antes o después de su `hkMain`.
- Por su nombre (Hoop/Ring) hay que vigilar especialmente:
  - HT2 `0x428D70/0x428EF0/0x4290F0`;
  - `ringTypeEntry 0x216530`;
  - `hoop 0x217960` (lo llamamos);
  - las escenas Ring.
- Presumiblemente se inicializa **después** de nosotros (`subsdk5`). Nuestras comprobaciones no ven sus hooks: si
  engancha un sitio nuestro, envuelve nuestro trampolín.
  - Hakkun lo soporta (el `B` es la última instrucción reubicada).
  - Funcionalmente, puede alterar el comportamiento del HT2 nativo o del ctor custom.
- **Acción:** derivar sus sitios de forma local y de solo lectura desde su `subsdk5` (§6.4) antes de la fase 2.

## 5. Orden de carga

- **Presunción, no acreditada:** rtld inicializa los módulos en orden de índice de slot (`subsdk1` → `subsdk4` →
  `subsdk5`).
- Evidencia que lo confirmaría en la fase 2: nuestras líneas "already hooked by another module" en `0x4EFE80`
  (Orochi antes) y la ausencia de ellas en sitios de HoopDX.
- Sin esa evidencia no se afirma ningún orden.

## 6. Interacción con la IPS legada y con el `subsdk4` anterior

1. **IPS GrooveHT3 v0.3.x.**
   - Escribe datos de la rejilla `0xAE07B8` en world 1 / col 9 (filas 0–4: `(1,41) (1,41) (1,77) (1,78) (1,67)`).
     No conocemos parches de código.
   - Efectos que contaminan el mapa inverso `0x1CD4E0`: `rev(1,41)=(1,9,1)` y `rev(1,67)=(1,9,4)`. A través de
     `0x1CD490`, el mundo del Remix 8 pasa de 0 a 1 (GE-152 `inverse-map-fix.md`).
   - Nuestras ranuras V0 son world 0 / col 9 (`(0,9,0)`, `(0,9,1)`), sin solape de celdas. Pero `reverse 0x1CD4E0`
     es un hook V0 nuestro: la sesión custom y el progreso visible del Remix 8 conviven con esa contaminación.
   - **No se retira la IPS durante la prueba.** La fase 0 registra el estado visible con ella, y la fase 2 debe
     coincidir.
   - `tools/compat_inventory.py` comprueba en la copia del PC que ningún registro IPS cae sobre los sitios de §2.
2. **`subsdk4` anterior (v0.5).**
   - Mientras está instalado el nuestro, su funcionalidad (HT3/Double Hell/Multi anteriores) no está.
   - Sus archivos de `sd:/groove/` (HT3, Multi, saves) **no** se tocan. Nuestro motor los lee como el v0.5 si
     comparten formato. Ese punto está por verificar en la fase 2 como "contenido propio funciona igual".

## 7. Checklist de solo lectura en la consola (a ejecutar sólo con autorización; nada se escribe)

Todo se copia al PC y se analiza allí. Nada se sube al repo ni se publica salvo rutas, tamaños, hashes y offsets.

1. Listado y SHA-256 de `atmosphere/contents/0100D9F01D474000/exefs/*` y `romfs/**` (protocolo I1).
2. Orochi:
   - hash de `subsdk1`;
   - fecha y primera línea de `sdmc:/Orochi/log.txt`;
   - si el propietario conserva el ZIP o release, su versión o commit;
   - comparar con `dd58f3f`.
3. `subsdk4` actual:
   - hash;
   - cadena de versión (`Groove Engine HT3 subsdk4 v…`, buscada en local con `strings`);
   - respaldo doble.
4. HoopDX `subsdk5`:
   - hash;
   - en local: descomprimir el NSO, desensamblar y anotar los offsets que pasan a `installAtMainOffset` /
     `writeBranch*`, más los símbolos Sail que importa (`installAtSym`);
   - contrastar con §2;
   - publicar **sólo** la lista de offsets.
5. `subsdk6` u otros slots: el mismo tratamiento.
6. `atmosphere/exefs_patches/**`: carpetas, nombres (build ID objetivo) y registros IPS, con
   `tools/compat_inventory.py <copia-SD>`.
7. `sd:/groove/**` completo (protocolo I3) y packages instalados (I6).
8. `atmosphere/crash_reports` y `fatal_reports` existentes, para no confundirlos con los nuevos.

## 8. Conclusión provisional

- Con Orochi `dd58f3f` sólo hay dos solapes:
  - `0x4EFE80`, activo y cosmético: se omite nuestro hook de títulos;
  - `0x216530`, comentado en Orochi y cosmético.
- No hay conflicto con H-B2, V0 ni HT2/R21.
- HoopDX es la incógnita principal: hace falta §7.4 antes de la fase 2.
- La IPS legada no impide V0, pero contamina el mapa inverso (ya documentado).
- El `subsdk4` del propietario se sustituye temporalmente y se restaura byte a byte.
