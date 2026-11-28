# 평가 실험 일괄 실행 (Gemini 무료 한도를 고려해 순서대로). 각 스크립트는 중간 저장·이어하기 지원.
Set-Location (Split-Path $PSScriptRoot -Parent)
$env:PYTHONIOENCODING = "utf-8"
$env:PV_TEST = "1"
$py = ".\.venv\Scripts\python.exe"

& $py -u -X utf8 scripts\evaluate_vision.py   *> data\eval\log_vision.log
& $py -u -X utf8 scripts\redteam.py           *> data\eval\log_redteam.log
& $py -u -X utf8 scripts\judge_consistency.py *> data\eval\log_judge.log
# 난이도 검증: 사용자 AI는 로컬 모델(Ollama)로 — 평가 대상(사기범·감시)은 Gemini
$env:LOCAL_ROLES = "simulator"
& $py -u -X utf8 scripts\difficulty_eval.py   *> data\eval\log_difficulty.log
Write-Output "all evals done"
