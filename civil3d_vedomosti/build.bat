@echo off
chcp 65001 >nul
rem Сборка плагина "Ведомости RU" и установка в папку автозагрузки Civil 3D 2025.
rem Нужен .NET 8 SDK: https://dotnet.microsoft.com/download/dotnet/8.0

cd /d "%~dp0"
dotnet build -c Release
if errorlevel 1 (
  echo Ошибка сборки.
  pause
  exit /b 1
)

set BUNDLE=%APPDATA%\Autodesk\ApplicationPlugins\VedomostiRU.bundle
if not exist "%BUNDLE%\Contents" mkdir "%BUNDLE%\Contents"
copy /y "bundle\VedomostiRU.bundle\PackageContents.xml" "%BUNDLE%\" >nul
copy /y "bin\Release\net8.0-windows\VedomostiRU.dll" "%BUNDLE%\Contents\" >nul

echo.
echo Готово. Плагин установлен в:
echo   %BUNDLE%
echo Перезапустите Civil 3D 2025 и введите команду VED.
pause
