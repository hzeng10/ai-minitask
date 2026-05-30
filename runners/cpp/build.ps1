#!/usr/bin/env pwsh
# Build the C++ runner. Prefers MSVC `cl`, falls back to MinGW g++.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (Get-Command cl -ErrorAction SilentlyContinue) {
    Write-Host "Using MSVC..."
    & cl /std:c++17 /EHsc /O2 /Fe:runner.exe runner.cpp
} elseif (Get-Command g++ -ErrorAction SilentlyContinue) {
    Write-Host "Using MinGW g++..."
    & g++ -std=c++17 -O2 -static-libgcc -static-libstdc++ runner.cpp -o runner.exe
} else {
    Write-Error "neither cl.exe nor g++ found in PATH"
    exit 2
}
