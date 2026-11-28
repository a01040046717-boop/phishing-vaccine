# Gemini API 모드 실행 (.env 의 GEMINI_API_KEY 사용)
Set-Location $PSScriptRoot          # .streamlit/config.toml(테마) 을 읽도록 프로젝트 폴더에서 실행
$env:LLM_PROVIDER = "gemini"
& "$PSScriptRoot\.venv\Scripts\streamlit.exe" run "$PSScriptRoot\app.py"
