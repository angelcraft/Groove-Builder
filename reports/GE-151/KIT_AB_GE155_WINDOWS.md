# Ensayo local y retirada del kit A/B 1.2.0 con Groove Installer

Para la sonda RAM-only se espera la corrección de Grokki. Esta guía prepara
los **datos de la futura partida A/B**. Puede ensayarse ahora en un directorio
temporal del PC. La prueba física de la sonda y la autorización del motor activo
son decisiones independientes. El kit carece de módulo, IPS y engine.json.

## 1. Preparar el PC

PowerShell con Git y Python 3. Usar una sola ventana. Se parte del ZIP
GE151-GE155-AB-1.2.0-validacion-local.zip. Conservar el directorio impreso:
allí estará el inventario necesario para retirar esta instalación concreta.

```powershell
$ErrorActionPreference = 'Stop'
$work = Join-Path $HOME ('GE155-AB-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
Write-Output $work
$repo = Join-Path $work 'installer'
$pin = '27fa78a7e9b1708c8d39ce152cbf233f91785006'
git clone --quiet --branch grok/groove-package-validator https://github.com/angelcraft/Groove-Builder.git $repo
if ($LASTEXITCODE) { throw 'Error al recuperar GE-155' }
git -C $repo checkout --quiet --detach $pin
if ($LASTEXITCODE -or (git -C $repo rev-parse HEAD) -ne $pin) { throw 'Revisión inesperada' }
function VerifyFile($path,$sha) {
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $path).Hash -ne $sha) { throw "SHA incorrecto: $path" }
}
$zip = "$HOME\Downloads\GE151-GE155-AB-1.2.0-validacion-local.zip"
VerifyFile $zip '0965fd6d6c76126327b90416ae12ee8ba45a5558f3a372b31de8c966e36689cd'
$kit = Join-Path $work 'kit'
Expand-Archive -LiteralPath $zip -DestinationPath $kit
$a = Join-Path $kit 'Custom-Remix-A.groove'
$b = Join-Path $kit 'Custom-Remix-B.groove'
VerifyFile $a 'bd70212d84c5c442d06ce0d3df6ff3f039057cf15cad4016ff35419130985ce4'
VerifyFile $b 'fb8e72aced4ef7065d3f1f46597ec00a25604f692cfb833efb3fc2413a70adf4'
$cli = Join-Path $repo 'tools\groove_install.py'
function GE155 {
    $json = py -3 $cli --json @args
    if ($LASTEXITCODE) { throw ($json -join [Environment]::NewLine) }
    $json | ConvertFrom-Json
}
$sd = Join-Path $work 'sd-simulada'
New-Item -ItemType Directory -Path $sd | Out-Null
```

## 2. Instalar sólo los paquetes y comprobar el árbol

```powershell
$invDir = Join-Path $work 'inventario'
if (Test-Path -LiteralPath (Join-Path $sd 'groove-diag')) { throw 'Raíz ya ocupada; conservarla' }
$inst = GE155 diag-install $a $b --sd $sd --inventory-dir $invDir
$inv = $inst.inventory
$inv | Set-Content "$work\ruta-inventario.txt"
if (-not (Test-Path -LiteralPath $inv) -or $inst.cleanup_pending) { throw 'Instalación pendiente de revisión' }
$s = GE155 diag-status --sd $sd --inventory $inv --inventory-dir $invDir
$s | ConvertTo-Json -Depth 8
if ($s.profile -ne 'correct' -or $s.gate.journal -or $s.gate.sentinel -or
    !$s.gate.mutex_file -or $s.problems.Count -or $s.inventory.missing.Count -or
    $s.inventory.mismatched.Count -or $s.inventory.ok.Count -ne 6) { throw 'Árbol incompleto' }
```

GE-155 asigna las ranuras por ID. A contiene RING y B contiene KAERU.
La raíz publicada contiene dos manifiestos, dos timelines, slots.json,
profile.txt y el mutex permanente. **Guardar el inventario original fuera de
la SD**. El JSON de estado no lo sustituye.

## 3. Restaurar

En el ensayo, ejecutar inmediatamente. Para retomar en otra ventana recuperar
$work, $sd, $invDir y $cli del mismo ensayo y volver a definir GE155.
El comando recoge los artefactos diagnósticos reconocidos en el PC y permite
retirarlos sólo después de cotejar la copia. Revisar el destino de recogida.

```powershell
$inv = Get-Content "$work\ruta-inventario.txt" -Raw
$inv = $inv.Trim()
$r = GE155 diag-uninstall --sd $sd --inventory $inv --inventory-dir $invDir --collect-dir "$work\recogida" --remove-collected-logs
$r | ConvertTo-Json -Depth 8
if ($r.cleanup_pending -or $r.kept.Count -or !$r.root_removed -or
    (Test-Path -LiteralPath (Join-Path $sd 'groove-diag'))) { throw 'Conservar evidencia; retirada incompleta' }
```

Si el programa se interrumpe, consultar diag-status con el mismo inventario.
Si informa journal pendiente, con la aplicación cerrada y sin otro instalador,
ejecutar `GE155 diag-recover --sd $sd --inventory-dir $invDir`, consultar estado
otra vez y decidir la retirada según el resultado. Si aparecen discrepancias,
guardar el informe y la copia. No borrar manualmente el mutex, journal o árbol.

## Uso futuro en una SD real

Sólo tras autorización expresa del motor activo. Usar un $work e inventario
nuevos para la tarjeta y conservar el ensayo del PC. Con la Switch completamente
apagada, verificar el volumen y el inventario vigente, la ausencia de groove-diag,
el respaldo comprobado de ExeFS/IPS/groove y la copia JKSV. Sustituir únicamente
la asignación y creación de sd-simulada por `$sd = 'E:\'` con la letra verificada.
Los pasos 2 y 3 sólo gestionan groove-diag. La copia/restauración del módulo
activo requiere su propio procedimiento y hash aprobado; GE-155 no respalda
subsdk4. Tras la retirada cotejar ExeFS, IPS y groove/ completos con sus hashes
iniciales, y comprobar el arranque habitual. Mientras falte autorización,
terminar el ensayo en el PC.
