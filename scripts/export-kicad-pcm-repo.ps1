[CmdletBinding()]
param(
    [string]$OutputDir = "C:\Users\yatha\Desktop\VSD\KiCAD_prod_plugin",
    [string]$PluginSourceDir = "",
    [string]$Version = "1.0.0",
    [string]$BaseUrl = "",
    [string]$Identifier = "com.github.yatha.kicad-prod-plugin",
    [string]$MaintainerName = "yatha",
    [string]$MaintainerWeb = "https://github.com/yatha"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if (-not $PluginSourceDir) {
    $PluginSourceDir = Join-Path $PSScriptRoot "..\kicad_plugins\com_yatha_one_click_production"
}

function Convert-ToFileUrl {
    param([Parameter(Mandatory = $true)][string]$PathValue)

    $resolved = (Resolve-Path -LiteralPath $PathValue).Path
    $normalized = $resolved.Replace("\", "/")
    if ($normalized -match "^[A-Za-z]:/") {
        return "file:///$normalized"
    }
    return "file://$normalized"
}

function Ensure-Dir {
    param([Parameter(Mandatory = $true)][string]$PathValue)
    New-Item -ItemType Directory -Path $PathValue -Force | Out-Null
}

function Write-Utf8NoBomLf {
    param(
        [Parameter(Mandatory = $true)][string]$PathValue,
        [Parameter(Mandatory = $true)][string]$Content
    )

    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    $normalized = $Content -replace "`r`n", "`n"
    [System.IO.File]::WriteAllText($PathValue, $normalized, $utf8NoBom)
}

function New-UtcTimeString {
    return (Get-Date).ToUniversalTime().ToString("yyyy-MM-dd HH:mm:ss")
}

function Get-UnixTimestamp {
    return [int][DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
}

$resolvedSource = (Resolve-Path -LiteralPath $PluginSourceDir).Path
Ensure-Dir -PathValue $OutputDir
$resolvedOutput = (Resolve-Path -LiteralPath $OutputDir).Path

$requiredFiles = @("__init__.py", "plugin.py", "icon.png")
foreach ($file in $requiredFiles) {
    $candidate = Join-Path $resolvedSource $file
    if (-not (Test-Path -LiteralPath $candidate)) {
        throw "Missing required plugin file: $candidate"
    }
}

$base = $BaseUrl.Trim()
if (-not $base) {
    $base = Convert-ToFileUrl -PathValue $resolvedOutput
}
$base = $base.TrimEnd("/")

$pkgFileName = "one-click-production-$Version.zip"
$pkgPath = Join-Path $resolvedOutput $pkgFileName
$packagesPath = Join-Path $resolvedOutput "packages.json"
$repoPath = Join-Path $resolvedOutput "repository.json"

$tmpRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("kicad-pcm-build-" + [Guid]::NewGuid().ToString())
$payloadRoot = Join-Path $tmpRoot "payload"
$pluginsDir = Join-Path $payloadRoot "plugins"
$resourcesDir = Join-Path $payloadRoot "resources"

try {
    Ensure-Dir -PathValue $pluginsDir
    Ensure-Dir -PathValue $resourcesDir

    Copy-Item -LiteralPath (Join-Path $resolvedSource "__init__.py") -Destination (Join-Path $pluginsDir "__init__.py") -Force
    Copy-Item -LiteralPath (Join-Path $resolvedSource "plugin.py") -Destination (Join-Path $pluginsDir "plugin.py") -Force
    Copy-Item -LiteralPath (Join-Path $resolvedSource "icon.png") -Destination (Join-Path $pluginsDir "icon.png") -Force
    Copy-Item -LiteralPath (Join-Path $resolvedSource "icon.png") -Destination (Join-Path $resourcesDir "icon.png") -Force

    $metadataArchive = [ordered]@{
        '$schema' = "https://go.kicad.org/pcm/schemas/v1"
        name = "One Click Production"
        description = "Runs JLC toolkit, schematic PDF, and top/bottom 3D images in one click."
        description_full = "One click KiCad production flow for PCB projects: JLC toolkit generation using fabrication-toolkit-options.json, schematic PDF export, and 3D render export (TOP/BOT)."
        identifier = $Identifier
        type = "plugin"
        author = @{
            name = $MaintainerName
            contact = @{
                web = $MaintainerWeb
            }
        }
        maintainer = @{
            name = $MaintainerName
            contact = @{
                web = $MaintainerWeb
            }
        }
        license = "MIT"
        resources = @{
            homepage = $MaintainerWeb
        }
        tags = @("kicad", "production", "jlcpcb")
        versions = @(
            @{
                version = $Version
                status = "stable"
                kicad_version = "9.0"
                runtime = "swig"
                platforms = @("windows")
            }
        )
    }

    $metadataPath = Join-Path $payloadRoot "metadata.json"
    Write-Utf8NoBomLf -PathValue $metadataPath -Content ($metadataArchive | ConvertTo-Json -Depth 20)

    if (Test-Path -LiteralPath $pkgPath) {
        Remove-Item -LiteralPath $pkgPath -Force
    }
    Compress-Archive -Path (Join-Path $payloadRoot "*") -DestinationPath $pkgPath -CompressionLevel Optimal

    $pkgHash = (Get-FileHash -LiteralPath $pkgPath -Algorithm SHA256).Hash.ToLowerInvariant()
    $pkgSize = (Get-Item -LiteralPath $pkgPath).Length
    $installSize = (Get-ChildItem -Path $payloadRoot -File -Recurse | Measure-Object -Property Length -Sum).Sum

    $versionEntry = [ordered]@{
        version = $Version
        status = "stable"
        kicad_version = "9.0"
        runtime = "swig"
        platforms = @("windows")
        download_url = "$base/$pkgFileName"
        download_sha256 = $pkgHash
        download_size = $pkgSize
        install_size = $installSize
    }

    $metadataRepo = [ordered]@{}
    foreach ($k in $metadataArchive.Keys) {
        $metadataRepo[$k] = $metadataArchive[$k]
    }
    $metadataRepo["versions"] = @($versionEntry)

    $packagesObject = [ordered]@{
        '$schema' = "https://gitlab.com/kicad/code/kicad/-/raw/master/kicad/pcm/schemas/pcm.v1.schema.json#/definitions/PackageArray"
        packages = @($metadataRepo)
    }
    Write-Utf8NoBomLf -PathValue $packagesPath -Content ($packagesObject | ConvertTo-Json -Depth 20)

    $packagesHash = (Get-FileHash -LiteralPath $packagesPath -Algorithm SHA256).Hash.ToLowerInvariant()
    $ts = Get-UnixTimestamp
    $utc = New-UtcTimeString

    $repoObject = [ordered]@{
        '$schema' = "https://gitlab.com/kicad/code/kicad/-/raw/master/kicad/pcm/schemas/pcm.v1.schema.json#/definitions/Repository"
        name = "yatha KiCad Production Plugins"
        maintainer = @{
            name = $MaintainerName
            contact = @{
                web = $MaintainerWeb
            }
        }
        packages = @{
            url = "$base/packages.json"
            sha256 = $packagesHash
            update_time_utc = $utc
            update_timestamp = $ts
        }
    }
    Write-Utf8NoBomLf -PathValue $repoPath -Content ($repoObject | ConvertTo-Json -Depth 20)

    $readmePath = Join-Path $resolvedOutput "README.md"
    $readmeLines = @(
        '# KiCad PCM Repository - One Click Production',
        '',
        'This folder contains a KiCad custom repository for Plugin and Content Manager (PCM).',
        '',
        'Files:',
        '- repository.json',
        '- packages.json',
        "- $pkgFileName",
        '',
        'Current base URL:',
        "- $base",
        '',
        'Usage in KiCad:',
        '1. Open Plugin and Content Manager.',
        '2. Click Manage.',
        '3. Add repository URL pointing to repository.json.',
        '',
        'If you publish this folder to GitHub Pages or raw GitHub URLs, rerun:',
        '',
        ("powershell -ExecutionPolicy Bypass -File scripts\export-kicad-pcm-repo.ps1 -OutputDir `"" + $resolvedOutput + "`" -BaseUrl `"https://your-host/path`"")
    )
    ($readmeLines -join [Environment]::NewLine) | Set-Content -LiteralPath $readmePath -Encoding Ascii

    Write-Host "PCM repository created:"
    Write-Host "  $repoPath"
    Write-Host "  $packagesPath"
    Write-Host "  $pkgPath"
}
finally {
    if (Test-Path -LiteralPath $tmpRoot) {
        Remove-Item -LiteralPath $tmpRoot -Recurse -Force
    }
}
