$ErrorActionPreference = "Stop"
$py = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $py) { $py = Join-Path $env:LOCALAPPDATA "Python\bin\python.exe" }
if (-not (Test-Path $py)) {
    Write-Host "Không tìm thấy Python. Cài Python 3.11+ rồi chạy lại." -ForegroundColor Red
    exit 1
}
Write-Host "Dùng: $py" -ForegroundColor Cyan
& $py -m streamlit run app.py
