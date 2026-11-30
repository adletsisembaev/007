@echo off
chcp 65001 >nul
rem Установка плагина "Ведомости RU" в автозагрузку Civil 3D 2024 и 2025.
rem Права администратора не нужны — плагин ставится в профиль пользователя.
cd /d "%~dp0"
set BUNDLE=%APPDATA%\Autodesk\ApplicationPlugins\VedomostiRU.bundle
if exist "%BUNDLE%" rmdir /s /q "%BUNDLE%"
xcopy /e /i /y "bundle\VedomostiRU.bundle" "%BUNDLE%" >nul
if errorlevel 1 (
  echo Ошибка копирования. Закройте Civil 3D и запустите снова.
  pause
  exit /b 1
)
echo Готово. Плагин установлен в:
echo   %BUNDLE%
echo Перезапустите Civil 3D 2024 или 2025 и введите команду VED.
pause
