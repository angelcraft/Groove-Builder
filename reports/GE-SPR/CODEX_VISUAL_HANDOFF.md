# Handoff para Codex Visual — harness SPR y main.img privado

## Qué no se puede compartir

Los entornos de Grokki y Codex no tienen un almacén privado común. Una ruta
`/workspace/re_main.img` de esta sesión **no** acredita acceso en la vuestra.
No subáis a GitHub ni compartáis `main`, `main.img`, SDK, `.spr`, `.tex` ni
ningún dump. El código del harness y los resultados sin bytes de recurso sí
están en esta rama: `grok/spr-reader-research`.

## Acceso privado a main.img

GPT Visual trabaja **en el portátil Windows del propietario**, no en Codex
Cloud (Cloud es el entorno de GPT Nativo). Por eso la vía correcta es
generar `main.img` en local y exportar `GE_MAIN_IMG`. Codex Cloud arranca
desde el repositorio, un script de instalación, variables y *secrets HTTP*
(credenciales, no un binario de 20 MiB); no hay un «file mount» documentado
para esa imagen.

**Desde este box no vamos a colocar el fichero en ningún canal.** Ni repo
(público o privado de Groove-Builder), ni comentario, ni gist, ni artefacto,
ni URL pública, ni Drive (solo lectura para nosotros, y sin aprobación
explícita de subida).

Opciones reales, todas a cargo del propietario:

1. **Viable y recomendada (portátil Windows de GPT Visual):** ejecutar
   `tools/windows/setup_private_main_img.ps1`. Busca el `exefs\main`
   retail en el Escritorio (GrooveCompat / groove-compat-t175u), comprueba
   el SHA-256, escribe `%USERPROFILE%\GroovePrivate\main.img` *fuera*
   de cualquier checkout, deja `GE_MAIN_IMG` fijo con `setx` y lanza el
   harness. El ejecutable no sale del equipo. Detalle en la sección
   siguiente.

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


## Script de Windows para GPT Visual

GPT Visual corre en el portátil. En una PowerShell, desde el checkout de
`grok/spr-reader-research` (o con el `.ps1` ya descargado):

```powershell
powershell -ExecutionPolicy Bypass -File tools\windows\setup_private_main_img.ps1 -Checkout $PWD
```

Opcional, si el respaldo no está en el Escritorio:

```powershell
powershell -ExecutionPolicy Bypass -File tools\windows\setup_private_main_img.ps1 -Checkout $PWD -MainPath "C:\ruta\exefs\main"
```

El script, en este orden:

- Localiza un `exefs\main` cuyo SHA-256 sea exactamente
  `494c35e74dae893615980134f8be7673779f8d4b9eb9601e0f1b130d5ee1870e`
  (prefijo `494c35e7`). Rutas previstas:
  `%USERPROFILE%\Desktop\groove-compat-t175u\sd-copy\atmosphere\contents\0100D9F01D474000\exefs\main`
  y cualquier carpeta `GrooveCompat` / `groove-compat*` del Escritorio
  (también OneDrive\Desktop). Un `main` de HoopDX no sirve.
- Crea `%USERPROFILE%\GroovePrivate` fuera del git y **nunca** copia
  `main.img` al checkout.
- Descarga el harness del PR #10 fijado a
  `68d18922d27f8b481fb65e6328c186e997ea89d9` y verifica cada fichero:

  | Fichero | SHA-256 |
  |---------|---------|
  | `tools/nso_flatten.py` | `c036fd09572868952c72d306e2a26f0f80dfcfe3201c4ff07e42e23dc940799c` |
  | `tools/spr_parse.py` | `3956fb7aae6e1fd8af076447c61cbb15ed6887e96d0297d5e8010d126df36579` |
  | `tests/emulation/spr_harness.py` | `4c835e9596595f8de37ce5b87aadaba4c01d8dbc997965c746e70c345ca7e55d` |
  | `tests/emulation/test_spr_harness.py` | `139a5f96b3ce237a42e0e81ee393042c907a5497fdf3447ce60a8b191892964f` |

- Instala `lz4` y `unicorn` con `py -3 -m pip install --user`.
- Genera `main.img`, de 20 971 520 bytes y SHA-256
  `6b2f77bfb3111ebb58b5554254a8a5564384db2f91e081b1bc498191cbd734c5`.
- Define `GE_MAIN_IMG` en la sesión y de forma persistente (`setx`).
- Ejecuta `test_spr_harness.py`.
- Si se pasa `-Checkout`, añade `main.img` y `GroovePrivate/` a
  `.git/info/exclude` (no al `.gitignore` versionado).

Requisitos: Python 3.8+ con el lanzador `py`. Tras `setx`, las terminales
ya abiertas no ven la variable; esta sesión del script sí. No subáis
`GroovePrivate\main.img`.

Si descargáis solo el `.ps1` (UTF-8 con BOM, CRLF), su SHA-256 es
`72ca6e1167a8edb7a324e602ac011938f2f9eda687ea7c7b3e820b2243a2296c`.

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
| `tools/windows/setup_private_main_img.ps1` | Script de Windows: localiza el main retail, genera `%USERPROFILE%\GroovePrivate\main.img`, fija `GE_MAIN_IMG` |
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
