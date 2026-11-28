# 로컬 모드 실행 (외부 API 없음) — Ollama 서버를 확인/실행한 뒤 앱을 띄운다.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot          # .streamlit/config.toml(테마) 을 읽도록 프로젝트 폴더에서 실행
$ollama = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe"
if (-not (Test-Path $ollama)) { $ollama = "ollama" }

$env:OLLAMA_NUM_PARALLEL = "2"     # 사기범·감시 에이전트 병렬 처리
$env:OLLAMA_KEEP_ALIVE = "30m"     # 모델을 메모리에 유지
try {
    Invoke-WebRequest -UseBasicParsing http://localhost:11434/api/version -TimeoutSec 3 | Out-Null
    Write-Host "Ollama 서버 실행 중"
} catch {
    Write-Host "Ollama 서버 시작..."
    Start-Process -WindowStyle Hidden $ollama -ArgumentList "serve"
    Start-Sleep -Seconds 5
}

$env:LLM_PROVIDER = "ollama"
& "$PSScriptRoot\.venv\Scripts\streamlit.exe" run "$PSScriptRoot\app.py"
