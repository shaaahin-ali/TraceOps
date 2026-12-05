@echo off
title RootTrace Platform Launcher
echo ========================================================
echo          STARTING ROOTTRACE (BACKEND + FRONTEND)
echo ========================================================
echo.

cd /d "%~dp0"

echo [1/2] Launching FastAPI Backend on http://localhost:8000...
start "RootTrace Backend (FastAPI)" cmd /k "python run_backend.py"

timeout /t 2 >nul

echo [2/2] Launching Next.js Frontend on http://localhost:3000...
cd frontend
start "RootTrace Frontend (Next.js)" cmd /k "npm run dev"

echo.
echo ========================================================
echo  Both servers are launching in dedicated windows!
echo  - Backend API:  http://localhost:8000/api/docs
echo  - Web Platform: http://localhost:3000
echo ========================================================
timeout /t 5
