# GE-154 — Fase 3 A/B: borrador de transacción de módulo

Base: PR #9, 27d0fe7369f9a0e7bb3754c3d5909ac051347a23. Rama separada; ningún cambio en el motor, PR #9 ni main. No contiene binarios ni datos privados. **NO INSTALABLE: no hay ruta CLI física.**

## Resultado de fase 2

Reejecutado el decodificador incluido en el ZIP de sonda 14f6d8f9-rx sobre ambas capturas del propietario. Ambos JSON decodificados coinciden campo a campo con los JSON aportados (excluidos metadatos de captura). SHA-256 ae7a4c31220b05d827b87f637e75cf3944682d066292da432cb92383d3f65ad1, 2736 B, código 3 INCONCLUSIVE. Una sola medición: 25363 llamadas, 24 PASS, 0 inválidas, 0 STOP, 15 no visitados. Respaldo original 74646 B, db172f3cf0deeab7fc14aaa4fd8a4ff9ad423232bba37618d0e94cbceac5dd5c; arranque tras restauración confirmado por propietario. Status textual aún no recibido. No se convierte INCONCLUSIVE en GO.

## Núcleo y pruebas

`tools/phase3_ab_module.py` (c49571a, SHA-256 248455202cfcf7879b9a1449eda5f89b5ac27d6f1dc5cf4acd41595e95e90601) expone exclusivamente:

```powershell
py -3 tools/phase3_ab_module.py self-test
```

15/15 pruebas ejecutadas con Python 3.13 en Linux, en directorios temporales sintéticos. Blob Git comprobado idéntico al archivo ensayado: e06da076b5dbad2ec0a6c686dc77a997f917cec9.

- Inventario SHA de ficheros y presencia de directorios de ExeFS (salvo subsdk4), IPS y groove; contraste con copia externa.
- Original y candidato cotejados y conservados fuera de la SD; estado escrito antes del cambio; bloqueo local por proceso.
- Restauración idempotente si falta subsdk4 o queda un prefijo de copia conocida; rechazo si el contenido es ajeno.
- Rechazo de inventario alterado, volumen distinto, copia dañada o groove-diag preexistente/residual. No se borra groove-diag: lo gestiona GE-155.
- Pruebas de copia parcial y retirada simulada. No son pruebas de pérdida de alimentación, FAT real, bloqueo Windows ni integración real GE-155.

## Bloqueos antes de exponer modo físico

1. Recuperar A/B real privado: NSO SHA-256 completo (sólo consta prefijo 032d94c6), ELF SHA a965d565656c38ea30e03d34e65717821af576b70922f91ddf080f774b4ee1b2, manifiesto de build, pin de fuentes y verificación ELF/NSO. No aceptar prefijo o hash indicado por operador. No usar la sonda como A/B.
2. Cerrar razonamiento de alcance/SP y pánico de tripwires según PR9/7286792751.
3. Añadir adaptador Windows probado: raíz extraíble FAT32/exFAT con Get-Volume, UniqueId/FS/size verificados en CADA operación, rechazo de rutas de sistema/reparse, directorio de estado nuevo fuera de SD, mutex único por volumen, comprobación compat_report, autorización expresa/ConsoleOff/JKSV. Revisar orden y durabilidad de estado/flush de metadatos y fallos reales de E/S antes de habilitar mutaciones.
4. GE-155 fijado a 27fa78a7e9b1708c8d39ce152cbf233f91785006. Recuperar kit 0965fd6d6c76126327b90416ae12ee8ba45a5558f3a372b31de8c966e36689cd, A bd70212d84c5c442d06ce0d3df6ff3f039057cf15cad4016ff35419130985ce4, B fb8e72aced4ef7065d3f1f46597ec00a25604f692cfb833efb3fc2413a70adf4. Ejecutar integración completa en SD simulada Windows con inventario GE-155 fuera de SD.
5. Secuencia futura: módulo -> diag-install -> diag-status (6 ok, sin sentinel/journal, mutex presente, profile correct) -> autorización de prueba física independiente -> A/B/A -> diag-uninstall con copia de logs -> comprobar raíz ausente -> Restore módulo -> hash/inventario/arranque. Interrupción en cualquier etapa: no arrancar, conservar estado, diag-recover y retirada sólo según inventario, sin borrado manual. Si restos inesperados, preservar evidencia, restauración no certificada.
6. Comparar saves nativos mediante JKSV antes/después, no deducir igualdad de ausencia de fault. No confundir las dos cues por paquete con un remix completo o soporte de música custom.

No se proporciona comando Install físico, no se declara que el kit esté completo, no se ha tocado SD real. Próximo paso: revisión y ensayo Windows integrado con binarios privados verificados.
