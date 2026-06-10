@echo off
rem Generate a ~32 MB digit-free payload.txt for case2 (deterministic, not committed).
set "OUT=%~dp0payload.txt"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$line='the quick brown fox jumps over the lazy dog while packing my box with five dozen liquor jugs';" ^
  "$sb=New-Object System.Text.StringBuilder;" ^
  "for($i=0;$i -lt 11000;$i++){[void]$sb.AppendLine($line)};" ^
  "$block=$sb.ToString();" ^
  "$fs=[System.IO.File]::CreateText('%OUT%');" ^
  "for($j=0;$j -lt 32;$j++){$fs.Write($block)};" ^
  "$fs.Close();" ^
  "Write-Host ('wrote %OUT% (' + (Get-Item '%OUT%').Length + ' bytes, digit-free)')"
