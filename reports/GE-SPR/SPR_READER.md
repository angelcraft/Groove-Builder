# GE-SPR — lector y reproductor SPR original (main 03FF4A3B)

Investigación dirigida del lector/reproductor SPR del `main` oficial, con
énfasis en el clip nombrado **Jump** de Hoop Trundling (`graph/scene/ring/type_00/main.spr`).
No se modifica `engine/`, `editor/` ni las ramas de Codex o Gemini. No se
incluyen ejecutables, dumps, cabeceras SDK ni recursos del juego.

Imagen plana del harness: 20 971 520 bytes, SHA-256
`87e4650afe8ec3c35c462a6ef3d20f3f818808c788815b6c456cc48853a5f722`.
Es el flatten naive (segmentos LZ4 en sus offsets, BSS y huecos a cero,
sin relocalizar) del NSO retail `494c35e7…` (10 193 918 bytes). Un hash
anterior, `6b2f77bf…c5`, era el flatten de un NSO distinto (`30d5f1ce…`,
8 620 384 bytes) con `.rodata`/`.data` idénticos y un `.text` que solo
difiere en `0x429910–0x42B226` y en una cueva `0xA66BF0–0xA66DD0`. El
código del lector SPR (`0x4F2000–0x502000`) es idéntico en ambas
imágenes. La receta reproducible está en
[CODEX_VISUAL_HANDOFF.md](CODEX_VISUAL_HANDOFF.md).

## 1. Cómo se carga un SPR

| Dirección | Papel |
|-----------|--------|
| `0x4F3C20` | `loadSPR(layout, path, flags, opt)`. Compone `%s.spr` y `%s.tex`, lee ambos, guarda el SPR en `layout+8` y el tamaño/flags en `layout+0x10`. |
| `0x500760` | Relocaliza in situ los 27 punteros del directorio (`base + offset`). Idempotente: si el bit 0 de la palabra 0 ya está a 1, vuelve. |
| `0x4F40A0` | “Bake”: reserva objetos de 0x30 bytes a partir de `*(spr+0x30)` y `spr+0x80`. No hace falta para volcar la estructura ni el clip Jump. |
| `0x504720` | Callback del cargador asíncrono; termina llamando a `0x4F3C20` con el objeto layout. |
| `0x505DF0` | Carga genérica por ruta (cientos de sitios). El ctor de SceneRing (`0x2165F0`) la usa para `graph/scene/ring/type_00/main`, referenciado en `0x432058`. |
| `0xA65FB0` | PLT de `strcmp`, usado por la búsqueda de nombres. El harness la sustituye; no se ejecuta código importado. |

Tras la relocalización, el SPR en memoria es el propio fichero con los
`u64` de `0x38` convertidos en punteros absolutos. Paleta (notas previas):
`colors = *(u8**)(spr + 0x70)` = `ptrs[7]`, `n = *(u32*)(spr + 0x20)` = `header[8]`.

## 2. Cabecera y directorio

```
0x00        u32     flags (bit 0 = ya relocalizado; en fichero vale 0)
0x04–0x37   13×u32  conteos (ver tabla)
0x38–0x10F  27×u64  desplazamientos de fichero (relocate suma la base a los 27)
0x110       inicio habitual de la primera tabla
```

Los 27 valores no son 14 pares inicio/fin. Son 27 desplazamientos. Algunas
tablas viven en el hueco entre dos punteros consecutivos (sprites de 60
bytes entre `ptrs[1]` y `ptrs[2]`; enlaces de 12 bytes en `ptrs[5]`). El
inspector del editor que trata el directorio como 14 rangos `(inicio, fin)`
acierta en varios tamaños por coincidencia, pero el lector original relocaliza
los 27 y indexa por el puntero de cada tabla.

| `header[i]` | Conteo en RING `type_00/main` | Tabla | Stride | Puntero | Accesor |
|-------------|-------------------------------|-------|--------|---------|---------|
| 1 | 61 | rectángulos de atlas | 16 | `ptrs[0]` (`spr+0x38`) | — |
| 2 | 282 | sprites / partes | 60 | `ptrs[1]` (`spr+0x40`) | — |
| 3 | 144 | grupos `(start, count)` → sprites | 8 | `ptrs[2]` (`spr+0x48`) | `0x4F2B10` |
| 4 | 281 | keyframes | 36 | `ptrs[3]` (`spr+0x50`) | `0x4F2B40` |
| 5 | 258 | registros de 20 bytes (hijos / spawn) | 20 | `ptrs[4]` (`spr+0x58`) | `0x4F2B70` / `0x4F3DE0` |
| 6 | 82 | enlaces nombre → canal | 12 | `ptrs[5]` (`spr+0x60`) | — |
| 7 | 162 | canales / clips | 112 | `ptrs[6]` (`spr+0x68`) | `0x4F2BA0` |
| 11 | 28 | nombres de animación (tabla 3) | u16 + pool | dir `ptrs[21]` (`spr+0xE0`), pool `ptrs[22]` (`spr+0xE8`) | `0x4F3340` |

`0x4F37E0(src, table_id, index, dest)` traduce un índice de nombre entre dos
SPR. `table_id == 3` es la tabla de clips (`Jump`, `FlyStart`, …). `table_id`
0, 1 y 2 son otras piscinas de nombres (paneles, etc.).

## 3. Grafo nombre → canal → keyframe → grupo → sprite → rectángulo

```
nombre "Jump"
  → directorio u16 + pool (tabla 3)          0x4F3340
  → enlaces 12 B  (name_index, channel_index, flags)
  → canal 112 B
        word0,1 = (kf0_start, kf0_count)     → keyframes 36 B
        word2,3 = (rec20_start, rec20_count) → tabla de 20 B (no es una 2ª pista de kf)
        word4   = duration (f32) = suma de las duraciones de los keyframes
        word5   = canal siguiente: -1 = one-shot, self = bucle, otro = cadena
        word23  = flags (Jump visible: 0x10)
        word26,27 = span opcional hacia los enlaces de 12 B (count 0 en los inicios de Jump)
  → keyframe 36 B
        word0 = group_index
        word1 = duration (f32), no un instante absoluto
        word2 = interp almacenado; el tick oficial no lo lee
        word4 = value (f32)
  → grupo 8 B  (sprite_start, sprite_count)
  → sprite 60 B
        word0 = rect_index
        f32[1], f32[2] = campos de transformada (en Jump suelen ser 1, 1)
        f32[3]         = rotación en radianes (el máximo global observado es 2π)
        f32[4], f32[5] = traslación X, Y (con signo)
        word9          = 1.0 en todas las muestras
  → rectángulo 16 B  (x, y, w, h)  o el centinela dummy
```

Los word0/word1 del canal **no** son un span directo a los sprites de 60
bytes. `0x4F3FD0` / `0x4F2B40` los tratan como índices de keyframes de 36
bytes (`header[4]`, `ptrs[3]`, stride `0x24`).

Los word2/word3 **tampoco** son una segunda pista de keyframes. `0x4FBC60`
y `0x4FBDC0` los recorren con `0x4F2B70` (stride 20, `ptrs[4]`). Cada
registro de 20 bytes es `{ref0, ref1, count, 0, mode}`.

`0x4F3DE0` (`resolve(obj, index, out_i32*)`) **no lee `ref0`**. Usa
`mode` y `ref1`:

- `mode 0`: escribe `*out = ref1` y devuelve el mismo objeto. `ref1 ==
  -1` significa «sin índice hijo».
- `mode 1`: `ref1` indexa la tabla de u32 en `spr+0x78` y la de
  desplazamientos s16 en `spr+0xd0`; localiza un objeto en la tabla
  runtime `obj+0x20` y, con `strcmp` (PLT `0xA65FB0`), un hueco cuyo
  nombre en `spr+0xd8` coincide. Ese índice queda en `*out`.
- `mode 2`: `ref1` indexa objetos horneados de 0x30 bytes en
  `obj+0x130`; devuelve `*(entry+0x28)+0x1C8` y pone `*out = 0`.
- Cualquier otro `mode` devuelve nulo y `*out = -1`.

`ref0` lo interpretan los caminantes. En `0x4FBDC0`, `ldp` carga
`(ref0, ref1)`:

- Si ambos son negativos, se ignora el registro.
- Si `ref0 >= 0` y `ref1 < 0` (el caso de Jump
  `rec20[146] = (20, -1, 1, 0, 0)`), busca en la lista de hijos del
  objeto (`+0xA8`) un nodo cuyo identificador sea **`ref0`**. Ahí `ref0`
  es un **id local de nodo/grupo**, coherente con el grupo 20 de las
  keys dummy del canal 70.
- Si `ref1 >= 0`, va a `0x4F3DE0` (resolución cruzada por `ref1` y
  `mode`).

`0x4FBC60` solo usa el signo de `ref0`/`ref1` para decidir si resolver,
y acumula `count` como recuento de instancias. En RING, 251 de 258
registros tienen `mode = 0`, 5 tienen `mode = 1` y 2 tienen `mode = 2`.
El `count` es 1 en 253 de 258.

El word5 **no** es un índice de esa tabla. En `0x4FAE30`, cuando se
agotan las duraciones del canal, `word5` es el canal al que saltar:
`-1` detiene (one-shot), el propio índice recicla (bucle), cualquier
otro índice válido encadena. En esta muestra: 17 one-shot, 114 bucles,
31 cadenas; los 162 valores están en rango. `flag_word23` no decide el
bucle: hay bucles y one-shots con el mismo `0x10`.

## 4. X negativa: dos fenómenos distintos

1. **Rectángulo centinela.** En esta muestra hay 37 rectángulos con X
   negativa. Los 37 son exactamente `(-43, 6, 37, 37)` =
   `(0xFFFFFFD5, 6, 0x25, 0x25)`, el mismo dummy que ya se había visto en
   `bg.spr` vacío. Ninguno es un recorte de atlas. 35+ aparecen referenciados
   (pistas de Jump usan grupos que apuntan a estos dummies). No hay que
   descartarlos como “sprites inválidos”; son un tipo de registro. Los 24
   rectángulos con X ≥ 0 sí son recortes de atlas.

2. **Traslación X del sprite.** El campo `f32` de offset 16 del registro de
   60 bytes es una traslación con signo. En el pose visible de Jump hay
   valores como `-2.05` y `-69.50`. Eso no es un centinela.

## 5. Jump en Hoop Trundling (`type_00/main.spr`)

Resultados nativos (Unicorn, funciones originales):

- `0x500760` relocalizó los 27 punteros de forma exacta.
- `0x4F3340` resolvió `"Jump"` al ordinal **0**.
- `0x4F2BA0` devolvió los canales 70 y 83 en la dirección esperada.
- `0x4F2B40` devolvió el keyframe 93 en la dirección esperada.

Hay **dos presentaciones oficiales** con el nombre `Jump` (y los enlaces
52 y 53 arrancan el mismo canal):

| Enlace | Canal inicial | Cadena (word5) | Qué dibuja |
|--------|---------------|----------------|------------|
| 18 (también lo usa Touch en el enlace 19) | 70, dur 12, flags `0x10` | 70 → 69 (bucle) | Solo rectángulos dummy. kf 93–95: duraciones **6, 6, 0** (suma 12), grupos 20, 77, 20, interp almacenado 2, 1, −1, `value` 1.0 / 0.0 / 0.0. El canal 69 dura 1 y se recicla con el grupo 20. `rec20[146] = (20, -1, 1, 0, 0)`. |
| 52 y 53 (duplicados) | 83, dur 12, flags `0x10` | 83 → 81 → 82 (bucle) | **Pose visible.** |

El **pose visible** (canal 83, un solo key, duración 12, interp −1) es el
grupo 55: cuatro partes (rects 47, 38, 37, 46) con escala `(1, 1)`,
rotaciones ~0.15 / 0.07 / 0.07 / −0.23 rad y traslaciones `(76.40,
42.26)`, `(22.78, 180.31)`, `(−2.05, 191.00)`, `(−69.50, 38.31)`. Es un
compuesto, no una tira de fotogramas. Al terminar los 12, encadena al
canal 81 (duración 8, grupos 53, 54, 53; 5 sprites, se añade el rect 49)
y luego al 82 (duración 18, 8 keys que recorren los grupos 52…54 y se
recicla). Vectores hold/step en `JUMP_SANITIZED.json`
(`playback_hold_step`).

La interpretación anterior de «kf1 = grupo 55 en el canal 70» era
incorrecta: word2/3 = `(146, 1)` es el span de `rec20`, no un keyframe.

**Idle** no figura en la tabla 3 de esta muestra (28 nombres: Jump, Hit,
Touch, Reset, Pa–Po, FlyStart/End/Pass, Burst, SetupFly, ScreenIn/Out,
MaskStep/Open, ZoomIn/Out, BgStep, BgTutorial, NightMode, BlackMode,
SleepMode, CastMask, Remix8, Remix16).

**Unidades de tiempo y reloj de SceneRing.** El campo `f32` del
keyframe es una **duración**. `0x4FAE30` hace `clock += dt`, compara con
esa duración, resta el exceso y avanza de key (hold/step). En los 162
canales la suma de duraciones de keys coincide con `channel.duration`.
Las 281 duraciones de key y las 162 de canal son enteras (0, 1, 5, 6,
8, 12, …, 60, 120, …, 641).

La entrada pública del tick es el thunk `0x4FA740` (`s1 = s0`, `w3 =
0`, salta a `0x4FA750`). `0x4FA750` puede escalar ese `dt` con los
factores del objeto (`+0xD0`, `+0xCC`), un objeto opcional en `+0x230`
y un vfunc en `vtable+0x10`; si no hay factores, deja el `dt` entrante.
No hay constante 60 ni `1/60` en `0x4FA750` / `0x4FAE30`. `0x4FAA00`
usa `0.1f` solo como épsilon para sincronizar relojes hijos.

En el paso de escena que usa RING, el `dt` que llega al gestor SPR
**está fijado a `1.0f`**, no es un delta medido:

- `0x132DB0` (paso de escena; se invoca desde `0x132358` cuando el
  estado del escenario es 1) llama a `0x131F50`.
- `0x131F50` hace `fmov s0, #1.0` y llama a `0x4F6790` sobre el gestor
  embebido en `scene+0xF28`.
- `0x4F6790` recorre la lista (`+0x30` / `+0x98`) y pasa ese mismo
  `s0` a `0x4FA740`.

El mismo `0x132DB0` usa `1.0f` en otros vfunc (`0x132E8C`, `0x132F50`).
La resta de marcas `0x50AA10` que aparece ahí se clampa a 0–100 y se
entrega a `0x5167A0`; no alimenta el `dt` del SPR. Por tanto, **cada
invocación del paso de escena avanza el reloj SPR en una unidad de
duración**. Si ese paso corre una vez por fotograma de pantalla, las
duraciones enteras del fichero son recuentos de fotograma. El
reproductor en sí no convierte a 60 Hz; la unidad es la del `dt` del
llamador, y el llamador de SceneRing elige `1.0`.

**Bucle frente a one-shot.** Lo decide `word5` del canal, no
`flag_word23`. Los flags `+0x85` / `+0x86` del objeto runtime pueden
inhibir el tick, y `+0x340` / `+0x344` pueden anular un salto, pero la
política de fichero ya está en el canal. La pose visible de Jump no
buclea el grupo 55: es un one-shot de 12 que encadena a un ciclo de 18.

**Interp 1 y 2.** El tick oficial (`0x4FAE30` / `0x4FB2C0`) **no carga**
el campo `+8`. Los 13 sitios que llaman a `0x4F2B40` leen duración
(`+4`) o el par `+0x18`/`+0x1c` (animación hija), nunca el enum. En
esta muestra el enum vale −1 (221), 0 (21), 1 (11), 2 (25) o 3 (3). La
cadena visible 83→81→82 usa solo −1, coherente con hold/step. Los
valores 1 y 2 aparecen en el canal dummy 70, no en la pose de 4
sprites. El objeto de `0x4F8EC0` interpola posición 2D con cuadrática
(`p + v t + ½ a t²` si `+0x9c == 0`) o `powf` (PLT `0xA65DC0`) si no;
es un tween de runtime distinto, no el enum del keyframe. El sampler
del anfitrión replica hold/step y **no inventa easing**.

**Segunda variante.** En este box solo está `type_00/main.spr` (notas
previas: lo comparten type 0 y type 2). `type_01` tiene únicamente
`bg.spr` (fondo; conteos distintos; no hay Jump). No hay un segundo
SPR oficial de personaje RING para comparar. El harness acepta
cualquier SPR legal por `--spr`.

El detalle numérico (sin bytes de recurso) está en
[JUMP_SANITIZED.json](JUMP_SANITIZED.json).

## 6. Grafo de llamadas (reproducción)

```
SceneRing / actor
  0x132358 (estado 1) → 0x132DB0  paso de escena (dt = 1.0f)
    → 0x131F50  (s0 = 1.0f)  gestor SPR en scene+0xF28
      → 0x4F6790  recorre objetos
        → 0x4FA740 thunk → 0x4FA750 tick
  0x139140  (w2 = id de animación de escena, no el stride 0x70)
    → 0x1309A0 / 0x1392C0  (objeto +0x29D8)
0x4F7FB0  play por nombre/índice
    → 0x4F37E0  (tabla 3)  → 0x4F3D90  (span 12 B del canal, count 0 en Jump)
    → 0x4F9860
0x4FA750  tick / evaluate
    → 0x4F8EC0  avanza el reloj local
    → 0x4FAE30 / 0x4FB2C0  adelante / atrás
         → 0x4F2BA0 canal, 0x4F2B40 keyframe, 0x4F92C0 / 0x4F8EB0
```

`0x139140` aparece en la revisión de compatibilidad (Orochi/HoopDX) con
argumento `w2 = 0x70` en un sitio de RING; ahí 0x70 es un **identificador
de animación de escena**, no el stride de 112 bytes. Los “registros 112 y
60” de GE-154 son los strides de canal y sprite, confirmados por
`mov wN, #0x70` / `#0x3c` en `0x4F2BA0` y `0x4F3F30`.

## 7. Pruebas

- Fixture sintético (sin recursos del juego): `python3 tests/emulation/test_spr_harness.py`
  — 8 casos de anfitrión, siempre.
- Con imagen plana: `GE_MAIN_IMG=/private/main.img python3 tests/emulation/test_spr_harness.py`
  — además relocaliza, `find_anim("Jump") == 0` y comprueba punteros de
  canal/keyframe contra las funciones originales. En esta sesión: **9/9**.
- Muestra legal de RING: relocate, `find_anim`, `get_channel` y
  `get_keyframe` coinciden con el parse de anfitrión.

## 8. Cerrado en esta pasada / sigue abierto

Cerrado:

- El campo `f32` del keyframe es duración; el tick es hold/step
  (`0x4FAE30`).
- `word5` del canal es el canal siguiente (one-shot / bucle / cadena).
- `word2/3` es el span de la tabla de 20 bytes; `0x4F3DE0` interpreta
  `mode`. La atribución previa de `word5` a `rec20` era errónea.
- Las dos presentaciones de Jump (dummy 70→69 y pose visible 83→81→82).
- El tick oficial no lee `interp`. No se afirma easing para 1 y 2.
- El reproductor no convierte a 60 Hz; la unidad es la de `dt`.

Cerrado además en esta pasada:

- Identidad del `main.img` del harness: flatten del NSO retail
  `494c35e7` = `87e4650a…`. El pin anterior `6b2f77bf…` era flatten de
  `30d5f1ce`.
- `ref0` / `ref1` / `mode` de la tabla de 20 bytes, verificados en
  `0x4F3DE0` y `0x4FBDC0` (en Jump, `ref0 = 20` es el id local del
  grupo/nodo 20; `ref1 = -1` no hay resolución cruzada).
- El `dt` que el paso de escena de RING entrega a `0x4FA750` es
  `1.0f` por invocación (`0x131F50`).

Abierto:

- Si algún otro camino (horneado, curva de `value`, objeto `0x4F8EC0`)
  llega a usar el enum `interp` 0/1/2/3.
- Campos restantes del sprite de 60 bytes (`w6`, `w8`, `w10`…).
- Si el paso `0x132DB0` corre exactamente una vez por fotograma de
  pantalla (las duraciones enteras lo sugieren, pero no se ha medido el
  vsync).
- Comparar Jump en una segunda variante oficial cuando el propietario la
  tenga.

## Transform chain, pivots and SceneRing frequency (t183u)

- Matrix: 0x34 bytes, 12 f32 column-major 4x3 (col3 = translation) plus an identity flag at +0x30.
- `0x4F1470(A=x0, B=x1, out=x8)` returns B·A (A applied first). Checked natively: mul(T(10,0), R(90°)) sends the origin to (0,10).
- Part TRS `0x4F4950` is T·R·S: `[c·sx, s·sx, 0, −s·sy, c·sy, 0, 0,0,1, tx, ty, 0]`; all-identity inputs fall back to `0x4F1320`. Host `part_matrix()` is cross-checked natively in `test_native_part_matrix_matches_host`.
- Pivot (`0x4F86A0`): the centre of the atlas rect (half-extents); (tx, ty) places that centre. Inverse: subtract t, rotate −rot, divide by s.
- World composition (`0x4F6EE0`): root mgr+0x2878, then slots/local with mixed operand order (see t186u). Operand order is not a uniform left-fold.
- Frequency: dt is a fixed 1.0 per step. Present `0x511130` → `0xA62910` with interval `1 & ~(flags>>2)` (normally 1 = vsync); the window builder also sets interval 1 (`0xA64F10`). There is no 60/1/60 constant and no accumulator, so it runs one step per presented frame and slows down rather than skipping frames. The virtual-dispatch link from the main loop was not fully traced.

## Jump composition (t184u)

Full per-key traces (sanitized, no pixels) are in `JUMP_SANITIZED.json` → `jump_composition`. Host helpers: `mul_matrix`, `compose_world`, `world_quad`, `uv_atlas`. Native cross-check: `test_native_mul_and_world_quads_match_host`.

- **Actors.** Three links named Jump, all flags 0: 18 starts the dummy property chain 70→69 (loop); 52 and 53 both start the visible pose chain 83→81→82 (loop). They are not treated as duplicates until their real RING actors are identified. Body and limbs are not on separate channels; they coexist in the same group.
- **Visible sequence.** 83 (12, group 55, 4 layers) → 81 (8, groups 53/54/53, 5 layers) → 82 (18, eight keys over groups 52–54, then loop). Group 55 already includes the body. File/catalog order is 0=rect 47 (113×80), 1=rect 38 (186×111), 2=rect 37 (278×298 body), 3=rect 46 (74×84). Official submit order inside a group is last-to-first (t186u): 46, 37, 38, 47. Groups 51–54 add rect 49 last in the file list (117×117 at the origin, scale 2.7707×0.3609, w6=1, w8=100 — likely a shadow with alpha 100/255). A blank body is not a missing part in group 55.
- **Draw order.** Catalog layers stay in group file order (index 0 first). Official submit (t186u, `0x5001C0`) walks count−1..0 and calls `0x4FE5F0` → `0x4F5440` after each sprite's children. For group 55 that is 46, 37, 38, 47. If later submits overpaint, mid rect 38 is in front of body 37 (the opposite of file-order first=back).
- **World chain.** Under identity root/parents/local-node (mgr+0x2878, obj+0x128/0x130/0x8/0x138/0x88), world = part T·R·S. Runtime parent pointers were not reconstructed (no live scene). Native 0x4F1470 / 0x4F4F40 match the host multiply and corner transforms, including the Jump pose values.
- **Quad.** Corners are ±(w/2, h/2) around the part origin (order BL, BR, TR, TL). No global Y flip of (tx, ty) or of those corners. Unrotated, the body edge of group 55 sits at ty−h/2 ≈ 42 and meets the limb centres.
- **UV.** Atlas (x, y, w, h) as stored (Y+ down) is passed to vfunc 0xA8 by `0x4F5320` / `0x4F5440` with no CPU V flip. Dummy rects (x+w < 0) are skipped. A secondary UV matrix at the runtime object (+0x288, setup at `0x4FF6C4`) adds translation (cx, −cy) of the atlas centre only — the only official Y negation found. Do not apply a global Y flip to world positions without further evidence.
- **Group 20 / link 18.** Dummy-only (not drawn). rec20 `(ref0=20, ref1=-1, mode 0)` looks up child node id 20 on `obj+0xA8`. At t=6..12 the dummy translation is (0, 150). That is a candidate parent hop, not proven without runtime parent pointers.
- **Channel 82 rec20.** `(ref0=38, ref1=96)` and `(36, 93)`, mode 0, ref1 ≥ 0: `0x4F3DE0` writes `*out = ref1` (ids 96 and 93). Additional children for the loop, not the body of the first pose.
- **Frequency limit (from 7283790379).** dt=1 and present interval=1 are confirmed by static analysis; a 1:1 step/present relationship and slowdown-under-load remain hypotheses until virtual dispatch is closed or measured.

## Hoop Trundling composition and runtime parents (t185u)

Sanitized catalog: `reports/GE-SPR/HOOP_SANITIZED.json`. Groups are stored once (world quads, UVs, T·R·S) and referenced by key. Identity parents: world = part T·R·S, same model as Jump. No textures.

### Actors (type_00/main.spr)

28 named clips, 82 links. `type_00/bg.spr` is empty of clips (one dummy rect). `type_01/bg.spr` has no named links (one unused sprite).

- **Jump:** link 18 = dummy 70→69 (also used by Touch link 19). Links 52 and 53 both start the visible 83→81→82 loop; their RING actors are not yet resolved, so they are not deduplicated.
- **Hit:** visible 84→81→82 (lands on the same 81→82 loop as Jump), plus tracks 102→96, 117→116, 119, 123.
- **Touch:** visible 85→81→82, plus 103→96, 120, 124, and the shared dummy 70→69.
- **Pa–Po:** two shared pose chains, 76→75 and 79→78, each with several duplicate start links (multiple actors), plus a 9x→96 track per letter.
- **FlyStart / FlyEnd / FlyPass / SetupFly / Burst:** hoop-flight clips. FlyEnd 90→87→81→82 also rejoins the landing loop.
- **Reset, ScreenIn/Out, MaskStep/Open, ZoomIn/Out, BgStep, BgTutorial, Night/Black/SleepMode, CastMask, Remix8/16:** camera, mask, background and mode tracks. Several are one-key / one-shot.

Catalog layers remain in group file order (index 0 first). Official intra-group submit is last-to-first (t186u). Dummy rects (x+w < 0) are skipped by `0x4F5320`. 74 groups used by the named clips are traced in the catalog.

### Runtime parents (static; no live Unicorn scene)

- **mgr+0x2878** is a transform *node* (same family as obj+8 / obj+0x88), not a parent-object pointer. Init `0x4F6128` → `0x4FE160`. World compose reads it at `0x4F7068` → `0x4FE2E0`. `0x12B35C` copies 16 bytes via `0x4F12F0` into mgr+0x2868 (color vec4, see t186u) and into the first 16 bytes of this node (scale+rot prefix). **Node identity proven; 0x2868 is not a view/projection matrix.**
- **obj+0x128 / +0x130 / +0x138** are a 3-slot pointer array; slot *i* is at `obj+0x128+i*8`. The SPR ctor `0x4F5D80` zeroes all three and inits the local nodes at +8 and +0x88. Setter `0x4F5F40(obj, index, ptr)` is the official store; the only `add + sxtw#3 + str #0x128` site is that setter itself, and its only `BL` caller is `0x23C444` (index 2 → scene+0x3BA4, naming `D3M_S_FRONT_S`, not identified as RING). Other store paths (inlined constant-index STR, function pointers) are not fully closed, so Hoop slot values must not be inferred as NULL only from the missing BL. `0x4F6EE0` uses a non-null slot as a raw 0x34 matrix with mixed operand order (t186u). **Layout and usage proven; Hoop slot values are not proven.**
- **obj+0xA8** is the head of a 0x38-byte child-node list: +0 id (matches rec20.ref0), +8 child object, +0x10/+0x18 links, +0x30 flags. `0x4FBDC0` looks up or inserts id=ref0 when rec20 is `(ref0≥0, ref1<0)`. `0x4FC220` registers a real child pointer and prepends the node (also linked from child+0xB0). Jump’s `(20,-1)` uses this id-20 lookup. **List mechanics proven; which Hoop object occupies id 20 at runtime is hypothesis.**
- A full scene was not built in the Unicorn harness from game init (SDK / vi / nvn surface). Parent conclusions are static.


## Native render pipeline, camera, depth and layers (t186u)

Scope from PR #10 comment 7286314928: static / emulation only; no new physical probe (phase-2 RAM-only is installed for stack measurement and was not modified). Sanitized notes also in `RENDER_SANITIZED.json`. Host helper `compose_world_slots` matches the official 0x4F6EE0 operand order. A minimal draw harness stubs renderer vfuncs 0x90/0x98/0xA0/0xA8 and records 0x4F5320 arguments (`test_native_draw_submit_records_atlas_rect`). 20/20 harness tests pass with the retail image; 15 pass and 5 skip without it.

### 0x4F6EE0 operand order (proven)

`0x4F4FE0(out, A, B)` writes B·A, same as `0x4F1470`. Official walk:

1. `W := rebuild(mgr+0x2878)` via `0x4FE2E0`
2. if slot0 (obj+0x128): `W := slot0 · W` — slot0 applied *after* (`0x4F4FE0(out=W, A=W, B=slot0)`)
3. if slot1 (obj+0x130): `W := W · slot1` — slot1 applied *first* (`A=slot1, B=W`)
4. `W := W · rebuild(obj+8)` — local node first
5. if slot2 (obj+0x138): `W := W · slot2` — slot2 applied first
6. `W := rebuild(obj+0x88) · W` — +0x88 applied after

A uniform left-fold matches slot0 and +0x88 only. Non-identity rotation on slot0 vs slot1 moves the origin to (0,10) vs (10,0) respectively; host and native `0x4F1470` agree (`test_slot_operand_order_differs`, `test_native_slot_order_matches_host`). At the `0x23C444` site, `0x4F17A0` builds a raw 0x34 translation matrix, so those slot pointers are matrices, not objects.

### Color vs camera (proven / open)

- **mgr+0x2858 and mgr+0x2868 are vec4 color/modulate blocks, not view or projection matrices.** Init `0x4F12C0`. `0x4F12F0` copies 16 bytes. `0x4F22D0(out, A, B)` writes a lerp/modulate of A by B; `0x4F24E0` further combines with obj+0xE0 (ctor (1,1,1,1)) and obj+0xF0 (ctor (0,0,0,0)). Flag obj+0x124 bit0, if set, skips the manager colors and uses the object vecs only.
- RING draw `0x1322E0` copies a vec4 into **obj+0xE0** via `0x4F5EA0` (not a camera write), then calls `0x4F71A0` on scene+0xF28 (the SPR manager). **Proven.**
- **mgr+0x2878 remains the world-chain root transform node.** `0x12B35C` also copies 16 bytes onto its scale+rot prefix. A 2D/3D view-projection matrix for sprites was not found in this manager block; it is likely inside renderer vfunc 0xA8 or a separate camera object. **Open.**

### Draw path to vfunc 0xA8 (proven through the call; implementation open)

Frame drawer `0x4F71A0` (called from RING `0x1322E4` among others): two banks of up to 32 objects, stride 0x140. Visible if obj+0x114==1. Sort key is the float at obj+0x78; insertion uses links +0x98/+0xA0 (lower key first). The first bank walks that z-sorted list and calls `0x4FE400` → `0x500600` when obj+0x311 bit0 is clear; the second bank at mgr+0x158 has no that sorted walk. Blend/state words obj+0x118 / +0x11C / +0x120 (ctor 4, 4, 0x16) fall back to mgr+0x28D0 / +0x28D4 / +0x28D8 when they equal those sentinels. `0x4FE350` installs a per-object draw-context vtable at `0xD56918`.

Actor path: `0x500600` → `0x4FFF30` / `0x4FFD20` (child list at +0xA8, forward via +0x18) → `0x5000D0` sprite walk → context vfunc +0x20 = `0x4FE5F0` → `0x4F5440` (lerp) / `0x4F5320` (no-lerp).

`0x4F5320` uses singleton getter `0x4F5C40` (global `0x10D6968`, renderer at [ptr+8]) and calls renderer vfuncs 0x90, 0x98, 0xA0 with three pointers (per-sprite record +0xF4, +0x168, +0x178 from the 0x4FE5F0 site), then **vfunc 0xA8** with texture id (holder+0x10), three mapped state words, a side pointer, and atlas **x, y, w, h as floats** (`ldp` + `scvtf` of the stored ints, no CPU V flip). Dummy rects (x+w < 0) return before the vfuncs. The Unicorn stub harness records exactly that on a synthetic rect (10,10,20,20) and skips the dummy sentinel.

The 0xA8 implementation, shader, uniforms, vertex winding, and NVN bind/draw are not in the SPR module. NVN symbols (`nvnBlendStateSetBlendFunc`, `nvnDepthStencilStateSetDepthTestEnable`, `nvnCommandBufferDrawArrays` / `DrawElements`) exist in the binary but are not called directly from `0x4F5320` / `0x4F5440` / `0x4FE5F0`. **Hypothesis:** they live behind the renderer vtable.

Mapped state tables at `0xAE87D4` / `0xAE87E8` / `0xAE87F4` and a byte table at `0xAE8850` are used by `0x5006E0` / `0x500700` / `0x500720` / `0x500740` from `0x4FF534` (sprite property bytes → words stored at the draw record +0x188/+0x18C/+0x190, then passed to 0xA8). Semantic mapping to NVN blend/depth enums is not proven.

### Intra-group painter order (proven submit order; overpaint hypothesis)

`0x5001C0` starts at sprite count−1 and decrements (stride 0x3C). After children and a mask test, it calls vfunc +0x20 (`0x4FE5F0`) which immediately submits via `0x4F5440`. File/catalog order for group 55 is 47, 38, 37, 46; **official submit order is 46, 37, 38, 47**. If later submits overpaint (no GPU depth test found on this path), mid rect 38 is in front of body 37. That is the leading explanation for Visual seeing rect37 intact and rect38 occluded under file-order first=back. Visual should adopt last-to-first as the official submit order; do not treat file order as official painter order.

GPU depth test vs painter-only at the NVN/shader level is still **open**. Object-level sort by +0x78 across the 32-object bank is **proven**. Child walks in `0x4FFD20` also *filter* on +0x78 versus 0 (not a reorder of sprites inside a group).

### Camera tracks (property clips; hook open)

Reset, ZoomIn/Out and ScreenIn/Out in type_00/main.spr are **dummy-only** (not drawn by `0x4F5320`). Sanitized TRS:

- Reset: channel 122, 1 key, group 24, duration 1, identity dummy.
- ZoomIn: channel 6, groups 3→4, durations 250 then 1. Group 3 is identity dummies; group 4 has a dummy at scale **2.1282**, translation **(1120, 230)**.
- ZoomOut: channel 7, groups 4→3, durations 68 then 1 (the reverse).
- ScreenOut: channel 67, group 71, dummy at **(1500, −2000)**.
- ScreenIn: channels 68→66, groups 71 then 70 (to the origin), durations 300 then 1.

These are consistent with camera/view property tracks, but the hook that would copy them into mgr+0x2878 or a projection matrix was not found. MaskStep/Open and CastMask have real (drawn) layers; BgStep/BgTutorial have real background layers; `type_00/bg.spr` is empty of named clips, so backgrounds live in main.spr.

### Layer composition (partial)

Two 32-object banks in `0x4F71A0` (mgr+0x38 z-sorted, mgr+0x158 unsorted) are the official cross-object passes. Mapping of those banks to named clips (bg vs main, masks vs characters) is not closed. Masks are ordinary drawn SPR groups, not a separate hardware mask path found here.

### Links 52 and 53

Both start channel 83. They may be two placed actors. Not deduplicated.

### What was not done

No new physical probe and no change to the installed phase-2 RAM-only probe. If a runtime capture is later needed (live parent slots, 0xA8 shader/uniforms, view-projection, depth test), propose a separate protocol after restoration, with authorization.
