@echo off
rem Собирает HelixControl.exe из desktop.py. Нужен Python 3.10+ и интернет.
cd /d "%~dp0.."
python -m pip install --upgrade pyinstaller || goto :error
python -m pyinstaller --onefile --windowed --name HelixControl control/desktop.py || goto :error
echo.
echo Готово: dist\HelixControl.exe
pause
exit /b 0
:error
echo Сборка не удалась.
pause
exit /b 1
