@echo off
REM ============================================================================
REM  Windows : double-cliquez ce fichier pour generer le journal.
REM
REM  - Premiere utilisation : installe automatiquement ce qu'il faut (quelques
REM    minutes, connexion Internet necessaire). Les fois suivantes : immediat.
REM ============================================================================
chcp 65001 >nul
cd /d "%~dp0"

REM 1. Python est-il installe ? (lanceur "py" de python.org, sinon "python")
set "PY=py -3"
%PY% --version >nul 2>&1 || set "PY=python"
%PY% -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if errorlevel 1 (
  echo Python 3.11 ou plus recent n'est pas installe sur cet ordinateur.
  echo Installez-le depuis https://www.python.org/downloads/
  echo en cochant "Add python.exe to PATH", puis relancez.
  pause
  exit /b 1
)

REM 2. Environnement dedie (.venv), cree et installe au premier lancement, puis
REM    reinstalle automatiquement si la liste des dependances (pyproject.toml) change.
set "INSTALLER=0"
if not exist ".venv\pyproject.installe" set "INSTALLER=1"
if "%INSTALLER%"=="0" fc /b pyproject.toml ".venv\pyproject.installe" >nul 2>&1 || set "INSTALLER=1"
if "%INSTALLER%"=="1" (
  echo Installation des composants necessaires, premiere utilisation ou mise a jour...
  %PY% -m venv .venv || goto :echec
  call ".venv\Scripts\activate.bat"
  python -m pip install --quiet --upgrade pip
  python -m pip install --quiet -e . || goto :echec
  copy /y pyproject.toml ".venv\pyproject.installe" >nul
  echo Installation terminee.
  echo.
) else (
  call ".venv\Scripts\activate.bat"
)

REM 3. Generation (le script Python gere le choix du dossier et les messages).
python generer_journal.py
exit /b %errorlevel%

:echec
echo L'installation a echoue : verifiez la connexion Internet, puis relancez.
REM Supprime l'environnement incomplet pour repartir de zero au prochain essai.
rmdir /s /q .venv 2>nul
pause
exit /b 1
