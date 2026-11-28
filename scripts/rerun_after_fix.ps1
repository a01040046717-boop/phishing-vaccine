# 약점 수정 후 재측정 (2026-11-26): 어려움 난이도 설계 변경 + 문자 분석 유형 체계 통일
# 이전 결과는 *_v2 로 보존하고 새로 측정한다. 실행 전 Ollama 를 켜 둘 것 (난이도 검증의 사용자 AI).
Set-Location (Split-Path $PSScriptRoot -Parent)
$env:PYTHONIOENCODING = "utf-8"
$env:PV_TEST = "1"
$py = ".\.venv\Scripts\python.exe"
$e = "data\eval"

# 1) 문자 분석: 새 유형 체계로 30장 재측정
foreach ($f in "vision_results.json", "vision_summary.json", "REPORT_vision.md") {
    if (Test-Path "$e\$f") { Move-Item -Force "$e\$f" ("$e\" + $f.Replace(".", "_v2.")) }
}
& $py -u -X utf8 scripts\evaluate_vision.py *> "$e\log_vision_v3.log"

# 2) 난이도: 어려움만 다시 (쉬움·보통은 프롬프트 변경 없음) — 이전 어려움 결과는 별도 보존
& $py -X utf8 -c "import json; p='$e/difficulty_results.json'.replace('\\','/'); d=json.load(open(p,encoding='utf-8')); old={k:v for k,v in d.items() if '-hard-' in k}; json.dump(old, open(p.replace('.json','_hard_v1.json'),'w',encoding='utf-8'), ensure_ascii=False, indent=2); d={k:v for k,v in d.items() if '-hard-' not in k}; json.dump(d, open(p,'w',encoding='utf-8'), ensure_ascii=False, indent=2); print('removed hard', len(old))"
$env:LOCAL_ROLES = "simulator"
$env:DIFF_REPS = "2"
& $py -u -X utf8 scripts\difficulty_eval.py *> "$e\log_difficulty_v2.log"

# 3) 실제 사기 문자 캡처(사용자 제공 5장) 평가
& $py -u -X utf8 scripts\evaluate_vision.py vision_real _real *> "$e\log_vision_real.log"

& $py -X utf8 scripts\summarize_results.py
Write-Output "rerun done"
