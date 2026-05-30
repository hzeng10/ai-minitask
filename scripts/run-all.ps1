#!/usr/bin/env pwsh
# Dispatch by $env:RUNNER (default: python) to the appropriate language runner.
#
# Usage:
#   .\scripts\run-all.ps1 -Task <task-id> -Solution <solution-dir> [-Runner python|go|java|cpp|rust] [-- extra args]

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Task,
    [Parameter(Mandatory = $true)][string]$Solution,
    [string]$Runner,
    [Parameter(ValueFromRemainingArguments = $true)]$Rest
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Push-Location $RepoRoot
try {
    if (-not $Runner) { $Runner = $env:RUNNER }
    if (-not $Runner) { $Runner = "python" }

    switch ($Runner.ToLower()) {
        { $_ -in "python", "python3" } {
            & python runners\python\runner.py --solution $Solution --task $Task @Rest
        }
        "go" {
            if (-not (Test-Path "runners\go\runner.exe")) {
                Write-Host "[run-all] building Go runner..."
                Push-Location runners\go
                & go build -o runner.exe ./...
                Pop-Location
            }
            & runners\go\runner.exe --solution $Solution --task $Task @Rest
        }
        "java" {
            if (-not (Test-Path "runners\java\runner.jar")) {
                Write-Host "[run-all] building Java runner..."
                & runners\java\build.ps1
            }
            & java -jar runners\java\runner.jar --solution $Solution --task $Task @Rest
        }
        "cpp" {
            if (-not (Test-Path "runners\cpp\runner.exe")) {
                Write-Host "[run-all] building C++ runner..."
                & runners\cpp\build.ps1
            }
            & runners\cpp\runner.exe --solution $Solution --task $Task @Rest
        }
        "rust" {
            if (-not (Test-Path "runners\rust\target\release\runner.exe")) {
                Write-Host "[run-all] building Rust runner..."
                Push-Location runners\rust
                & cargo build --release
                Pop-Location
            }
            & runners\rust\target\release\runner.exe --solution $Solution --task $Task @Rest
        }
        default {
            Write-Error "unknown -Runner: $Runner (expected python|go|java|cpp|rust)"
            exit 2
        }
    }
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
