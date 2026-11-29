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
| 5 | 258 | registros de 20 bytes (papel incompleto) | 20 | `ptrs[4]` (`spr+0x58`) | `0x4F2B70` |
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
        word2,3 = (kf1_start, kf1_count)     → segunda pista de keyframes
        word4   = duration (f32)
        word5   = índice en la tabla de 20 B
        word23  = flags (Jump: 0x10)
        word26,27 = span opcional hacia los enlaces de 12 B (en Jump el count es 0)
  → keyframe 36 B
        word0 = group_index
        word1 = time (f32)
        word2 = interp  (-1 = hold/step candidato; 1 y 2 sin easing acreditado)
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

El clip no está en una sola pista:

| Enlace | Canal | Duración | Pista kf0 | Pista kf1 |
|--------|-------|----------|-----------|-----------|
| 18, y 52/53 (el 83 está duplicado) | 70 | 12.0 | 3 keys en 93–95, tiempos **no** monótonos (6, 6, 0), grupos dummy | 1 key en t=6, grupo 55 (4 sprites reales) |
| | 83 | 12.0 | 1 key en t=12, el mismo grupo 55 | vacía |

El **pose visible** es el grupo 55: cuatro partes (rects 47, 38, 37, 46)
con escala candidata `(1, 1)`, rotaciones ~0.15 / 0.07 / 0.07 / −0.23 rad
y traslaciones `(76.40, 42.26)`, `(22.78, 180.31)`, `(−2.05, 191.00)`,
`(−69.50, 38.31)`. Es un compuesto de 4 teselas, no una secuencia de
fotogramas. La pista primaria del canal 70 apunta a dummies y parece una
pista de propiedad (interp 2 y 1 en t=6, hold en t=0), no el dibujo
principal.

**Idle** no figura en la tabla 3 de esta muestra (28 nombres: Jump, Hit,
Touch, Reset, Pa–Po, FlyStart/End/Pass, Burst, SetupFly, ScreenIn/Out,
MaskStep/Open, ZoomIn/Out, BgStep, BgTutorial, NightMode, BlackMode,
SleepMode, CastMask, Remix8, Remix16).

**Unidades de tiempo.** Duración y `time` son `f32`. En esta muestra las
duraciones de canal son enteros (0, 1, 5, 6, 8, 12, …, 60, 120, …, 641).
La presencia de 60 y 120 sugiere recuentos de fotograma a 60 Hz, pero **no
está acreditado**: el reproductor en `0x4FA750` / `0x4FAE30` multiplica
estas magnitudes por escalas del objeto runtime (`+0xD0`, `+0xCC`) y no se
ha localizado una conversión `1/60`. No se inventa un FPS. El interp `-1`
es un hold/step candidato; 1 y 2 se vuelcan sin afirmar easing.

**Bucle frente a one-shot.** El canal de Jump lleva `flag_word23 = 0x10`.
El bucle o el one-shot lo decide sobre todo el objeto runtime
(`0x4FA750`, flags en `+0x85` / `+0x86` / `+0x8c`), no un campo de fichero
que hayamos demostrado. No se afirma un modo de repetición.

**Segunda variante.** En este box solo está `type_00/main.spr` (notas
previas: lo comparten type 0 y type 2). No hay un segundo SPR oficial de
RING para comparar. El harness acepta cualquier SPR legal por `--spr`.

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
  — 7 casos de anfitrión, siempre.
- Con imagen plana: `GE_MAIN_IMG=/private/main.img python3 tests/emulation/test_spr_harness.py`
  — además relocaliza, `find_anim("Jump") == 0` y comprueba punteros de
  canal/keyframe contra las funciones originales. En esta sesión: **8/8**.
- Muestra legal de RING: relocate, `find_anim`, `get_channel` y
  `get_keyframe` coinciden con el parse de anfitrión.

## 8. Abierto

- Easing exacto de `interp` 1 y 2 (hace falta instrumentar `0x4F8EB0` /
  `0x4F92C0` con el objeto runtime, no solo el SPR).
- Papel de la tabla de 20 bytes (`word5` del canal; en Jump: `(18, 25, 1, 0, 0)`
  y `(27, 63, 1, 0, 0)`).
- Campos restantes del sprite de 60 bytes (`w6`, `w8`, `w10`…).
- Si el span kf0 de 3 keys no monótonas son tres pistas paralelas o una
  sola curva desordenada.
- Comparar Jump en una segunda variante oficial cuando el propietario la
  tenga.
- Unidad de tiempo (posible recuento a 60 Hz, no acreditado).
- Modo bucle / one-shot del objeto runtime.
