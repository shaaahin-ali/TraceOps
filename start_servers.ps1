# RootTrace Unified Server Launcher
Write-Host "========================================================" -ForegroundColor Cyan
Write-Host "         STARTING ROOTTRACE (BACKEND + FRONTEND)        " -ForegroundColor Yellow
Write-Host "========================================================" -ForegroundColor Cyan

$RootPath = "c:\Users\shahi\TraceOps\roottrace"
$PythonPath = "C:\Users\shahi\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"

# 1. Start Backend in separate window
Write-Host "[1/2] Launching Backend on http://localhost:8000..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$RootPath\backend'; & '$PythonPath' -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload"

Start-Sleep -Seconds 2

# 2. Start Frontend in separate window
Write-Host "[2/2] Launching Frontend on http://localhost:3000..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$RootPath\frontend'; npm run dev"

Write-Host ""
Write-Host "========================================================" -ForegroundColor Cyan
Write-Host " Both servers are now running in separate windows!" -ForegroundColor Green
Write-Host " - Web Platform: http://localhost:3000" -ForegroundColor White
Write-Host " - Backend API:  http://localhost:8000/docs" -ForegroundColor White
Write-Host "========================================================" -ForegroundColor Cyan

