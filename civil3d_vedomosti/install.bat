@echo off
chcp 65001 >nul
rem Установка готового плагина "Ведомости RU" (без сборки) в автозагрузку Civil 3D 2025.
cd /d "%~dp0"
set BUNDLE=%APPDATA%\Autodesk\ApplicationPlugins\VedomostiRU.bundle
xcopy /e /i /y "bundle\VedomostiRU.bundle" "%BUNDLE%" >nul
echo Готово. Плагин установлен в:
echo   %BUNDLE%
echo Перезапустите Civil 3D 2025 и введите команду VED.
pause
