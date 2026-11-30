# Primera prueba de lectura en Switch desde Android

Revisión GE-154 7266279764. Estado: sólo la preparación fuera de la SD está autorizada. Conservar el ZIP descargado. No se necesita Groove Installer para este observador.

## Ahora, en el teléfono

En Termux, dar acceso a Descargas con `termux-setup-storage` si hace falta. Instalar `pkg install python unzip coreutils` si faltan esas herramientas. Si Android cambió el nombre al descargar, ajustar sólo la variable ZIP. Ejecutar el bloque completo en Bash. Un directorio nuevo dentro de Termux evita confundir archivos de otra prueba.

```bash
(
set -eu
ZIP="$HOME/storage/downloads/GE151-observe-only-fase1b-revision.zip"
printf '%s  %s\n' 0ac7c3ab5488a5dbc113b48eefa58f8e412429740e2681099c99427b868b839a "$ZIP" | sha256sum -c -
D=$(mktemp -d "$HOME/ge151-revision.XXXXXXXX")
unzip -q "$ZIP" -d "$D"
cd "$D"
sha256sum -c SHA256SUMS
sha256sum build-manifest.json
printf 'Directorio para el lector: %s\n' "$D"
)
```

El SHA del manifiesto debe ser `074fd4751174c02069ef50c8b19e24fe90be85046c4c613d8e7eb54ca710c7f0`. Guardar el directorio impreso. Preparar en Termux las dependencias del lector con `python -m pip install pyelftools==0.33 lz4==4.4.5` (si necesita compilar lz4, instalar clang). Desde ese directorio ejecutar `python tools/verify_engine_artifacts.py .`. Debe indicar AArch64, 121 relocaciones y lista de imports vacía.

1. Con Groove cerrado, conservar una exportación JKSV de la partida del usuario correcto y una copia fuera de la SD de trabajo. Comprobar que se pueden leer y que los hashes coinciden. Guardar también los mods/configuraciones vigentes. Conservar las copias de forma privada.
2. En una carpeta local nueva copiar de la SD real, con su estructura relativa, el directorio entero `atmosphere/contents/0100D9F01D474000/`, `atmosphere/exefs_patches/` y, si existen, `groove/`, `groove-diag/` y `Orochi/`. Registrar las ausencias. Desde el checkout del PR #9 ejecutar el comando siguiente ajustando las dos rutas. El analizador pertenece al repositorio y no viene en el ZIP.
   ```bash
   python tools/compat_analyze.py "$HOME/copia-sd" --detail --out "$HOME/informe-ge151-nuevo"
   ```
3. Entregar por privado `compat_report.json`, el `build-manifest.json` extraído y el resultado de la verificación del ZIP. Indicar si están comprobados JKSV, el respaldo y el endpoint LAN de sys-botbase ya usado en **esta Switch**. Basta confirmar el transporte; conservar la IP en privado.

**Punto de parada.** GE-154 y Grokki deben dejar por escrito la ruta exacta autorizada bajo `atmosphere/contents/0100D9F01D474000/exefs/`, la evidencia de carga de ese slot con el NPDM actual, la ausencia previa del archivo y la aceptación del lector. Un hueco en el directorio no acredita la carga. Si subsdk4 está ocupado, conservarlo byte por byte. Sin estas condiciones o sin autorización física, terminar aquí.

## Sólo tras autorización explícita de la ruta y de la sesión

1. **A, control.** Arrancar en la emuMMC revisada con los mods habituales, confirmar que Groove llega al menú y cerrar el título. Registrar si ya se dispone de ese control en el mismo inventario. Apagar completamente antes de manipular la SD.
2. **B, único cambio.** Comprobar otra vez que la ruta aprobada sigue ausente. Copiar manualmente sólo `build/GrooveHT3.nso` como ese archivo. Si el gestor ofrece reemplazar, cancelar. Volver a leer el archivo de destino y verificar SHA-256 `e949686daa4e75fda345727b659c50fab4b6780279a8a4cd01d168c179b4531e`. El ELF .nss se queda en Android. No copiar el ZIP entero. No crear profile.txt ni cambiar NPDM, IPS, niveles o partidas.
3. Arrancar la misma emuMMC, abrir Groove una vez y permanecer en el menú. Usar el endpoint privado existente en el puerto 6000. Desde el directorio del lector en Termux:
   ```bash
   (
   set -eu
   read -rp 'IP privada de esta Switch: ' IP
   O=$(mktemp -d "$HOME/ge151-lectura.XXXXXXXX")
   printf 'Salida: %s\n' "$O"
   python tools/read_observe_result.py . "$IP" > "$O/lectura.tmp" 2>"$O/error.txt"
   mv "$O/lectura.tmp" "$O/lectura.json"
   cat "$O/lectura.json"
   )
   ```
   No suspender ni reiniciar Groove durante la lectura. Sin PID verificable, un reinicio invalida la sesión incluso si reaparecen las mismas bases. Si el lector falla, conservar el error y pasar a retirada; el temporal no acredita una lectura. Si el juego falla al arrancar, pasar directamente a retirada.
4. Resultado esperado: version=1, status=4, checked=93, mismatches=0, first_mismatch=0 y hashes del módulo coincidentes. Los estados 1/2 indican main ausente/build incorrecto; el 3 indica discrepancia. Conservar cualquier resultado tal como salga. Un 4 acredita las firmas en hkMain de ese arranque.
5. **Retirada y control final.** Cerrar Groove, apagar, comprobar ruta y hash contra el paso 2 y retirar manualmente sólo ese archivo nuevo. Si difieren, detenerse y preservar evidencia. Confirmar su ausencia y cotejar el inventario y los hashes previos de ExeFS, NPDM, IPS y mods. Arrancar de nuevo con el conjunto anterior y comprobar el menú. JKSV queda como respaldo; no restaurar la partida de rutina.
6. Devolver por privado lectura.json o error.txt, resultado de los controles A/B y confirmación de retirada por ruta/hash. Omitir la IP y cualquier binario propietario.
