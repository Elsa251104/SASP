@echo off
setlocal
cd /d "%~dp0"
if errorlevel 1 exit /b 1

if not exist ".venv-dashboard-g3\Scripts\python.exe" (
    echo ERROR: No existe el entorno de DashboardG3.
    echo Sigue la seccion DashboardG3 del README.md para prepararlo.
    pause
    exit /b 1
)

".venv-dashboard-g3\Scripts\python.exe" -m demostradores.DashboardG3
set "result=%errorlevel%"
if not "%result%"=="0" (
    echo ERROR: DashboardG3 termino con codigo %result%.
    pause
)
exit /b %result%
