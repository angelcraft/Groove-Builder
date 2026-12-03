# Contrato diagnóstico de Custom Remix C

Implementación solicitada por el propietario para revisión de GE-154.
C se admite exclusivamente con ID
org.groovebuilder.phase3c.4a7bccde-01ce-46ba-aa0d-4c0af9a1635f,
versión 1.0.0 y SHA-256 del paquete
9b5e6c7dcae95841a6159a48588870fedbbc2a4d908f7f38711079f0f9d765de.
Se asigna a la ranura A. Sólo se admite solo. Los paquetes reservados A/B
conservan sus reglas y bytes. Cambiar versión o contenido bajo el ID de C
provoca rechazo, incluso con permiso de desarrollador. El modo normal
rechaza C como PACKAGE_DIAG_ONLY.

La autorización se implementa en testkit.py y en el gate de diagnóstico.
diag-install sigue validando ZIP, manifiesto, compatibilidad del cargador,
inventario externo, centinela y journal antes de publicar profile.txt.
La retirada se realiza con el inventario de esa instalación.

Pruebas específicas: contenido correcto y ciclo completo, slot B vacío,
contenido o versión alterados, mezcla con A/B en ambos órdenes y rechazo
del plan normal. Generador de C copiado del PR #9 para que la prueba
compruebe el paquete determinista original.
