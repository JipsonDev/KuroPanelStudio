param(
    [ValidatePattern('^\d+\.\d+\.\d+$')]
    [string]$Version = "0.3.13",
    [switch]$LocalOnly,
    # Carpeta con paginas de muestra para calibrar la copia INT8 (mas rapida
    # en CPU) del modelo de mascara de texto. Sin ella solo se genera FP32.
    [string]$TextMaskCalibration = "",
    # No incluir la mascara de texto con IA (modelo GPL-3.0) en el instalador.
    [switch]$SkipTextSegmenter
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$gpuPython = Join-Path $projectRoot ".venv-gpu\Scripts\python.exe"
$cpuPython = Join-Path $projectRoot ".venv\Scripts\python.exe"
$python = if (Test-Path -LiteralPath $gpuPython) { $gpuPython } else { $cpuPython }

if (-not (Test-Path -LiteralPath $python)) {
    throw "No se encontro .venv-gpu ni .venv."
}

$versionPath = Join-Path $projectRoot "assets\build_version.json"
$versionInfoPath = Join-Path $projectRoot "assets\windows_version_info.txt"
$previousVersion = [IO.File]::ReadAllBytes($versionPath)
$previousVersionInfo = [IO.File]::ReadAllBytes($versionInfoPath)
$parts = $Version.Split('.')
$channel = if ($LocalOnly) { "local" } else { "github" }
$json = "{`n  `"version`": `"$Version`",`n  `"update_channel`": `"$channel`"`n}`n"
[IO.File]::WriteAllText($versionPath, $json, [Text.UTF8Encoding]::new($false))
$versionInfo = [IO.File]::ReadAllText($versionInfoPath)
$versionInfo = [regex]::Replace($versionInfo, 'filevers=\(\d+,\s*\d+,\s*\d+,\s*\d+\)', "filevers=($($parts[0]), $($parts[1]), $($parts[2]), 0)")
$versionInfo = [regex]::Replace($versionInfo, 'prodvers=\(\d+,\s*\d+,\s*\d+,\s*\d+\)', "prodvers=($($parts[0]), $($parts[1]), $($parts[2]), 0)")
$versionInfo = [regex]::Replace($versionInfo, "(StringStruct\(u'(?:FileVersion|ProductVersion)', u')\d+\.\d+\.\d+(')", "`${1}$Version`$2")
[IO.File]::WriteAllText($versionInfoPath, $versionInfo, [Text.UTF8Encoding]::new($false))

Push-Location $projectRoot
try {
    $segmenter = Join-Path $projectRoot "Models\comictextdetector_seg.onnx"
    $segmenterInt8 = Join-Path $projectRoot "Models\comictextdetector_seg_int8.onnx"
    if ($SkipTextSegmenter) {
        foreach ($model in @($segmenter, $segmenterInt8)) {
            if (Test-Path -LiteralPath $model) {
                Move-Item -LiteralPath $model -Destination "$model.excluded" -Force
            }
        }
    }
    else {
        $needsFp32 = -not (Test-Path -LiteralPath $segmenter)
        $needsInt8 = $TextMaskCalibration -and -not (Test-Path -LiteralPath $segmenterInt8)
        if ($needsFp32 -or $needsInt8) {
            & $python -m pip install --quiet onnx
            if ($LASTEXITCODE -ne 0) { throw "No se pudo instalar onnx para generar el modelo de mascara." }
            $exportArgs = @("-m", "scripts.export_text_segmenter")
            if ($TextMaskCalibration) { $exportArgs += @("--calibration", $TextMaskCalibration) }
            & $python @exportArgs
            if ($LASTEXITCODE -ne 0) { throw "No se pudo generar comictextdetector_seg.onnx." }
        }
    }
    & $python -m PyInstaller --noconfirm --clean "ManhuaSuiteEditor.spec"
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller termino con codigo $LASTEXITCODE."
    }
    # Without its library the app would quietly go back to the CPU.
    & $python -c "import sys, onnxruntime; sys.exit(0 if 'DmlExecutionProvider' in onnxruntime.get_available_providers() else 3)"
    if ($LASTEXITCODE -eq 0 -and -not (Test-Path -LiteralPath (Join-Path $projectRoot "dist\KuroPanelStudio\_internal\onnxruntime\capi\DirectML.dll"))) {
        throw "Falta DirectML.dll en la aplicacion compilada."
    }
    # ``build`` contains PyInstaller's intermediate EXE. It is not portable
    # and fails because its neighboring ``_internal`` runtime is deliberately
    # assembled only by COLLECT under ``dist``. Remove the tempting duplicate
    # so users can only launch the completed application.
    $temporaryBuild = Join-Path $projectRoot "build"
    if (Test-Path -LiteralPath $temporaryBuild) {
        $resolvedBuild = (Resolve-Path -LiteralPath $temporaryBuild).Path
        $resolvedRoot = (Resolve-Path -LiteralPath $projectRoot).Path.TrimEnd([IO.Path]::DirectorySeparatorChar)
        if (-not $resolvedBuild.StartsWith($resolvedRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
            throw "La carpeta temporal esta fuera del proyecto: $resolvedBuild"
        }
        Remove-Item -LiteralPath $temporaryBuild -Recurse -Force
    }
    Write-Host "Ejecutable listo en dist\KuroPanelStudio\KuroPanelStudio.exe"
}
finally {
    foreach ($model in @("Models\comictextdetector_seg.onnx", "Models\comictextdetector_seg_int8.onnx")) {
        $excluded = Join-Path $projectRoot "$model.excluded"
        if (Test-Path -LiteralPath $excluded) {
            Move-Item -LiteralPath $excluded -Destination (Join-Path $projectRoot $model) -Force
        }
    }
    Pop-Location
    [IO.File]::WriteAllBytes($versionPath, $previousVersion)
    [IO.File]::WriteAllBytes($versionInfoPath, $previousVersionInfo)
}
