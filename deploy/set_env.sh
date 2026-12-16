#!/usr/bin/env bash
# EC2 서버에서 실행: 비밀값을 화면에 보이지 않게 입력받아 .env를 만들고 앱을 띄운다.
#   bash /opt/ai-board/deploy/set_env.sh
set -euo pipefail
cd /opt/ai-board

ask() {  # 이름, 숨김 여부
  local value
  if [ "$2" = "secret" ]; then read -r -s -p "$1: " value; echo; else read -r -p "$1: " value; fi
  printf '%s=%s\n' "$1" "$value"
}

umask 077
{
  ask MONGODB_URI secret
  ask GEMINI_API_KEY secret
  ask GEMINI_MODEL plain
  ask KURE_API_KEY secret
  echo "AGENT_DEADLINE_SEC=60"
  echo "AGENT_DAILY_LIMIT_PER_USER=30"
} > .env
echo ".env 저장 완료 (권한 600, Git에는 올라가지 않음)"

sudo docker compose up -d --build
echo "앱을 띄웠습니다. 상태 확인:"
sleep 5
curl -s http://localhost/healthz || echo "(아직 준비 중이면 30초 뒤 다시: curl http://localhost/healthz)"
