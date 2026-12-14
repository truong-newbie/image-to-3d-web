$ErrorActionPreference = "Stop"

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$outputDir = Join-Path $repoRoot "character_pipeline\outputs\guide"
$bundlePath = Join-Path $outputDir "guide-colab-source.zip"
New-Item -ItemType Directory -Path $outputDir -Force | Out-Null
if (Test-Path -LiteralPath $bundlePath) {
    Remove-Item -LiteralPath $bundlePath -Force
}

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$stream = [System.IO.File]::Open($bundlePath, [System.IO.FileMode]::CreateNew)
$archive = [System.IO.Compression.ZipArchive]::new($stream, [System.IO.Compression.ZipArchiveMode]::Create, $false)
try {
    $roots = @(
        "character_pipeline",
        "web_app\frontend",
        "web_app\README.md",
        "tests\guide_state.test.mjs",
        "tests\test_guide_character.py"
    )
    foreach ($relativeRoot in $roots) {
        $absoluteRoot = Join-Path $repoRoot $relativeRoot
        if (-not (Test-Path -LiteralPath $absoluteRoot)) { continue }
        if ((Get-Item -LiteralPath $absoluteRoot).PSIsContainer) {
            $files = Get-ChildItem -LiteralPath $absoluteRoot -File -Recurse
        } else {
            $files = @(Get-Item -LiteralPath $absoluteRoot)
        }
        foreach ($file in $files) {
            $relative = $file.FullName.Substring($repoRoot.Length).TrimStart([char[]]@("\", "/")).Replace("\", "/")
            if ($relative -match '^character_pipeline/(assets|outputs)/' -or
                $relative -eq 'character_pipeline/colab_pipeline.ipynb' -or
                $relative -match '(^|/)(__pycache__|node_modules)(/|$)' -or
                $relative -match '\.(blend|blend1|pyc)$') { continue }
            [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
                $archive, $file.FullName, $relative, [System.IO.Compression.CompressionLevel]::Optimal
            ) | Out-Null
        }
    }
} finally {
    $archive.Dispose()
    $stream.Dispose()
}
Write-Output "Created Colab source bundle: $bundlePath"
