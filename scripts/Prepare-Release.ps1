param(
    [Parameter(Mandatory)][string]$Executable,
    [Parameter(Mandatory)][string]$Directory
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$repo = Split-Path $PSScriptRoot -Parent
$exe = (Resolve-Path -LiteralPath $Executable).Path
if (Test-Path -LiteralPath $Directory) { throw "Release staging path already exists: $Directory" }
$stage = (New-Item -Path $Directory -ItemType Directory).FullName
Copy-Item -LiteralPath $exe -Destination (Join-Path $stage 'Unity_Searcher.exe')
$files = 'README.md', 'README_ko.md', 'LICENSE', 'Mono.Cecil.dll', 'Mono.Cecil.LICENSE.txt'
Copy-Item -LiteralPath ($files | ForEach-Object { Join-Path $repo $_ }) -Destination $stage

$feed = 'https://dotnetcli.blob.core.windows.net/dotnet/release-metadata/10.0/releases.json'
$metadata = Invoke-RestMethod -Uri $feed -TimeoutSec 60
$version = $metadata.'latest-runtime'
if ($version -notmatch '^10\.0\.\d+$') { throw 'Expected a stable .NET 10 runtime.' }
$runtime = @($metadata.releases | Where-Object { $_.runtime.version -eq $version } |
    ForEach-Object { $_.runtime.files } | Where-Object { $_.name -eq 'dotnet-runtime-win-x64.zip' -and $_.rid -eq 'win-x64' })
if ($runtime.Count -ne 1 -or $runtime[0].hash -notmatch '^[a-f0-9]{128}$') {
    throw 'Could not identify and verify a unique Windows x64 .NET runtime archive.'
}
$url = [uri]$runtime[0].url
if ($url.Scheme -ne 'https' -or $url.Host -ne 'builds.dotnet.microsoft.com') {
    throw "Unexpected .NET runtime download origin: $url"
}

$tempZip = Join-Path ([IO.Path]::GetTempPath()) ('unity-searcher-dotnet-' + [guid]::NewGuid().ToString('N') + '.zip')
try {
    Invoke-WebRequest -Uri $url -OutFile $tempZip -TimeoutSec 120
    if ((Get-FileHash -LiteralPath $tempZip -Algorithm SHA512).Hash -ne $runtime[0].hash) {
        throw 'Microsoft runtime archive checksum did not match.'
    }
    $dotnetDir = Join-Path $stage 'dotnet'
    Expand-Archive -LiteralPath $tempZip -DestinationPath $dotnetDir
    foreach ($path in 'LICENSE.txt', 'ThirdPartyNotices.txt', "host/fxr/$version/hostfxr.dll",
        "shared/Microsoft.NETCore.App/$version/coreclr.dll") {
        if (!(Test-Path -LiteralPath (Join-Path $dotnetDir $path) -PathType Leaf)) {
            throw "Runtime archive is missing $path."
        }
    }
} finally {
    if (Test-Path -LiteralPath $tempZip -PathType Leaf) { Remove-Item -LiteralPath $tempZip }
}

$config = @{
    runtimeOptions = @{
        tfm = 'net10.0'
        rollForward = 'Disable'
        framework = @{ name = 'Microsoft.NETCore.App'; version = $version }
    }
}
$config | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $stage 'Unity_Searcher.runtimeconfig.json') -Encoding utf8
python (Join-Path $PSScriptRoot 'collect_notices.py') $stage
Write-Host "Staged Windows x64 with .NET Runtime $version"
