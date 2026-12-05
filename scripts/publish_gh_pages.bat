@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0\.."

echo ============================================
echo   Daily Ai - Aggiornamento e Pubblicazione
echo ============================================

python scripts\update_daily_ai.py
if errorlevel 1 (
    echo [ERRORE] Lo script Python ha restituito un errore.
    exit /b 1
)

for /f "delims=" %%i in ('git status --porcelain data\articles.json data\seen_ids.json data\releases.json index.html style.css app.js') do set CHANGED=1

if not defined CHANGED (
    echo [INFO] Nessuna modifica rilevata. Push non necessario.
    exit /b 0
)

for /f "tokens=1-3 delims=/:. " %%a in ("%DATE% %TIME%") do set TS=%DATE% %TIME%

git add data\articles.json data\seen_ids.json data\releases.json index.html style.css app.js
git commit -m "Auto-update Daily Ai: %TS%"
git push origin main

if errorlevel 1 (
    echo [ERRORE] Push su GitHub fallito. Verifica connessione e credenziali Git.
    exit /b 1
)

echo [OK] Daily Ai aggiornato e pubblicato su GitHub (Cloudflare Pages si aggiornera' in ~1 minuto).
endlocal
