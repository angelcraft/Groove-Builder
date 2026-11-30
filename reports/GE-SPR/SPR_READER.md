# GE-SPR — lector y reproductor SPR original (main 03FF4A3B)

Investigación dirigida del lector/reproductor SPR del `main` oficial, con
énfasis en el clip nombrado **Jump** de Hoop Trundling (`graph/scene/ring/type_00/main.spr`).
No se modifica `engine/`, `editor/` ni las ramas de Codex o Gemini. No se
incluyen ejecutables, dumps, cabeceras SDK ni recursos del juego.

Imagen plana usada en este entorno: 20 971 520 bytes, SHA-256
`6b2f77bfb3111ebb58b5554254a8a5564384db2f91e081b1bc498191cbd734c5`.
Esa ruta `/workspace` no es accesible desde el workspace de Codex Visual.
El comando reproducible para generarla desde la copia legal del propietario
está en [CODEX_VISUAL_HANDOFF.md](CODEX_VISUAL_HANDOFF.md).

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
los recorre con `0x4F2B70` (stride 20, `ptrs[4]`). Cada registro de 20
bytes es `{ref0, ref1, count, 0, mode}` y `0x4F3DE0` interpreta `mode`:
0 = índice directo (`ref1 == -1` → ninguno), 1 = tabla de nombres en
`spr+0x78`, 2 = objeto horneado de 0x30 bytes. En RING, 251 de 258
registros tienen `mode = 0`, 5 tienen `mode = 1` y 2 tienen `mode = 2`.
El `count` es 1 en 253 de 258. El canal 70 de Jump apunta a
`rec20[146] = (20, -1, 1, 0, 0)`.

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

**Unidades de tiempo.** El campo `f32` del keyframe es una **duración**.
`0x4FAE30` hace `clock += dt`, compara con esa duración, resta el
exceso y avanza de key. En los 162 canales la suma de duraciones de
keys coincide con `channel.duration`. Las 281 duraciones de key y las
162 de canal son enteras (0, 1, 5, 6, 8, 12, …, 60, 120, …, 641). El
tick `0x4FA750` escala `dt` con los factores del objeto (`+0xD0`,
`+0xCC`) y se lo pasa tal cual a `0x4FAE30`. No hay constante 60 ni
`1/60` en esas funciones. `0x4FAA00` usa `0.1f` solo como épsilon para
sincronizar relojes hijos. Las magnitudes parecen recuentos de
fotograma, pero el reproductor es agnóstico: la unidad es la de `dt`
del llamador. **No se afirma un FPS.**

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

Abierto:

- Si algún otro camino (horneado, curva de `value`, objeto `0x4F8EC0`)
  llega a usar el enum `interp` 0/1/2/3.
- Significado concreto de `ref0` / `ref1` en cada `mode` de la tabla de
  20 bytes (en Jump, `(20, -1, 1, 0, 0)`).
- Campos restantes del sprite de 60 bytes (`w6`, `w8`, `w10`…).
- El `dt` exacto que SceneRing pasa a `0x4FA750` (¿1.0 por fotograma?).
- Comparar Jump en una segunda variante oficial cuando el propietario la
  tenga.
