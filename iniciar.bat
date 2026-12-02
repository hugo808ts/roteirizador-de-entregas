@echo off
cd /d "%~dp0"

where uv >nul 2>nul || (
  echo Instalando o uv...
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  set "PATH=%USERPROFILE%\.local\bin;%PATH%"
)

if not exist .venv\Scripts\python.exe (
  echo Preparando o ambiente pela primeira vez...
  uv venv --clear --python 3.14 || goto erro
  uv pip install --python .venv\Scripts\python.exe -r requirements.txt || goto erro
)

.venv\Scripts\python.exe -m streamlit run app.py
goto :eof

:erro
echo Falhou ao preparar o ambiente.
pause
