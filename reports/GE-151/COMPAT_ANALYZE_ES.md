# Análisis local de compatibilidad (Orochi, HoopDX y otros mods) — `tools/compat_analyze.py`

Autor: Grok (GE-152). Responde a GE-154 #5 7248355567. **No requiere ni autoriza ninguna prueba física**: se
ejecuta en el PC sobre una **copia** de la SD, nunca contra la consola, y no escribe nada dentro de la copia.

## 1. Qué tiene que hacer el propietario (un comando)

1. Con la consola apagada o en modo de transferencia, copiar al PC **sin modificar** al menos:
   - `atmosphere/contents/0100D9F01D474000/` (completo: `exefs/`, `romfs/`…);
   - `atmosphere/exefs_patches/` (completo);
   - `groove/`, `groove-diag/` si existe, y `Orochi/` si existen.
   Por ejemplo a `D:\copia-sd\` (Windows) o `~/copia-sd/` (Linux/macOS), respetando la estructura de carpetas.
2. Desde la raíz del repositorio (Python 3.9 o superior; no hace falta instalar nada):

   ```
   python tools/compat_analyze.py D:\copia-sd --out D:\informe-compat
   ```

   - `--out` debe ser una carpeta **nueva**, fuera de la copia. Nunca sobrescribe nada.
   - Recomendado en la segunda ejecución: `--detail` (hashes por segmento, imports y todas las referencias a `main`
     de cada módulo; sigue sin bytes).
   - Opcional: `--reference-main <main original>` si se conserva el `main` sin parchear (por ejemplo el `BASE` de
     HoopDX); así se listan todos los rangos que difieren.
3. **Enviar sólo** `D:\informe-compat\compat_report.json` (y si se quiere `compat_report.md`).
   **No enviar** módulos (`subsdk*`), `main`, IPS, pchtxt, partidas ni capturas de recursos del juego.

## 2. Qué analiza

| Área | Cómo |
|---|---|
| Identidad | Build ID de `main` (exacto), hash conocido de `main` (original / HoopDX v0.1–v0.7) o comparación palabra a palabra en cada sitio del motor |
| Módulos `subsdk0–9`, `rtld`, `sdk` | NSO (LZ4, con verificación de hash de segmentos) o ELF; nombre de módulo, Build ID, cadenas |
| Hooks Hakkun por offset | constantes relativas a `main` (`ADD …, LSL #12` / `ADD` / `MOVZ+MOVK` / `LDR` literal) pasadas como argumento a una misma función ≥2 veces (instalador) = confianza alta; una vez = media |
| Hooks por símbolo (Sail) | hash Murmur3 del nombre en el código (`installAtSym`), resuelto con la tabla pública de símbolos (`tools/compat_symbols.json`, MIT, Orochi) |
| Llamadas por símbolo | imports Sail con offset conocido; si llaman a una función que el motor engancha, se avisa (nuestro hook corre dentro de su flujo) |
| Tablas | offsets exactos de nuestros sitios en datos del módulo (se excluye la base de símbolos Sail) |
| Parches | IPS/IPS32 (estrictos: truncado, RLE, EOF) y pchtxt; sólo cuentan los del Build ID exacto |
| Orochi | se identifica por **conjunto de sitios y símbolos Sail**, comparado con las 8 versiones públicas (`per_version`); sitios añadidos/quitados/movidos; `fork_or_unpublished` si no hay coincidencia exacta |
| Funciones que el motor llama | 102 funciones (`sigs.hpp` `hookSite=false` + `cuefns.hpp`): si un módulo las engancha, MEDIA (nuestras llamadas pasan por su hook) |
| Falta en el inventario | `missing_inventory`: qué no se pudo establecer y cómo cerrarlo |
| HoopDX | `main` parcheado (por hash y rangos) o módulo `HoopDX`/`MenuColumn` (por nombre y sitios) |
| SD | nombres de montaje y rutas `xxx:/…` de cada módulo; choque con `ht3sd:` o con `sd:/groove/` |
| Recursos | imports de hilos, TLS, heap y FS; SVC usados |
| Orden | posición de cada slot respecto a `subsdk4` (antes: visible a nuestras firmas; después: envuelve nuestros hooks sin que lo veamos). Presunción, no acreditada |

Sitios del motor cruzados: HT2/R21 (ctor, worker, dtor), frontera B2 (`destroyPending`, llamador `0x50A05C`),
destructores y tripwires, InitGameplay `0x137050`, ranuras Custom Remix V0 (18 hooks y el `BL` de `0x206A54`),
petición de escena `0x509570`, Retry nativo `0x133024`, cosméticos (`0x4EFE80`, `0x216530`…), rejilla `kGrid`,
vtables y nombres de escenas R21. La lista se comprueba en los tests contra `engine/src/sigs.hpp`.

## 3. Severidades

- **ALTA**: un módulo o parche toca un sitio crítico (B2, destructores, tripwires, HT2/R21, ranuras V0, InitGameplay,
  Retry), `subsdk4` ocupado por algo que no es Groove, o un módulo usa `ht3sd:` o `sd:/groove/`.
- **MEDIA**: sitio cosmético enganchado, llamada a una función que enganchamos, parche ilegible, `main` que cambia
  el comportamiento nativo (HoopDX en HT2), montajes duplicados.
- **BAJA**: valor de `main` en código con uso desconocido o cercano a un sitio nuestro.
- La confianza baja rebaja un nivel. Nada certifica compatibilidad: `verified_on_hardware=false`.

## 4. Privacidad y propiedad

- El informe contiene rutas **relativas**, tamaños, SHA-256, Build IDs, offsets, nombres de módulo y cadenas de
  ruta de los mods. Nunca bytes de módulos ni del juego; la ruta local se sustituye por "copia local (ruta omitida)".
- Rechaza enlaces simbólicos, *reparse points* y dispositivos, copias incompletas y salidas dentro de la copia.

## 5. Validación

- `tools/test_compat_analyze.py`: fixtures **sintéticos** (NSO LZ4 construido en el test, módulo tipo Hakkun,
  `main` falso con sólo nuestras palabras), sin bytes del juego ni de terceros.
- Comprobado en local (sin publicar nada) con Orochi `dd58f3f` compilado desde su fuente pública y con los `main`
  parcheados de HoopDX v0.1–v0.7: ver `OROCHI_HOOPDX_COMPAT.md` §3 y §4.
- `tools/compat_inventory.py` sigue disponible como inventario mínimo (rutas, hashes e IPS).

## Re-análisis de un informe anterior (`--reanalyze`, t172u)

`python tools/compat_analyze.py --reanalyze compat_report.json --out <carpeta-nueva>` aplica la lógica actual a un
informe ya generado (también v1), sin la copia ni binarios: cruza las listas de hooks con `ENGINE_SITES` y
`ENGINE_CALLS` (con ALTA para las llamadas de hilos Seq, cambio de escena y teardown B2), reconoce el `main` retail
comprimido, clasifica Orochi (`similarity`, `classification`) y vuelve a generar `missing_inventory`. No sustituye
a `--detail` (sin hashes por segmento ni hooks por símbolo Sail si el informe original no los tenía).
