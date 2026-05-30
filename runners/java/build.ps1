#!/usr/bin/env pwsh
# Build the Java runner. Requires JDK 21.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$javaVer = (javac -version 2>&1).ToString().Split(' ')[1]
$major = $javaVer.Split('.')[0]
if ($major -ne "21") {
    Write-Warning "this runner is tested against JDK 21, found $major"
}

if (Test-Path build) { Remove-Item -Recurse -Force build }
New-Item -ItemType Directory -Path build | Out-Null

$sources = Get-ChildItem -Path src -Recurse -Filter *.java | ForEach-Object FullName
& javac --release 21 -d build @sources
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Set-Content -Path build\manifest.mf -Value "Main-Class: com.aiminitask.runner.Main`n"
& jar cfm runner.jar build\manifest.mf -C build com
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "built: $((Resolve-Path runner.jar).Path)"
