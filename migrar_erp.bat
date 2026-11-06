@echo off
echo === Migrando modulo ERP ===
cd /d "%~dp0"
call venv\Scripts\activate
python manage.py migrate erp
echo.
echo === Verificando sistema ===
python manage.py check
echo.
echo === Listo! Accede a http://127.0.0.1:8000/erp/ ===
pause
