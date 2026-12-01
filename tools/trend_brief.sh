#!/bin/bash
# 사용법: bash tools/trend_brief.sh [시간=24]
# GitHub 'trends' 브랜치에 쌓인 매시간 기록 + 지금 한 번 더 수집한 것을 모아 최근 N시간 이슈를 JSON 으로 출력
set -e
hours="${1:-24}"
dir="$(mktemp -d)"
cd "$(dirname "$0")/.."
if git fetch -q origin trends 2>/dev/null; then
  git archive origin/trends | tar -x -C "$dir"
fi
python3 tools/daum_trends.py snapshot "$dir/now.jsonl" >&2 || true
python3 tools/daum_trends.py report "$dir" "$hours"
echo
python3 tools/daum_trends.py brief "$dir" "$hours"
rm -rf "$dir"
