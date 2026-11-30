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
- Prefiere las copias del checkout (`-Checkout`) si su SHA coincide; si
  no, descarga el harness del PR #10 fijado a `e027068d40b1dc2dfe1cb0d163d6e99a65d2d190`
  y verifica cada fichero:

  | Fichero | SHA-256 |
  |---------|---------|
  | `tools/nso_flatten.py` | `c840fc0479776ae2b8362803a3a64e8d82674d63a01d1373532156b70b179204` |
  | `tools/spr_parse.py` | `9afdbad93a4aadbc8d8c00cbfd518f134e8cd7287662c1457b2d797b075bcc2d` |
  | `tests/emulation/spr_harness.py` | `e7e702dd7db358f9174adb3e4dbe6d9e9e4a84b8b5dc9e7ce3f3f7fb2eb1748a` |
  | `tests/emulation/test_spr_harness.py` | `63d03de754e2ecb86f4db5b9af20f36b4bdd09ab7d242c0df508954851c1bbff` |

- Instala `lz4` y `unicorn` con `py -3 -m pip install --user`.
- Genera `main.img`, de 20 971 520 bytes y SHA-256
  `87e4650afe8ec3c35c462a6ef3d20f3f818808c788815b6c456cc48853a5f722`.
  Si ya existe una imagen con ese hash, no la borra antes de
  regenerar. No hay flag para omitir la comprobación de hashes.
- Define `GE_MAIN_IMG` en la sesión y de forma persistente (`setx`).
- Ejecuta `test_spr_harness.py`.
- Si se pasa `-Checkout`, añade `main.img` y `GroovePrivate/` a
  `.git/info/exclude` (no al `.gitignore` versionado).

Requisitos: Python 3.8+ con el lanzador `py`. Tras `setx`, las terminales
ya abiertas no ven la variable; esta sesión del script sí. No subáis
`GroovePrivate\main.img`.

Si descargáis solo el `.ps1` (UTF-8 con BOM, CRLF), su SHA-256 es
`c2639803b1e94941879725146b2d4df2686defdfd3d49b1c932f2f6e9eecfdcc`.
El commit ancla del script (descarga raw de respaldo) es `e027068d40b1dc2dfe1cb0d163d6e99a65d2d190`.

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
87e4650afe8ec3c35c462a6ef3d20f3f818808c788815b6c456cc48853a5f722
```

`nso_flatten.py` imprime el SHA del NSO de entrada, flags, y el SHA
descomprimido de cada segmento (y si coincide con el de la cabecera
NSO y con el retail). Si el hash de la imagen no coincide, se niega a
escribir (salida 2). La verificación es obligatoria: pasar
`--expect-sha256` vacío también falla. Deja `/private/main.img`
**fuera** del checkout.

Layout que reproduce el flatten: segmentos LZ4 de NSO0 (`flags` bit0–2) en
sus offsets de memoria (`.text` `0x0` de tamaño `0xA66BF0`, `.rodata`
`0xA67000`, `.data` `0xCD9000`), el resto de la imagen a cero, incluido
el hueco `0xA66BF0`–`0xA67000`, el BSS (`0x10A7310`–`0x12A5000`) y el
padding hasta `0x1400000`. No se aplican relocalizaciones.

### Discrepancia de SHA-256 comunicada en PR #10

El comentario
https://github.com/angelcraft/Groove-Builder/pull/10#issuecomment-7281405353
era correcto: el NSO retail `494c35e7…` (10 193 918 bytes) aplana a
`87e4650a…` con el mismo tamaño 20 971 520. El pin anterior `6b2f77bf…`
no era un fallo de LZ4, de padding o de finales de línea del script: era
el flatten de otro NSO (`30d5f1ce…`, 8 620 384 bytes) que comparte
build-id y tiene `.rodata`/`.data` idénticos, pero un `.text` de
`0xA67000` bytes que difiere solo en `0x429910–0x42B226` y en una cueva
`0xA66BF0–0xA66DD0`. El lector SPR (`0x4F2000–0x502000`) es idéntico, así
que el harness pasa a exigir la imagen retail. Un `main` de 8 620 384
bytes no sirve, aunque el build-id empiece por `03FF4A3B`.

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
| `tests/emulation/test_spr_harness.py` | 20 casos: 15 de anfitrión sin assets; 5 Unicorn si hay imagen (slot order, 0x4F5320 stubs) |
| `reports/GE-SPR/SPR_READER.md` | Estructura, direcciones, Jump, duraciones, cadenas, interp |
| `reports/GE-SPR/JUMP_SANITIZED.json` | Conteos, nombres, tiempos y transformadas de Jump (sin bytes de recurso) |
| `reports/GE-SPR/RENDER_SANITIZED.json` | Pipeline de dibujo, orden 0x4F6EE0, cámara vs color, submit last-to-first (sin assets) |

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
