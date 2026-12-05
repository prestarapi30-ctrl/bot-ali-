@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
title Registro AliExpress
cd /d "%~dp0"

rem Los parentesis de %ProgramFiles(x86)% rompen los bloques FOR: se guarda antes.
set "PF86=%ProgramFiles(x86)%"
set "SYS=%SystemRoot%\System32"

echo ============================================================
echo   Registro automatico de cuentas AliExpress
echo ============================================================
echo.
echo  Requisitos:
echo   - Nstbrowser ABIERTO (si no, se intenta abrir solo)
echo   - correos.txt con correos nuevos (1 por linea, cada uno vale 1 cuenta)
echo   - proxy.txt con proxies (cada cuenta consume uno)
echo   - Si sale un captcha: resuelvelo A MANO en la ventana del
echo     navegador (tienes 240s; el flujo sigue solo al desaparecer)
echo.
echo  Resultados:
echo   cuentas_aliexpress.txt  : correo:contrasena:NST_xxxx de cuentas OK
echo   bloqueados.txt          : correos con cuenta bloqueada
echo   registro.log            : el log completo de la ultima corrida
echo.

rem ------------------------------------------------------------- Python
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
    where python >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo [X] No encuentro Python en este ordenador.
    echo     Instalalo desde python.org ^(marca "Add to PATH"^) y vuelve a lanzar esto.
    pause
    exit /b 1
)

rem --------------------------------------------------------------- Node
where node >nul 2>nul
if errorlevel 1 (
    echo [X] No encuentro Node.js en este ordenador.
    echo     Instalalo desde nodejs.org y vuelve a abrir esta ventana.
    pause
    exit /b 1
)

rem ------------------------------------------- dependencias de Node
if not exist "node_modules\puppeteer-core" (
    echo [i] Primera vez en este equipo: instalando dependencias ^(npm install^)...
    call npm install
    if errorlevel 1 (
        echo [X] npm install fallo. Revisa la conexion e intentalo otra vez.
        pause
        exit /b 1
    )
)

rem ----------------------------------------------------------- .env
if not exist ".env" (
    if exist ".env.ejemplo" (
        copy ".env.ejemplo" ".env" >nul
        echo [i] He creado .env a partir de .env.ejemplo.
        echo     Rellena tus datos, guarda el archivo y vuelve a lanzar esto.
        start "" notepad ".env"
        pause
        exit /b 1
    )
    echo [X] Falta el archivo .env y tampoco esta .env.ejemplo.
    pause
    exit /b 1
)

rem ---------------------------------------------------------- Nstbrowser
set "NST="
for %%P in (
    "%ProgramFiles%\Nstbrowser\Nstbrowser.exe"
    "%ProgramW6432%\Nstbrowser\Nstbrowser.exe"
    "%PF86%\Nstbrowser\Nstbrowser.exe"
    "%LOCALAPPDATA%\Programs\Nstbrowser\Nstbrowser.exe"
    "%LOCALAPPDATA%\Nstbrowser\Nstbrowser.exe"
) do (
    if not defined NST if exist %%P set "NST=%%~P"
)

tasklist /FI "IMAGENAME eq Nstbrowser.exe" | "%SYS%\find.exe" /I "Nstbrowser.exe" >nul
if errorlevel 1 (
    if defined NST (
        echo [i] Abriendo Nstbrowser...
        start "" "!NST!"
        "%SYS%\timeout.exe" /t 12 /nobreak >nul
    ) else (
        echo [!] No encuentro Nstbrowser instalado en las rutas habituales.
        echo     Abrelo a mano ^(y espera a que el Agent conecte^) antes de seguir.
        pause
    )
)

rem ------------------------------------------- comprobacion del entorno
echo.
%PY% -I comprobar.py
if errorlevel 1 (
    echo.
    echo [X] Faltan cosas por resolver. Arreglalas y vuelve a lanzar esto.
    pause
    exit /b 1
)

echo.
set /p N=Cuantas cuentas crear? [enter = 1]:
if "%N%"=="" set N=1

echo.
%PY% -I -u auto_registro.py %N%
echo.
echo ============================ FIN ============================
pause
