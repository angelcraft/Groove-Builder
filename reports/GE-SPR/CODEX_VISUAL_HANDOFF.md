# Handoff para Codex Visual — harness SPR y main.img privado

## Qué no se puede compartir

Los entornos de Grokki y Codex no tienen un almacén privado común. Una ruta
`/workspace/re_main.img` de esta sesión **no** acredita acceso en la vuestra.
No subáis a GitHub ni compartáis `main`, `main.img`, SDK, `.spr`, `.tex` ni
ningún dump. El código del harness y los resultados sin bytes de recurso sí
están en esta rama: `grok/spr-reader-research`.

## Cómo generar la imagen plana (copia legal del propietario)

Hace falta el `exefs/main` **oficial y sin parchear** de Rhythm Paradise
Groove, build `03FF4A3B` (el identificador NSO empieza por `03ff4a3b`). Un
`main` de HoopDX u otro parche tiene el mismo build-id en la cabecera pero
un `.text` distinto y **no** sirve.

Dependencia: `pip install lz4`.

```bash
python3 tools/nso_flatten.py /ruta/legal/exefs/main -o /private/main.img
```

El fichero de salida debe medir 20 971 520 bytes (`0x1400000`) y tener
SHA-256:

```
6b2f77bfb3111ebb58b5554254a8a5564384db2f91e081b1bc498191cbd734c5
```

Si el hash no coincide, el NSO está parcheado o no es esa build. El
herramienta se niega a escribir un hash distinto (salida 2) salvo que
quitéis `--expect-sha256`. Deja `/private/main.img` **fuera** del checkout.

Layout que reproduce el flatten: segmentos LZ4 de NSO0 (`flags` bit0–2) en
sus offsets de memoria (`.text` `0x0`, `.rodata` `0xA67000`, `.data`
`0xCD9000`), el resto de la imagen a cero, incluido el BSS
(`0x10A7310`–`0x12A5000`) y el padding hasta `0x1400000`.

## Cómo ejecutar el harness

El harness es del estilo T10: carga la imagen en Unicorn en `0x20000000`,
relocaliza punteros de `.data` en `0xCC0000`–`0xDC0000`, coloca el SPR en
el heap y llama a las funciones originales.

Solo el fixture sintético (no hace falta `main.img` ni ningún `.spr` del juego):

```bash
python3 tests/emulation/test_spr_harness.py
python3 tests/emulation/spr_harness.py --selftest
```

Con la imagen plana, el mismo sintético además ejecuta `0x500760` y `0x4F3340`:

```bash
GE_MAIN_IMG=/private/main.img python3 tests/emulation/test_spr_harness.py
python3 tests/emulation/spr_harness.py /private/main.img --selftest
```

Con el SPR legal de RING (o una segunda variante). El informe debe quedar
fuera del repo:

```bash
python3 tests/emulation/spr_harness.py /private/main.img \
  --spr /private/graph/scene/ring/type_00/main.spr \
  --anim Jump \
  --times 0,3,6,9,12 \
  -o /private/jump.json
```

Salida esperada en una muestra válida:

- `native.relocate.relocated_flag == true` y `pointers_match == true`
- `native.find_anim == 0` para `"Jump"` (es el primer nombre de la tabla 3)
- `native.accessor_pointers_ok == true`
- `summary.has_idle == false` en `type_00/main.spr`
- `summary.rect_negative_x.dummy_sentinel_count == 37` y
  `unclassified_count == 0` en esa muestra
- el JSON no contiene píxeles, texturas ni la ruta del SPR

Si el propietario tiene una segunda variante (otro `main.spr` de RING),
repetid el mismo comando con `--spr` apuntando a esa copia. En esta
investigación no había una segunda muestra oficial.

## Qué hay en la rama

| Ruta | Contenido |
|------|-----------|
| `tools/nso_flatten.py` | NSO0 → imagen plana + verificación del hash |
| `tools/spr_parse.py` | Parser de anfitrión, fixture sintético, volcado saneado |
| `tests/emulation/spr_harness.py` | Unicorn + funciones originales |
| `tests/emulation/test_spr_harness.py` | 7 casos sintéticos sin assets; 1 más si hay imagen |
| `reports/GE-SPR/SPR_READER.md` | Estructura, direcciones, Jump, X negativa |
| `reports/GE-SPR/JUMP_SANITIZED.json` | Conteos, nombres, tiempos y transformadas de Jump (sin bytes de recurso) |

El reproductor del editor puede usar el grafo de `SPR_READER.md` y el JSON
saneado como oráculo estructural. No traten la navegación de recortes del
atlas como fotogramas de Jump: el pose visible es un **grupo de 4 sprites**
(grupo 55), no una tira de frames. Las 37 X negativas del atlas son el
centinela dummy, no pivotes.

Pendiente para el visor: easing de `interp` 1/2, papel de la tabla de 20
bytes, unidad de tiempo y política de bucle. No inventéis un FPS.

## Coordinación

Comentario de entrega en el PR #7 (GE-157 / editor) y aviso en el PR #5
(GE-154). Esta rama no toca `engine/` ni `gemini/visual-editor`.
