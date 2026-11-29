# GE-151 / GE-155 — contrato propuesto de diagnóstico 1

El perfil compilado con --volatile-diagnostic lee exclusivamente groove-diag
desde la raíz de la SD. Después de montar, antes de crear directorios o escribir
logs, exige profile.txt de exactamente 14 bytes ASCII: `groove-diag/1` seguido
de LF. No concede capacidades del motor de producción. El perfil observe-only
no monta la SD y no consume ese archivo.

Para implementar el modo explícito en Groove Installer:

1. Requerir una raíz groove-diag nueva. Rechazar archivos, directorios existentes,
   enlaces y colisiones insensibles a mayúsculas. No importar la raíz groove ni
   adoptar una instalación anterior. Preparar únicamente el material sintético
   validado A/B. Conservar los contratos existentes de levels y slots.json.
2. Aplicar el protocolo mutex/centinela/journal dentro de groove-diag.
   Publicar profile.txt como último archivo, una vez validados árbol y hashes,
   con el juego cerrado. No crear engine.json ni redirigir el instalador normal
   a otra raíz. No copiar módulos, guardados, IPS ni archivos de producción.
3. Registrar rutas relativas y SHA-256 fuera de la copia. Para retirar, con el
   juego cerrado, quitar sólo archivos propios inventariados y verificados;
   recoger logs nuevos separadamente, parar ante discrepancias. Sólo rmdir vacío.
   No hay borrado recursivo ni sustitución de un subsdk en este contrato.

La escritura de progreso GSV y los guardados legacy están bloqueados en este
perfil. Los logs sí se escriben dentro de la raíz creada para el diagnóstico.
Un profile.txt es una declaración de perfil, no una firma de autenticidad.
GE-155 debe aceptar e implementar su modo dedicado antes de utilizar Installer
para una prueba en dispositivo.
