# setup_private_main_img.ps1
# GPT Visual / Groove Engine — genera main.img en privado en el portátil Windows.
#
# Fijado al harness del PR #10. La imagen esperada es flatten(retail 494c35e7) =
# 87e4650afe8ec3c35c462a6ef3d20f3f818808c788815b6c456cc48853a5f722.
# La comprobacion de hashes es obligatoria; no hay flag para omitirla.
# No copia main, main.img ni dumps dentro de ningún checkout git.
# Compatible con Windows PowerShell 5.1 y py -3.
#
# Uso (PowerShell, en el checkout o con el script descargado):
#   powershell -ExecutionPolicy Bypass -File tools\windows\setup_private_main_img.ps1
#   powershell -ExecutionPolicy Bypass -File tools\windows\setup_private_main_img.ps1 -Checkout $PWD
#   powershell -ExecutionPolicy Bypass -File ...\setup_private_main_img.ps1 -MainPath "C:\ruta\exefs\main"
#
# Requisitos: Python 3.8+ (py -3). La imagen se escribe en %USERPROFILE%\GroovePrivate.

[CmdletBinding()]
param(
    [string]$MainPath = "",
    [string]$Checkout = "",
    [string]$PrivateDir = "",
    [string]$Python = "py"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$PinnedCommit = "68d18922d27f8b481fb65e6328c186e997ea89d9"  # overwritten in the follow-up pin commit
$RepoRawBase = "https://raw.githubusercontent.com/angelcraft/Groove-Builder/$PinnedCommit"

$RetailMainSha256 = "494c35e74dae893615980134f8be7673779f8d4b9eb9601e0f1b130d5ee1870e"
$RetailMainPrefix = "494c35e7"
$TitleId = "0100D9F01D474000"

$FlatImageSha256 = "87e4650afe8ec3c35c462a6ef3d20f3f818808c788815b6c456cc48853a5f722"
$FlatImageSize = 20971520
$RetailMainBytes = 10193918

# SHA-256 of the 68d1892 files (lowercase). Re-download if a local copy differs.
$PinnedFiles = @(
    @{ Rel = "tools/nso_flatten.py";              Sha256 = "c840fc0479776ae2b8362803a3a64e8d82674d63a01d1373532156b70b179204" }
    @{ Rel = "tools/spr_parse.py";                Sha256 = "3956fb7aae6e1fd8af076447c61cbb15ed6887e96d0297d5e8010d126df36579" }
    @{ Rel = "tests/emulation/spr_harness.py";    Sha256 = "e385a241d56254e0b53d558bae4945602a93c72f8fd20a3f61e336702308c6d4" }
    @{ Rel = "tests/emulation/test_spr_harness.py"; Sha256 = "139a5f96b3ce237a42e0e81ee393042c907a5497fdf3447ce60a8b191892964f" }
)

function Get-Sha256Lower([string]$Path) {
    return (Get-FileHash -Algorithm SHA256 -LiteralPath $Path).Hash.ToLowerInvariant()
}

function Test-PathUnder([string]$Child, [string]$Parent) {
    if ([string]::IsNullOrWhiteSpace($Child) -or [string]::IsNullOrWhiteSpace($Parent)) {
        return $false
    }
    $childFull = [System.IO.Path]::GetFullPath($Child).TrimEnd('\', '/')
    $parentFull = [System.IO.Path]::GetFullPath($Parent).TrimEnd('\', '/')
    if ($childFull.Equals($parentFull, [System.StringComparison]::OrdinalIgnoreCase)) {
        return $true
    }
    $prefix = $parentFull + [System.IO.Path]::DirectorySeparatorChar
    return $childFull.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)
}

function Get-DesktopRoots {
    $roots = New-Object System.Collections.Generic.List[string]
    foreach ($p in @(
        [Environment]::GetFolderPath("Desktop"),
        (Join-Path $env:USERPROFILE "Desktop"),
        (Join-Path $env:USERPROFILE "OneDrive\Desktop"),
        (Join-Path $env:USERPROFILE "OneDrive\Escritorio"),
        (Join-Path $env:USERPROFILE "Escritorio")
    )) {
        if ([string]::IsNullOrWhiteSpace($p)) { continue }
        if (-not (Test-Path -LiteralPath $p)) { continue }
        $full = [System.IO.Path]::GetFullPath($p)
        $dup = $false
        foreach ($e in $roots) {
            if ($e.Equals($full, [System.StringComparison]::OrdinalIgnoreCase)) { $dup = $true; break }
        }
        if (-not $dup) { $roots.Add($full) | Out-Null }
    }
    return $roots
}

function Find-RetailMain([string]$Explicit) {
    $hits = New-Object System.Collections.Generic.List[object]
    $seen = New-Object "System.Collections.Generic.HashSet[string]" ([StringComparer]::OrdinalIgnoreCase)

    function Add-Candidate([string]$Path, [string]$Origin) {
        if ([string]::IsNullOrWhiteSpace($Path)) { return }
        if (-not (Test-Path -LiteralPath $Path)) { return }
        $full = [System.IO.Path]::GetFullPath($Path)
        if (-not $seen.Add($full)) { return }
        $item = Get-Item -LiteralPath $full -ErrorAction Stop
        if ($item.PSIsContainer) { return }
        $sha = Get-Sha256Lower $full
        $hits.Add([pscustomobject]@{ Path = $full; Sha256 = $sha; Origin = $Origin }) | Out-Null
    }

    if (-not [string]::IsNullOrWhiteSpace($Explicit)) {
        if (-not (Test-Path -LiteralPath $Explicit)) {
            throw "No existe -MainPath: $Explicit"
        }
        Add-Candidate $Explicit "parametro -MainPath"
        if ($hits.Count -eq 1) {
            $only = $hits[0]
            if ($only.Sha256 -ne $RetailMainSha256) {
                throw "El fichero de -MainPath no es el main retail.`n  $($only.Path)`n  SHA-256 $($only.Sha256)`n  Esperado $RetailMainSha256 (prefijo $RetailMainPrefix). Un main de HoopDX u otro parche no sirve."
            }
            return $only
        }
    }

    $relKnown = Join-Path (Join-Path (Join-Path (Join-Path "sd-copy" "atmosphere") "contents") $TitleId) (Join-Path "exefs" "main")
    foreach ($desktop in Get-DesktopRoots) {
        Add-Candidate (Join-Path (Join-Path $desktop "groove-compat-t175u") $relKnown) "ruta prevista groove-compat-t175u"
        # Folders named GrooveCompat / groove-compat* on the Desktop (any depth 3).
        Get-ChildItem -LiteralPath $desktop -Directory -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -eq "GrooveCompat" -or $_.Name -like "groove-compat*" -or $_.Name -like "GrooveCompat*" } |
            ForEach-Object {
                Add-Candidate (Join-Path $_.FullName $relKnown) ("carpeta " + $_.Name)
                $exefsMains = Get-ChildItem -LiteralPath $_.FullName -Recurse -File -ErrorAction SilentlyContinue |
                    Where-Object { $_.Name -eq "main" -and $_.Directory.Name -eq "exefs" }
                foreach ($f in $exefsMains) {
                    Add-Candidate $f.FullName ("busqueda en " + $_.Name)
                }
            }
    }

    $already = @($hits | Where-Object { $_.Sha256 -eq $RetailMainSha256 })
    if ($already.Count -eq 0) {
        foreach ($desktop in Get-DesktopRoots) {
            # Cualquier exefs/main bajo el Escritorio (el respaldo puede tener otro nombre).
            Get-ChildItem -LiteralPath $desktop -Recurse -File -ErrorAction SilentlyContinue |
                Where-Object { $_.Name -eq "main" -and $_.Directory.Name -eq "exefs" } |
                ForEach-Object { Add-Candidate $_.FullName "exefs/main en el Escritorio" }
        }
    }

    $retail = @($hits | Where-Object { $_.Sha256 -eq $RetailMainSha256 })
    if ($retail.Count -eq 1) {
        return $retail[0]
    }
    if ($retail.Count -gt 1) {
        Write-Host "Varias copias retail identicas; se usa la primera:"
        $retail | ForEach-Object { Write-Host ("  " + $_.Path + "  (" + $_.Origin + ")") }
        return $retail[0]
    }

    $prefixHits = @($hits | Where-Object { $_.Sha256.StartsWith($RetailMainPrefix) })
    if ($prefixHits.Count -ge 1) {
        $msg = "Se encontro un main con prefijo $RetailMainPrefix pero el SHA-256 completo no coincide con el retail $RetailMainSha256."
        foreach ($h in $prefixHits) {
            $msg = $msg + "`n  " + $h.Sha256 + "  " + $h.Path
        }
        throw $msg
    }

    if ($hits.Count -ge 1) {
        $msg = "Se encontraron ficheros exefs\main, pero ninguno es el retail $RetailMainSha256 (prefijo $RetailMainPrefix). Un main de HoopDX u otro parche no sirve."
        foreach ($h in $hits) {
            $msg = $msg + "`n  " + $h.Sha256.Substring(0, 8) + "  " + $h.Path + "  (" + $h.Origin + ")"
        }
        throw $msg
    }

    throw @"
No se encontro el main retail en el Escritorio.
Buscado: carpetas GrooveCompat / groove-compat*, y
  Escritorio\groove-compat-t175u\sd-copy\atmosphere\contents\$TitleId\exefs\main
Pasa la ruta con -MainPath si el respaldo esta en otro sitio.
El SHA-256 debe ser exactamente:
  $RetailMainSha256
"@
}

function Test-PythonCmd([string[]]$Cmd) {
    try {
        if ($Cmd.Length -gt 1) {
            $ver = & $Cmd[0] $Cmd[1] -c "import sys; print(sys.version)" 2>$null
        } else {
            $ver = & $Cmd[0] -c "import sys; print(sys.version)" 2>$null
        }
        if ($LASTEXITCODE -eq 0 -and $ver) { return $true }
    } catch { }
    return $false
}

function Get-PythonExe([string]$Preferred) {
    $candidates = @()
    if (-not [string]::IsNullOrWhiteSpace($Preferred) -and $Preferred -ne "py") {
        $candidates += , @($Preferred)
    }
    $candidates += , @("py", "-3")
    $candidates += , @("python")
    $candidates += , @("python3")
    foreach ($c in $candidates) {
        $cmd = Get-Command $c[0] -ErrorAction SilentlyContinue
        if (-not $cmd) { continue }
        if (Test-PythonCmd $c) { return $c }
    }
    throw "No se encontro Python 3. Instala con: winget install -e --id Python.Python.3.13  (hace falta el lanzador 'py')."
}

function Invoke-Python($Py, [string[]]$PyArgs) {
    $all = @()
    if ($Py.Count -gt 1) { $all = $Py[1..($Py.Count - 1)] + $PyArgs } else { $all = $PyArgs }
    & $Py[0] @all
    if ($LASTEXITCODE -ne 0) {
        throw ("Python salio con codigo " + $LASTEXITCODE + ": " + ($Py + $PyArgs -join " "))
    }
}

function Install-HarnessFiles([string]$HarnessRoot, [string]$CheckoutPath) {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    foreach ($f in $PinnedFiles) {
        $relWin = $f.Rel.Replace("/", "\")
        $dest = Join-Path $HarnessRoot $relWin
        $destDir = Split-Path -Parent $dest
        if (-not (Test-Path -LiteralPath $destDir)) {
            New-Item -ItemType Directory -Path $destDir -Force | Out-Null
        }
        $ok = $false
        if (-not [string]::IsNullOrWhiteSpace($CheckoutPath)) {
            $src = Join-Path $CheckoutPath $relWin
            if (Test-Path -LiteralPath $src) {
                $srcSha = Get-Sha256Lower $src
                if ($srcSha -eq $f.Sha256) {
                    Copy-Item -LiteralPath $src -Destination $dest -Force
                    $ok = $true
                    Write-Host ("  Copia del checkout " + $f.Rel)
                } else {
                    Write-Host ("Hash distinto en el checkout para " + $f.Rel + "; no se usa esa copia.")
                }
            }
        }
        if (-not $ok -and (Test-Path -LiteralPath $dest)) {
            $have = Get-Sha256Lower $dest
            if ($have -eq $f.Sha256) { $ok = $true }
            else {
                Write-Host ("Hash distinto en copia previa de " + $f.Rel + "; se vuelve a obtener.")
            }
        }
        if (-not $ok) {
            $url = "$RepoRawBase/$($f.Rel)"
            Write-Host "Descargando $($f.Rel)  (commit $PinnedCommit)"
            Invoke-WebRequest -Uri $url -OutFile $dest -UseBasicParsing
        }
        $got = Get-Sha256Lower $dest
        if ($got -ne $f.Sha256) {
            throw "SHA-256 incorrecto para $($f.Rel): $got (esperado $($f.Sha256)). No hay omision de hashes."
        }
        Write-Host ("  OK " + $f.Rel + "  " + $got)
    }
}

function Add-GitExclude([string]$Repo, [string]$PrivateFull, [string]$ImageFull) {
    $gitDir = Join-Path $Repo ".git"
    if (-not (Test-Path -LiteralPath $gitDir)) {
        Write-Warning "No parece un checkout git: $Repo (no se toca .git/info/exclude)"
        return
    }
    $info = Join-Path $gitDir "info"
    if (-not (Test-Path -LiteralPath $info)) {
        New-Item -ItemType Directory -Path $info -Force | Out-Null
    }
    $exclude = Join-Path $info "exclude"
    if (-not (Test-Path -LiteralPath $exclude)) {
        New-Item -ItemType File -Path $exclude -Force | Out-Null
    }
    $lines = @(
        "# Groove Engine — imagen privada local (no versionar)",
        "main.img",
        "**/main.img",
        "GroovePrivate/"
    )
    $existing = @(Get-Content -LiteralPath $exclude -ErrorAction SilentlyContinue)
    $toAdd = @()
    foreach ($line in $lines) {
        $found = $false
        foreach ($e in $existing) {
            if ($e -eq $line) { $found = $true; break }
        }
        if (-not $found) { $toAdd += $line }
    }
    if ($toAdd.Count -gt 0) {
        Add-Content -LiteralPath $exclude -Value $toAdd
        Write-Host "Actualizado $exclude"
    } else {
        Write-Host ".git/info/exclude ya ignoraba main.img / GroovePrivate"
    }
    if (Test-PathUnder $ImageFull $Repo) {
        throw "La imagen $ImageFull quedaria DENTRO del checkout $Repo. Abortado; no se copia main.img al repo."
    }
}

# --- main -----------------------------------------------------------------

Write-Host "=== Groove Engine: imagen privada main.img (commit $PinnedCommit) ==="
Write-Host "Este script no sube, no comparte y no copia el ejecutable a un checkout git."

if ([string]::IsNullOrWhiteSpace($PrivateDir)) {
    $PrivateDir = Join-Path $env:USERPROFILE "GroovePrivate"
}
$PrivateDir = [System.IO.Path]::GetFullPath($PrivateDir)
$HarnessRoot = Join-Path $PrivateDir "harness"
$ImagePath = Join-Path $PrivateDir "main.img"

if (-not [string]::IsNullOrWhiteSpace($Checkout)) {
    $Checkout = [System.IO.Path]::GetFullPath($Checkout)
    if (-not (Test-Path -LiteralPath $Checkout)) {
        throw "No existe -Checkout: $Checkout"
    }
    if ((Test-PathUnder $PrivateDir $Checkout) -or (Test-PathUnder $ImagePath $Checkout)) {
        throw "La carpeta privada $PrivateDir no puede estar dentro del checkout $Checkout."
    }
}

New-Item -ItemType Directory -Path $HarnessRoot -Force | Out-Null
Write-Host "Carpeta privada: $PrivateDir"

$found = Find-RetailMain $MainPath
Write-Host ("main retail: " + $found.Path)
Write-Host ("SHA-256:     " + $found.Sha256 + "  (" + $found.Origin + ")")
if ($found.Sha256 -ne $RetailMainSha256) {
    throw "El main no es el retail esperado."
}

Install-HarnessFiles $HarnessRoot $Checkout

$Py = Get-PythonExe $Python
Write-Host ("Python: " + ($Py -join " "))
Write-Host "Instalando lz4 y unicorn (pip)..."
Invoke-Python $Py @("-m", "pip", "install", "--user", "lz4", "unicorn")

$skipFlatten = $false
$flatten = Join-Path $HarnessRoot (Join-Path "tools" "nso_flatten.py")
$foundItem = Get-Item -LiteralPath $found.Path
if ($foundItem.Length -ne $RetailMainBytes) {
    throw ("Tamano del main retail: {0} (esperado {1})" -f $foundItem.Length, $RetailMainBytes)
}
if (Test-Path -LiteralPath $ImagePath) {
    $existing = Get-Item -LiteralPath $ImagePath
    if ($existing.Length -eq $FlatImageSize) {
        $existSha = Get-Sha256Lower $ImagePath
        if ($existSha -eq $FlatImageSha256) {
            Write-Host "main.img ya es valido; no se borra ni se regenera."
            Write-Host "main.img OK  $FlatImageSize bytes  $existSha"
            $skipFlatten = $true
        }
    }
}
if (-not $skipFlatten) {
    $tmpImage = Join-Path $PrivateDir "main.img.partial"
    if (Test-Path -LiteralPath $tmpImage) {
        Remove-Item -LiteralPath $tmpImage -Force
    }
    Write-Host "Generando main.img (fuera de cualquier checkout; la copia previa no se borra si el flatten falla)..."
    Invoke-Python $Py @($flatten, $found.Path, "-o", $tmpImage)
    if (-not (Test-Path -LiteralPath $tmpImage)) {
        throw "nso_flatten.py no escribio $tmpImage"
    }
    $imgItem = Get-Item -LiteralPath $tmpImage
    if ($imgItem.Length -ne $FlatImageSize) {
        Remove-Item -LiteralPath $tmpImage -Force
        throw "Tamaño de main.img: $($imgItem.Length) (esperado $FlatImageSize)"
    }
    $imgSha = Get-Sha256Lower $tmpImage
    if ($imgSha -ne $FlatImageSha256) {
        Remove-Item -LiteralPath $tmpImage -Force
        throw "SHA-256 de main.img: $imgSha (esperado $FlatImageSha256). La comprobacion es obligatoria; no hay flag para omitirla."
    }
    Move-Item -LiteralPath $tmpImage -Destination $ImagePath -Force
    Write-Host "main.img OK  $FlatImageSize bytes  $imgSha"
}

# Persistent user env + this session. setx does not update the current process.
$env:GE_MAIN_IMG = $ImagePath
setx GE_MAIN_IMG "$ImagePath" | Out-Null
Write-Host "GE_MAIN_IMG (sesion y usuario) = $ImagePath"

if (-not [string]::IsNullOrWhiteSpace($Checkout)) {
    Add-GitExclude $Checkout $PrivateDir $ImagePath
}

if (Test-PathUnder $ImagePath $HarnessRoot) {
    throw "La imagen no debe quedar dentro de harness/."
}

Write-Host "Ejecutando test_spr_harness.py..."
Push-Location $HarnessRoot
try {
    $test = Join-Path $HarnessRoot (Join-Path "tests" (Join-Path "emulation" "test_spr_harness.py"))
    Invoke-Python $Py @($test, "-v")
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "Listo. GPT Visual puede usar el harness con:"
Write-Host "  `$env:GE_MAIN_IMG = `"$ImagePath`""
Write-Host "  (ya queda fijo para nuevas terminales vía setx)"
Write-Host "No subas ni copies $ImagePath al repositorio."
Write-Host "Backup de la partida en la Switch: JKSV, si llegais a probar en hardware (aun no autorizado)."
