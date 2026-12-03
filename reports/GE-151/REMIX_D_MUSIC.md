# Remix D · audio desde el proyecto

El propietario confirma C físico en Switch: 12 cues, 2 cambios, 0 omitidos
y 0 tardíos. El BGM escuchado fue I'm a Lady Now. Esta evidencia acredita
el patrón y las transiciones de C. La comparación JKSV sigue pendiente.

## Implementación de preparación de audio

tools/remix_music.py lee un .groove del perfil editor de Groove Builder,
cuyo manifiesto define editor.bpm, editor.musicOffsetSec y
editor.musicFilename. Verifica rutas, duplicados, tamaños, cifrado, CRC
mediante zipfile, metadatos numéricos y PCM. Para esta ruta se acepta WAV
PCM16 mono/estéreo 44100/48000 Hz hasta 600 segundos. El archivo queda
dentro del teléfono/PC. El informe conserva su hash, formato y el calendario
de cues/cambios compilado con el parser GTF existente.

La fórmula reproduce la del editor en la revisión 442cd5a:
posición en fuente = offset + (tick / 480) × 60 / BPM.
Un offset positivo omite la introducción del audio. Un offset negativo
requiere silencio previo. El cálculo usa racionales y redondea una vez
en cada posición absoluta de muestra. El informe marca eventos anteriores
al audio y posteriores a su duración para que sean revisados.
Esta herramienta es preparación de host. El perfil runtime conserva sus
reglas actuales.

Uso con un proyecto exportado en perfil editor y WAV PCM16:
`python tools/remix_music.py proyecto.groove informe-nuevo.json`.
No cambia el proyecto ni genera archivos en ROMFS.

## Frontera nativa concreta

main+0x139140 recibe (Stage*, SeqThread*, bgm_id, 0x3C0, 0, f0, f1) en el
control existente. El motor lo invoca bajo push/restore y comprueba Stop.
Los trabajadores de cues/cortes arrancan después de esa llamada.
main+0x138B10 inicializa el gestor con un ID; 0x139070 prepara el gestor y
0x139250 espera audio. La latencia actual se consulta en 0x137990.
El ID y los dos floats por sí solos no acreditan un selector de archivo,
BPM, volumen o pitch. Tampoco se ha probado su unidad de offset.

Para tocar esta ruta faltan la resolución bgm_id → recurso, el constructor
de stream y el proveedor de tiempo musical que consume el Runner.
Reutilizar el ID 139 con otro PCM y conservar su tempo original produciría
un resultado incorrecto si las conversiones de tiempo siguen usando los
datos musicales originales. Crear un AudioOut independiente tampoco
acreditaría que Pause/Retry y Runner sigan su posición de reproducción.
Por eso el motor sigue enlazado al BGM original hasta verificar el contrato.

tools/native_music_report.py analiza pasivamente las seis entradas anteriores
sobre el main retail fijado. Produce offsets de llamadas, instrucciones de
pila y fronteras indirectas, sin instrucciones binarias ni audio. El barrido
hasta padding es una ventana de análisis, no una cota formal de función.
Ejecutar en el portátil donde ya existe main.img:
`python tools/native_music_report.py "$GE_MAIN_IMG" music-native-roots.json`.
El informe es el primer dato necesario para seguir la cadena real de carga.
Las llamadas indirectas se conservan explícitamente sin inventar destinos.

Además falta un recurso nativo de música representativo (.cwv y su metadato
.wmb si el directorio real los vincula), o un informe local equivalente con
cabeceras, tamaños y referencias. El entorno no contiene esos archivos ni
main.img. No se puede afirmar conversión WAV → formato del juego con los
datos actuales.

## Contrato de sincronización propuesto para revisar

La selección de audio y sus metadatos pertenecen al paquete por identidad.
BPM y offset deben pasar explícitamente del editor al runtime con una
capacidad versionada, una vez comprobado el backend nativo.
El reloj de referencia debe ser la posición consumida por la reproducción,
con una correspondencia única a ticks del Runner. Al pausar, posición de
audio y tiempo de cues deben detenerse juntos. Retry debe cerrar la
generación previa bajo B2, rebobinar la fuente al mismo offset y reiniciar
la época musical antes de registrar trabajadores. Cada estado requiere
evidencia de la API nativa, no contadores booleanos del harness.

## Verificación de esta entrega

Tres tests de host pasan sobre WAV original sintético, proyecto editor,
BPM fraccionario, offset positivo/negativo, audio truncado y valores inválidos.
Estos tests no reproducen sonido en Switch. Herramienta de análisis nativo
compilada por Python, pendiente de ejecutar con la imagen privada.
No se recompiló el motor. Song/BPM/origen de beat0 solicitados al propietario.

## Honeybee recibido y proyecto de prueba D

El propietario eligió WAV PCM16, 48000 Hz, estéreo, BPM 137 y offset
provisional +0.070 s. WAV comprobado: 4 938 049 frames, 102.876020833 s,
SHA-256 0c8beeef557a535ae38fcf6c810523b5304725b40cbabfd35f02aaf437522a5b.
Audio y proyecto derivado se conservan fuera del repositorio.

make_remix_d_project.py empaqueta esa música con metadatos de autoría y
el patrón C proporcionado como GTF de entrada. El proyecto privado
Remix-D-Honeybee-137BPM-Editor.groove reutiliza los 12 cues y cortes16/32,
end48/finish52. Son 52 beats de demostración, no una composición del
total de la canción. El archivo completo de audio se preserva dentro.
Importación ejecutada con el código real de Groove Builder 442cd5a:
profile editor, BPM137, offset0.07, audio19752240 B y 14 eventos.
Offset positivo según el editor: beat0 en la muestra3360 de la fuente.

El informe aportado verifica los roots de main y revela que playBgm
0x139140 llama streamReady 0x1309A0, creador de trabajador 0x1392C0
y petición 0x128E40. initSm deriva a 0x128510/0x128580 o indirecto x8.
La primera herramienta barría por padding: waitAudio incluía el cuerpo
siguiente 0x1392C0. Es una limitación del analizador, no evidencia de que
waitAudio cree ese trabajador en todos los caminos. Su salida inicial
omitía instrucciones de paso de argumentos y carga de campos de objetos.

native_music_report.py --chain sustituye ese barrido para la cadena:
recorre bloques alcanzables, respeta RET, trata B como cola separada y
conserva IR de cargas/movimientos/calls de hasta 80 nodos y profundidad4.
Dos tests sintéticos prueban retorno con otra función adyacente y rama
condicional con llamada inalcanzable. Usar en el portátil:
py -3 tools/native_music_report.py "$env:USERPROFILE\GroovePrivate\main.img" "$env:USERPROFILE\GroovePrivate\music-native-chain.json" --chain
El JSON ampliado es privado. Con él se puede localizar la resolución de
recurso e identificar los campos del gestor que usa la petición original.
No contiene audio ni bytes de instrucciones; no subirlo a GitHub.
Todavía no se ha demostrado una llamada nativa con ruta de archivo,
formato de stream, control de tempo ni posición de reproducción. La canción
aportada no aporta esos contratos de ejecución. D no es instalable todavía.

Prueba adicional del generador: ZIP determinista, identidad exacta de WAV
y GTF, metadatos y rechazo de sobrescritura. Una prueba pasa. No se modificó
el motor ni se recompiló el NSO para esta preparación.

## Cadena de 55 nodos y recursos reales recuperados (2026-12-03)

Revisión GE-154 7391657590 leída junto al JSON privado. El constructor de
petición 4E1750 continúa en 4E17F4, fuera del límite de profundidad del
informe. 4EBB60 instala el vptr D560A0, que no está contenido en el JSON.
4ED9D0 compone la ruta con un formato en A803F0, prefijo descriptor+28 y
nombre en tabla descriptor+38, stride16. Esto identifica una frontera
concreta: faltan el contenido de ese formato y los destinos reales de la
factoría, no otro barrido general de entradas musicales.

Se recuperaron del respaldo privado recursos reales:

- `romfs/sound/sm/showtime/t_akalui_song.cwv` (copia del respaldo delta),
  footer CWV y nombre interno coherente; no se presupone su ID numérico.
- `romfs/wavmark/stage/showtime/t_akalui_song.wmb`, 52 bytes.
- `romfs/wavmark/stage/showtime/t_soon_be_a_lady.wmb`, 44 bytes.

Por tanto queda sustituida la afirmación anterior de que faltan CWV/WMB.
No hacen falta más canciones originales. Los archivos quedan fuera de Git.
Los dos WMB contienen 48000 en +4. La operación exacta observada en
516910, condicionada a que payload apunte a byte0 del archivo, devuelve
4642 y 3207 respectivamente para índice0. No se etiquetan como BPM ni
como muestras reproducidas. La identidad archivo→payload y la unidad del
reloj siguen sin demostrar. El módulo existente no se cambia con esos datos.

### Conversión efectiva desde el paquete del editor

`tools/native_music_assets.py` reutiliza el validador del .groove existente,
extrae su WAV y ejecuta el codificador/decodificador MIT **cwvtool** externo,
repositorio `https://github.com/conhlee/cwvtool`, revisión exacta
`bbc0460c0f6a53d335d0211baae9d03bcd8c627f`. No se incorpora código ajeno
ni recursos a Git. Compilado localmente con su build.ninja y g++20:

```
git clone https://github.com/conhlee/cwvtool.git cwvtool
git -C cwvtool checkout bbc0460c0f6a53d335d0211baae9d03bcd8c627f
(cd cwvtool && ninja)
python tools/native_music_assets.py proyecto.groove cwvtool/build/cwvtool salida-privada-nueva
```

La revisión indicada debe comprobarse con `git rev-parse HEAD`; el wrapper
registra el hash del ejecutable utilizado, no acredita por sí mismo su
procedencia. `salida-privada-nueva` debe no existir. Incluye CWV, WAV de
preescucha decodificado y manifiesto con hashes, BPM, offset y calendario.
Usa DPCM, el modo documentado por vgmstream para Groove; no presupone que
el modo PCM alternativo descrito por cwvtool funcione en nuestro retail.
Referencia de formato/decoder consultada: vgmstream revisión
5bc6ae578876b1e75bec581c8eb264b2cc8a9c66, src/meta/cwv.c y
src/coding/cwv_decoder.c. No se copia código de estos proyectos.

Honeybee convertido realmente desde el proyecto D: 4 938 049 frames,
48000 Hz, estéreo, loop desactivado; SHA CWV
`ec81e2581f54a67af0a51f2f82db8d137d81d352bfce215f4acc02b24eeb23d0`.
Roundtrip con el mismo cwvtool conserva formato y duración. Es **con
pérdida**, error RMS 22.4051 unidades PCM16; no es una comparación bit a bit
ni una validación de reproducción nativa. El WAV del paquete permanece
intacto. No se recorta ni se desplaza el audio: el beat0 sigue en muestra
3360 según el offset+0.070. El reproductor deberá aplicar esa relación.

Diez pruebas PASS con el cwvtool real: importación, límites y truncamientos,
CWV, aritmética WMB, conversión, directorio sin sobrescritura, proyecto,
BPM/offset y extracción acotada de destinos de factoría sobre imagen sintética.
No se ha vuelto a ejecutar T10 C, no se recompila NSO ni se prueba Switch.

### Único dato externo siguiente

El JSON de 55 nodos no incluye RO/vtable ni continuación completa del
cargador. En este entorno no existe main.img. En el portátil ya está en
`%USERPROFILE%\GroovePrivate\main.img`, SHA retail 87e4650a…f722.
No se solicita otra captura física ni otro recurso musical. Ejecutar:

```powershell
py -3 tools/native_music_report.py "$env:USERPROFILE\GroovePrivate\main.img" "$env:USERPROFILE\GroovePrivate\music-native-bindings.json" --bindings
```

Reutiliza Python+Capstone del informe anterior. Rechaza imágenes con tamaño
u SHA incorrectos; no emula ni ejecuta el juego. Lee formato A803F0, una
ventana explícita de ocho slots desde el vptr D560A0 y continúa sólo la
petición4E17F4, preparación130990, estado129160 y funciones de reloj ya
observadas, con dos niveles y máximo48 nodos. Ocho slots no equivalen a
una delimitación acreditada de interfaz. No interpreta valores RO como
punteros vivos. Entregar **music-native-bindings.json por canal privado**;
no publicar el JSON ni main.img. Alternativamente, proporcionar main.img
privadamente permitiría hacer esa comprobación aquí.

Con ese dato hay que resolver cómo la factoría abre/decodifica el archivo,
y cómo un descriptor propio se registra y retira por sesión sin reemplazar
una canción original. La lectura del reloj/seek y Pause/Retry siguen
pendientes; el empaquetador marca install_allowed=false y no genera
LayeredFS ni candidato instalable. La conversión de audio sí está ejecutada;
la carga nativa desde SD y la prueba audible en Switch no lo están.
