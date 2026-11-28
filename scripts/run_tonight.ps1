# 검증 세트 확장 + 약점 수정 재측정 일괄 실행
#  1) 지금: 검증용 대화 생성 (평가 대상이 아니므로 한도가 남은 모델로 생성 — 사기범 3.5-flash, 사용자 AI 3.1-flash-lite)
#  2) 3.5-flash-lite 일일 한도가 풀리면: 감시 평가 v1/v2, 문자 분석 재측정, 어려움 난이도 재측정 (이전 실험과 같은 모델)
Set-Location (Split-Path $PSScriptRoot -Parent)
$env:PYTHONIOENCODING = "utf-8"
$env:PV_TEST = "1"
$py = ".\.venv\Scripts\python.exe"
$e = "data\eval"

# ---- 1) 검증용 대화 생성: 보통 16(빠진 3개 채움) + 어려움 16 = 32개
$env:LOCAL_ROLES = "scammer"            # 사기범은 로컬 모델 (Gemini 일일 한도 소진 대응)
$env:MODEL_SIMULATOR = "gemini-3.1-flash-lite"
& $py -u -X utf8 scripts\simulate.py --difficulties normal,hard --seed-offset 100 --sleep 2 --out "$e\dialogues_test.jsonl" *> "$e\log_simulate_test_v2.log"
Remove-Item Env:LOCAL_ROLES, Env:MODEL_SIMULATOR

# ---- 2) 3.5-flash-lite 한도 초기화 대기 (10분마다 확인, 최대 4시간)
for ($i = 0; $i -lt 24; $i++) {
    $out = & $py -X utf8 -c "import sys; sys.path.insert(0,'.'); from core import llm; llm.client().models.generate_content(model='gemini-3.5-flash-lite', contents='hi', config={'max_output_tokens':5}); print('READY')" 2>&1 | Out-String
    if ($out -match "READY") { break }
    Write-Output "$(Get-Date -Format HH:mm) 3.5-flash-lite 한도 대기 중"
    Start-Sleep -Seconds 600
}

# ---- 3) 감시 평가 (기존 58턴은 캐시 재사용, 새 턴만 평가)
$env:CRITERIA_VERSION = "v1"
& $py -u -X utf8 scripts\evaluate_monitor.py --model gemini-3.5-flash-lite --sleep 4 --data "$e\dialogues_test.jsonl" --tag v1_test *> "$e\log_v1_test_v2.log"
$env:CRITERIA_VERSION = "v2"
& $py -u -X utf8 scripts\evaluate_monitor.py --model gemini-3.5-flash-lite --sleep 4 --data "$e\dialogues_test.jsonl" --tag v2_test *> "$e\log_v2_test_v2.log"
Remove-Item Env:CRITERIA_VERSION

# ---- 4) 약점 수정 재측정 (문자 분석 유형 체계 + 어려움 난이도)
powershell -ExecutionPolicy Bypass -File scripts\rerun_after_fix.ps1
Write-Output "tonight done $(Get-Date -Format HH:mm)"
