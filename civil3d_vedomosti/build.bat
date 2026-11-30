@echo off
chcp 65001 >nul
rem Сборка плагина "Ведомости RU" (Civil 3D 2024 и 2025) и установка в автозагрузку.
rem Нужен .NET 8 SDK: https://dotnet.microsoft.com/download/dotnet/8.0

cd /d "%~dp0"
dotnet build -c Release
if errorlevel 1 (
  echo Ошибка сборки.
  pause
  exit /b 1
)
copy /y "bin\Release\net48\VedomostiRU.dll" "bundle\VedomostiRU.bundle\Contents\2024\" >nul
copy /y "bin\Release\net8.0-windows\VedomostiRU.dll" "bundle\VedomostiRU.bundle\Contents\2025\" >nul
call "%~dp0install.bat"
