@echo off
title El Camaron Crudo - Servidor
chcp 65001 > nul
cd /d "%~dp0"

echo ===================================================
echo   Iniciando sistema - El Camarón Crudo
echo ===================================================
echo.

:: Verificar si MySQL está corriendo en el puerto 3307
netstat -ano | findstr :3307 > nul
if %errorlevel% neq 0 (
    echo [1/3] Iniciando servicio MySQL / MariaDB (XAMPP)...
    start "" /B "C:\Users\Amilc\xampp\mysql\bin\mysqld.exe" --defaults-file="C:\Users\Amilc\xampp\mysql\bin\my.ini" --standalone
    timeout /t 3 /nobreak > nul
) else (
    echo [1/3] MySQL ya se encuentra activo en puerto 3307.
)

:: Activar entorno virtual
echo [2/3] Activando entorno virtual Python...
call venv\Scripts\activate

:: Iniciar servidor Django
echo [3/3] Arrancando servidor Django en http://127.0.0.1:8000/ ...
echo.
echo ===================================================
echo   Servidor listo:
echo   - Tienda / Inicio : http://127.0.0.1:8000/
echo   - Módulo CRM      : http://127.0.0.1:8000/crm/
echo   - Módulo SCM      : http://127.0.0.1:8000/scm/
echo   - Módulo ERP      : http://127.0.0.1:8000/erp/
echo   - Panel Admin     : http://127.0.0.1:8000/panel-admin/
echo.
echo   Presiona CTRL + C para detener el servidor.
echo ===================================================
echo.

python manage.py runserver 0.0.0.0:8000
pause
