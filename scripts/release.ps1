<#
.SYNOPSIS
Updates release metadata, checks and builds Scene, then publishes a GitHub release.
.DESCRIPTION
Start from a clean main branch synchronized with origin/main. A new version requires
bilingual changelog bullets in -NotesFile, unless its changelog heading already exists.
Authenticate GitHub CLI once with gh auth login before publishing.
.EXAMPLE
./scripts/release.ps1 -BumpPatch -NotesFile .\release-notes.md
.EXAMPLE
./scripts/release.ps1 -Version 2.6.0 -NotesFile .\release-notes.md -ValidateOnly
#>
[CmdletBinding()]
param(
    [string]$Version,
    [switch]$BumpPatch,
    [string]$NotesFile,
    [switch]$ValidateOnly
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root

function Invoke-Git([string[]]$Arguments) {
    $output = & git @Arguments
    if ($LASTEXITCODE -ne 0) { throw "git $($Arguments -join ' ') failed ($LASTEXITCODE)." }
    return ($output | Out-String).Trim()
}

function Read-Version {
    $match = [regex]::Match((Get-Content pyproject.toml -Raw), '(?m)^version = "(\d+\.\d+\.\d+)"\r?$')
    if (-not $match.Success) { throw 'Could not read the version from pyproject.toml.' }
    return $match.Groups[1].Value
}

if ($BumpPatch -and $Version) { throw 'Choose either -Version or -BumpPatch.' }
if (-not $BumpPatch -and -not $Version) { throw 'Pass -Version <x.y.z> or -BumpPatch.' }

$current = Read-Version
if ($BumpPatch) {
    $parts = $current.Split('.')
    $Version = '{0}.{1}.{2}' -f $parts[0], $parts[1], ([int]$parts[2] + 1)
}
if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw "Invalid version: $Version" }
$tag = "v$Version"
$changelog = Get-Content CHANGELOG.md -Raw
$headingPattern = "(?m)^## $([regex]::Escape($Version))\r?$"
$hasHeading = [regex]::IsMatch($changelog, $headingPattern)
if ($Version -ne $current -and -not $hasHeading -and -not $NotesFile) {
    throw "Provide -NotesFile with bilingual changelog bullets, or add ## $Version to CHANGELOG.md first."
}
if ($NotesFile -and -not (Test-Path -LiteralPath $NotesFile -PathType Leaf)) { throw "Notes file not found: $NotesFile" }
$notes = if ($NotesFile) { (Get-Content -LiteralPath $NotesFile -Raw).Trim() } else { $null }
if ($NotesFile -and -not $notes) { throw 'Notes file is empty.' }
if ($Version -ne $current -and [version]$Version -le [version]$current) { throw "Version $Version must be greater than current version $current." }
$releaseChangelog = $changelog
if ($Version -ne $current -and -not $hasHeading) {
    $releaseChangelog = [regex]::new('(?m)^## ').Replace($changelog, "## $Version`r`n`r`n$notes`r`n`r`n## ", 1)
}
$releaseNotes = [regex]::Match($releaseChangelog, "(?ms)^## $([regex]::Escape($Version))\r?\n(.*?)(?=^## |\z)").Groups[1].Value.Trim()
if (-not $releaseNotes) { throw "Changelog heading ## $Version has no notes." }

$ghCommand = Get-Command gh -ErrorAction SilentlyContinue
if (-not $ghCommand -and (Test-Path -LiteralPath "$env:ProgramFiles\GitHub CLI\gh.exe")) {
    $ghExe = "$env:ProgramFiles\GitHub CLI\gh.exe"
} elseif ($ghCommand) {
    $ghExe = $ghCommand.Source
} else {
    throw 'GitHub CLI (gh) is required. Install it and run gh auth login.'
}
$origin = Invoke-Git @('remote', 'get-url', 'origin')
$repoMatch = [regex]::Match($origin, 'github\.com[:/]([^/]+/[^/.]+?)(?:\.git)?$')
if (-not $repoMatch.Success) { throw "Cannot determine a GitHub repository from origin: $origin" }
$repo = $repoMatch.Groups[1].Value
Invoke-Git @('fetch', 'origin', '--tags') | Out-Null
if ((Invoke-Git @('branch', '--show-current')) -ne 'main') { throw 'Releases must start from the main branch.' }
if ((Invoke-Git @('status', '--porcelain'))) { throw 'Working tree must be clean before release.' }
Invoke-Git @('rev-parse', '--verify', 'origin/main') | Out-Null
$head = Invoke-Git @('rev-parse', 'HEAD')
$remoteHead = Invoke-Git @('rev-parse', 'origin/main')
if ($head -ne $remoteHead) {
    $parent = Invoke-Git @('rev-parse', 'HEAD^')
    $message = Invoke-Git @('log', '-1', '--pretty=%s')
    if ($Version -ne $current -or $parent -ne $remoteHead -or $message -ne "Release Scene $Version") {
        throw 'Local main must match origin/main before release. For a failed release push, keep the single clean Release Scene <version> commit on main and rerun.'
    }
}
& $ghExe auth status
if ($LASTEXITCODE -ne 0) { throw 'GitHub CLI is not authenticated. Run gh auth login.' }

$existingTag = (& git tag --list $tag | Out-String).Trim()
if ($existingTag -and $Version -ne $current) { throw "Tag $tag already exists; refusing to change its release contents." }
if ($ValidateOnly) {
    Write-Host "Preflight passed for $tag. No files, commits, tags, or releases were changed."
    exit 0
}

if ($Version -ne $current) {
    $pyproject = Get-Content pyproject.toml -Raw
    $pyproject = [regex]::Replace($pyproject, '(?m)^version = "' + [regex]::Escape($current) + '"\r?$', ('version = "' + $Version + '"'))
    Set-Content -LiteralPath pyproject.toml -Value $pyproject -NoNewline -Encoding utf8

    $initPath = 'src/pdf_presenter/__init__.py'
    $init = Get-Content $initPath -Raw
    $init = [regex]::Replace($init, '(?m)^__version__ = "' + [regex]::Escape($current) + '"\r?$', ('__version__ = "' + $Version + '"'))
    Set-Content -LiteralPath $initPath -Value $init -NoNewline -Encoding utf8

    $installer = Get-Content installer/PDFPresenter.iss -Raw
    $installer = [regex]::Replace($installer, '(?m)^  #define AppVersion "[^"]+"\r?$', ('  #define AppVersion "' + $Version + '"'))
    Set-Content -LiteralPath installer/PDFPresenter.iss -Value $installer -NoNewline -Encoding utf8
    foreach ($readme in @('README.md', 'README.ru.md')) {
        $content = Get-Content $readme -Raw
        $content = [regex]::Replace($content, '(?m)(верси[ия] |Version )\d+\.\d+\.\d+', { param($m) $m.Groups[1].Value + $Version }, [System.Text.RegularExpressions.RegexOptions]::IgnoreCase)
        $content = [regex]::Replace($content, 'Scene-Setup-\d+\.\d+\.\d+-x64\.exe', "Scene-Setup-$Version-x64.exe")
        Set-Content -LiteralPath $readme -Value $content -NoNewline -Encoding utf8
    }
    if (-not $hasHeading) {
        Set-Content -LiteralPath CHANGELOG.md -Value $releaseChangelog -NoNewline -Encoding utf8
    }
}

if (-not $existingTag -and $Version -ne $current) {
    Invoke-Git @('add', 'pyproject.toml', 'src/pdf_presenter/__init__.py', 'installer/PDFPresenter.iss', 'README.md', 'README.ru.md', 'CHANGELOG.md') | Out-Null
    Invoke-Git @('commit', '-m', "Release Scene $Version") | Out-Null
}

if ($existingTag) {
    $releaseCommit = Invoke-Git @('rev-parse', "$tag^{commit}")
    & git merge-base --is-ancestor $releaseCommit origin/main
    if ($LASTEXITCODE -ne 0) { throw "$tag is not in origin/main history; release recovery stopped." }
    Invoke-Git @('push', 'origin', $tag) | Out-Null
    $existingRelease = & $ghExe release view $tag --repo $repo --json tagName,assets 2>$null
    if ($LASTEXITCODE -eq 0) {
        $recoveryDir = Join-Path $env:TEMP ("scene-release-recovery-$Version-" + [guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Force -Path $recoveryDir | Out-Null
        & $ghExe release download $tag --repo $repo --dir $recoveryDir
        if ($LASTEXITCODE -ne 0) { throw "Could not download the existing release assets for verification: $tag" }
        $recoverySetup = Join-Path $recoveryDir "Scene-Setup-$Version-x64.exe"
        $recoveryChecksum = "$recoverySetup.sha256"
        if (-not (Test-Path $recoverySetup) -or -not (Test-Path $recoveryChecksum)) { throw "Existing release $tag is missing its installer or checksum; refusing to replace assets." }
        $recoveryHash = (Get-FileHash $recoverySetup -Algorithm SHA256).Hash.ToLowerInvariant()
        if ((Get-Content $recoveryChecksum -Raw).Trim() -ne "$recoveryHash  $(Split-Path -Leaf $recoverySetup)") { throw "Existing release $tag has a checksum mismatch." }
        Write-Host "Verified existing release $tag at $releaseCommit and its published installer checksum."
        exit 0
    }
    $setup = Join-Path $root "dist\Scene-Setup-$Version-x64.exe"
    $checksumFile = "$setup.sha256"
    if (-not (Test-Path $setup) -or -not (Test-Path $checksumFile)) { throw "Tag $tag exists but no local installer pair is available. Check out the release commit and rerun; no build was started." }
    $localHash = (Get-FileHash $setup -Algorithm SHA256).Hash.ToLowerInvariant()
    if ((Get-Content $checksumFile -Raw).Trim() -ne "$localHash  $(Split-Path -Leaf $setup)") { throw 'Local installer checksum does not match; refusing release recovery.' }
} else {
    $releaseCommit = $null
}

if (-not $existingTag) {
Write-Host 'Running repository checks...'
& .\.venv\Scripts\python.exe -m ruff check src tests scripts
if ($LASTEXITCODE -ne 0) { throw 'Ruff lint failed.' }
& .\.venv\Scripts\python.exe -m ruff format --check src tests scripts
if ($LASTEXITCODE -ne 0) { throw 'Ruff format check failed.' }
& .\.venv\Scripts\python.exe -m pytest -q
if ($LASTEXITCODE -ne 0) { throw 'Pytest failed.' }
& "$root\scripts\build_setup.ps1" -RebuildApp
if ($LASTEXITCODE -ne 0) { throw 'Installer build failed.' }
$setup = Join-Path $root "dist\Scene-Setup-$Version-x64.exe"
$checksumFile = "$setup.sha256"
if (-not (Test-Path $setup) -or -not (Test-Path $checksumFile)) { throw 'Installer or SHA-256 sidecar was not produced.' }
$expectedHash = (Get-FileHash $setup -Algorithm SHA256).Hash.ToLowerInvariant()
if ((Get-Content $checksumFile -Raw).Trim() -ne "$expectedHash  $(Split-Path -Leaf $setup)") { throw 'Installer checksum sidecar does not match the installer.' }
}

if (-not $existingTag) {
$releaseCommit = Invoke-Git @('rev-parse', 'HEAD')
Invoke-Git @('push', 'origin', 'main') | Out-Null
if ((Invoke-Git @('rev-parse', 'origin/main')) -ne $releaseCommit) { throw 'Pushed main does not resolve to the release commit.' }
}

if (-not $existingTag) {
    Invoke-Git @('tag', '-a', $tag, '-m', "Scene $Version") | Out-Null
}
$tagCommit = Invoke-Git @('rev-parse', "$tag^{commit}")
if ($tagCommit -ne $releaseCommit) { throw "$tag does not point to the pushed release commit." }
Invoke-Git @('push', 'origin', $tag) | Out-Null

$releaseNotesDir = Join-Path $env:TEMP ("scene-release-$Version-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $releaseNotesDir | Out-Null
$releaseNotesFile = Join-Path $releaseNotesDir 'notes.md'
Set-Content -LiteralPath $releaseNotesFile -Value $releaseNotes -Encoding utf8
$release = & $ghExe release view $tag --repo $repo --json tagName,assets 2>$null
if ($LASTEXITCODE -ne 0) {
    & $ghExe release create $tag $setup $checksumFile --repo $repo --verify-tag --title "Scene $Version" --notes-file $releaseNotesFile
    if ($LASTEXITCODE -ne 0) { throw "Release creation failed. Rerun the script to resume safely at $tag." }
} else {
    $existingNames = @((ConvertFrom-Json $release).assets | ForEach-Object name)
    $missing = @((Split-Path -Leaf $setup), (Split-Path -Leaf $checksumFile) | Where-Object { $_ -notin $existingNames })
    if ($missing.Count -gt 0) { throw "Existing release $tag is missing assets: $($missing -join ', '). Refusing to replace or mix artifacts; restore the release installer pair and rerun." }
}
$release = (& $ghExe release view $tag --repo $repo --json tagName,assets | ConvertFrom-Json)
$assetNames = @($release.assets | ForEach-Object name)
foreach ($name in @((Split-Path -Leaf $setup), (Split-Path -Leaf $checksumFile))) {
    if ($name -notin $assetNames) { throw "GitHub release $tag is missing asset $name." }
}
Write-Host "Published $tag at $releaseCommit with verified installer and checksum assets."
