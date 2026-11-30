# One-time setup for a fresh clone (the .venv folder is not in GitHub, so you make it).
# Run in PowerShell from the backend folder:
#     powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1

$ErrorActionPreference = "Stop"
Write-Host "Python version:" (python --version)   # use 3.11, 3.12 or 3.13

if (-not (Test-Path ".venv")) { python -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r requirements_ai.txt

if (-not (Test-Path ".env")) { Write-Host "WARNING: backend\.env is missing. See .env.ai.example" }
if (Test-Path "burnout_model.pkl") {
    & .\.venv\Scripts\python.exe train_persona.py
} else {
    Write-Host "burnout_model.pkl not found. Copy it here (or run train_model.py), then run: python train_persona.py"
}

Write-Host ""
Write-Host "Done. From now on, in each new terminal:"
Write-Host "    .\.venv\Scripts\Activate.ps1"
Write-Host "    python load_star.py            # once: creates the star schema"
Write-Host "    uvicorn main_ai:app --reload"
