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
