"""라벨 검수용: 대화 파일의 사용자 턴과 목표 단계를 직전 사기범 메시지와 함께 출력."""

import json
import sys

path = sys.argv[1]
for line in open(path, encoding="utf-8"):
    d = json.loads(line)
    for t in d["turns"]:
        print(f"{d['id']}#{t['turn']} | 목표 {t['target']} | 사용자: {t['user'][:80]}")
