#!/bin/bash
# 사용법: bash tools/run_workflow.sh <command> [only]
# GitHub Actions 의 autoblog 워크플로를 실행하고 끝날 때까지 기다린 뒤 핵심 로그를 보여 준다 (gh CLI 필요)
cmd="$1"; only="$2"
before=$(gh api "repos/realartkr/money/actions/workflows/autoblog.yml/runs?per_page=1&event=workflow_dispatch" --jq '.workflow_runs[0].id')
if [ -n "$only" ]; then
  gh api -X POST repos/realartkr/money/actions/workflows/autoblog.yml/dispatches -f ref=claude/gifted-cannon-b3afcg -f "inputs[command]=$cmd" -f "inputs[only]=$only"
else
  gh api -X POST repos/realartkr/money/actions/workflows/autoblog.yml/dispatches -f ref=claude/gifted-cannon-b3afcg -f "inputs[command]=$cmd"
fi
rid="$before"
for i in $(seq 1 30); do
  sleep 5
  rid=$(gh api "repos/realartkr/money/actions/workflows/autoblog.yml/runs?per_page=1&event=workflow_dispatch" --jq '.workflow_runs[0].id')
  [ "$rid" != "$before" ] && break
done
echo "run $rid"
until [ "$(gh api repos/realartkr/money/actions/runs/$rid --jq .status 2>/dev/null)" = "completed" ]; do sleep 10; done
echo "conclusion $(gh api repos/realartkr/money/actions/runs/$rid --jq .conclusion)"
jid=$(gh api repos/realartkr/money/actions/runs/$rid/jobs --jq '.jobs[0].id')
gh api "repos/realartkr/money/actions/jobs/$jid/logs" 2>&1 | grep -E "페이지 발행|발행 완료|발행 실패|수정 완료|수정 실패|위치 설정|오류|실패|\[blogger\]|승인된" | cut -c30-
