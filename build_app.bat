@echo off
setlocal enabledelayedexpansion
echo [*] Killing running Nexus processes...
taskkill /f /im Nexus.exe >nul 2>&1
echo [*] Cleaning previous build...
if exist dist rmdir /s /q dist
if exist build rmdir /s /q build

echo [*] Detecting Python environment paths (v1.0 Portable)...
for /f "delims=" %%i in ('python -c "import sys,os; print(os.path.join(sys.base_prefix, 'tcl'))"') do set "PYTHON_TCL=%%i"
for /f "delims=" %%i in ('python -c "import sys,os; print(os.path.join(sys.base_prefix, 'DLLs'))"') do set "PYTHON_DLLS=%%i"
for /f "delims=" %%i in ('python -c "import customtkinter,os; print(os.path.dirname(customtkinter.__file__))"') do set "CTK_PATH=%%i"

echo [+] TCL Path : %PYTHON_TCL%
echo [+] DLLs Path: %PYTHON_DLLS%
echo [+] CTK Path : %CTK_PATH%

echo [*] Starting PyInstaller Build (Nexus Control Edition)...
pyinstaller --noconfirm --clean Nexus.spec

if exist "dist\Nexus.exe" (
    echo [+] Build Complete! Nexus.exe generated successfully
    echo [*] Launching Nexus...
    start "" "dist\Nexus.exe"
) else (
    echo [!] Build Failed! Nexus.exe not found in dist/ folder
    echo [!] Please check the build output for errors
)
