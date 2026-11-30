# Handoff para Codex Visual — harness SPR y main.img privado

## Qué no se puede compartir

Los entornos de Grokki y Codex no tienen un almacén privado común. Una ruta
`/workspace/re_main.img` de esta sesión **no** acredita acceso en la vuestra.
No subáis a GitHub ni compartáis `main`, `main.img`, SDK, `.spr`, `.tex` ni
ningún dump. El código del harness y los resultados sin bytes de recurso sí
están en esta rama: `grok/spr-reader-research`.

## Acceso privado a main.img

Los entornos cloud de Codex (GPT Visual) arrancan desde el repositorio, un
script de instalación, variables de entorno y *secrets HTTP* (credenciales
para un HTTPS permitido; el valor no se materializa como fichero). Un
entorno publicado puede conservar su sistema de ficheros para tareas
nuevas. En el escritorio, Codex también puede «Work in: This computer» y
leer rutas locales. No hay, en la documentación pública de Codex Cloud, un
«file mount» o secreto de fichero pensado para un binario de 20 MiB.

**Desde este box no vamos a colocar el fichero en ningún canal.** Ni repo
(público o privado de Groove-Builder), ni comentario, ni gist, ni artefacto,
ni URL pública, ni Drive (solo lectura para nosotros, y sin aprobación
explícita de subida).

Opciones reales, todas a cargo del propietario:

1. **Viable y recomendada: Codex local («Work in: This computer» o CLI en
   el portátil).** El propietario regenera la imagen con
   `tools/nso_flatten.py` a una ruta *fuera* del checkout (por ejemplo
   `/private/main.img`), exporta `GE_MAIN_IMG` a esa ruta y deja que GPT
   Visual lea el fichero en su propia máquina. El ejecutable no sale del
   equipo. Esta es la única vía claramente documentada que no publica el
   binario.

   Pasos exactos (los ejecuta el propietario, no un agente):

   ```bash
   pip install lz4
   python3 tools/nso_flatten.py /ruta/legal/exefs/main -o /private/main.img
   sha256sum /private/main.img
   # debe ser exactamente:
   # 6b2f77bfb3111ebb58b5554254a8a5564384db2f91e081b1bc498191cbd734c5
   # y 20971520 bytes (0x1400000)
   export GE_MAIN_IMG=/private/main.img
   python3 tests/emulation/test_spr_harness.py
   python3 tests/emulation/spr_harness.py /private/main.img --selftest
   ```

   En el escritorio de ChatGPT / Codex: Work in → This computer, en un
   directorio que vea el checkout y `/private/main.img`. No añadir la
   imagen al índice de git (`git status` no debe listarla).

2. **Opcional, solo si el propietario lo monta: Cloud con almacén suyo y
   acceso «Only me».** Codex Cloud no ofrece un secreto de fichero. Un
   script de *setup* podría descargar la imagen desde un bucket o URL
   privada que **solo** controle el propietario (S3/GCS con OIDC del
   entorno, o HTTPS propio), dejarla fuera del checkout y exportar
   `GE_MAIN_IMG`. El entorno debe quedar en «Who can use: Only me».
   Publicar o compartir el entorno compartiría el sistema de ficheros
   preparado. Nosotros no subimos nada ni creamos ese almacén.

3. **No viable o prohibido.** Adjuntar el fichero al repo o a una rama
   privada de Groove-Builder; comentarios, gists o artefactos; URL
   pública; que un agente lo suba a Drive; variable de entorno o secreto
   HTTP (no caben 20 MiB, y los secretos HTTP no son un fichero). El
   atajo que a veces sugiere Codex («súbelo a git y dime la rama») está
   prohibido para este binario.

**Alternativa que ya cubrimos nosotros.** No hace falta la imagen para
implementar el reproductor de Jump: en esta rama están el parser de
anfitrión, el sampler hold/step (`play_at` / `sample_clip`), los vectores
numéricos de `JUMP_SANITIZED.json` y el mapa de funciones. El harness
sigue cargando `main.img` solo desde una ruta que dé el usuario y
verifica el SHA-256; sin esa ruta, los 8 casos sintéticos bastan.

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
| `tests/emulation/test_spr_harness.py` | 8 casos sintéticos sin assets (incluye one-shot vs bucle); 1 más si hay imagen |
| `reports/GE-SPR/SPR_READER.md` | Estructura, direcciones, Jump, duraciones, cadenas, interp |
| `reports/GE-SPR/JUMP_SANITIZED.json` | Conteos, nombres, tiempos y transformadas de Jump (sin bytes de recurso) |

El reproductor del editor puede usar el grafo de `SPR_READER.md` y el JSON
saneado como oráculo estructural. No traten la navegación de recortes del
atlas como fotogramas de Jump: el pose visible es un **grupo de 4 sprites**
(grupo 55), no una tira de frames. Las 37 X negativas del atlas son el
centinela dummy, no pivotes.

El visor puede tomar como oráculo el sampler hold/step de `play_at` /
`sample_clip` y los vectores `playback_hold_step` del JSON. Resumen para
GPT Visual, ya cerrado en esta pasada:

- El `f32` del keyframe es **duración**, no un instante. El tick oficial
  (`0x4FAE30`) es hold/step y **no lee** `interp`. No inventéis easing
  para 1/2.
- `word5` del canal es el canal siguiente (−1 one-shot, self = bucle,
  otro = cadena). La pose visible de Jump es 83→81→82 (bucle en 82), no
  un bucle del grupo 55.
- `word2/3` es el span de la tabla de 20 bytes (`mode` 0/1/2 en
  `0x4F3DE0`), no una segunda pista de keyframes.
- La unidad es la de `dt` del llamador; no hay conversión 60 Hz en el
  reproductor. No inventéis un FPS.
- En este box no había un segundo `main.spr` oficial de RING; si el
  propietario tiene otro, repetid `--spr` y comparad el JSON.

Coordinación: comentario previsto en el PR #10 (esta rama) y aviso en el
PR #7 / PR #5 si hace falta. Esta rama no toca `engine/` ni
`gemini/visual-editor`.

## Coordinación

La entrega anterior quedó en el PR #7 (GE-157 / editor) y un aviso en el
PR #5 (GE-154). Esta actualización va en el PR #10. La rama no toca
`engine/` ni `gemini/visual-editor`.
