# Serial Hub — Robô de testes (pytest + modo watch)
Set-Location $PSScriptRoot

if (-not (Test-Path ".venv")) {
  python -m venv .venv
}

& .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt -q

if ($args -contains "--watch") {
  python scripts/robot_watch.py @args
} elseif ($args -contains "--once") {
  python scripts/robot_watch.py --once
} else {
  Write-Host "Modo watch (padrao). Use --once para uma execucao so." -ForegroundColor Cyan
  python scripts/robot_watch.py @args
}
