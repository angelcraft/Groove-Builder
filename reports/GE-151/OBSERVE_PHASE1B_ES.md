# GE-151 · expediente de revisión de fase 1b

Perfil observe-only compilado con el loader a321204. El material se revisa en PC o
Android fuera de la SD. El ZIP carece de árbol Atmosphère y de perfil activo.
El ELF SHA-256 c24849ace9ebb698b333e8ef9464861d0dd4d7269b932bc93db896cf06fac543
corresponde al NSO e949686daa4e75fda345727b659c50fab4b6780279a8a4cd01d168c179b4531e.

## Evidencia del observador

La verificación del ELF y la descompresión de los tres segmentos del NSO
coinciden. Hay 121 relocaciones RELATIVE y cero símbolos sin resolver.
Sobre el binario enlazado, hkMain reserva 32 bytes en su prólogo y los libera
en su único retorno. Su única llamada directa es getMainModule, cuyo cuerpo
de siete instrucciones carece de marco y de llamadas. Los saltos restantes de
hkMain son internos. check_observe_arm64.py fija los hashes de ambos cuerpos
y comprueba PC, pico de SP y escrituras en las rutas de módulo ausente, build
incorrecto, coincidencia y discrepancia. La cota de 32 bytes parte de la entrada
a hkMain; excluye el llamador RTLD, inicializadores y manejo de excepciones.
El observador no entra en Runner ni usa nn::fs para publicar su registro.

## Decisión antes de la primera sesión

1. Grokki debe cerrar el inventario del título, los módulos, parches efectivos
   y orden de carga, y acreditar un destino disponible y su reversión.
2. GE-154 debe aprobar el lector de fase 1b para el endpoint local existente
   y el límite de identidad sin PID. Ver README_ES para la validación offline.
3. Documentar el inventario y hashes previos, el único archivo nuevo previsto
   y el procedimiento para retirarlo con el título cerrado. Un destino ocupado
   o un hash inesperado bloquean el ensayo.
4. Obtener autorización expresa antes de tocar la SD. Tras una sesión autorizada,
   conservar la lectura con el hash del módulo y comprobar el inventario tras
   la retirada. Estado 4 sólo acredita las 93 firmas en hkMain.
