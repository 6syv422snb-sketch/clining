#!/usr/bin/env bash
# Установка бота «Система записи» на чистый сервер Ubuntu одной командой.
# Запуск: bash <(curl -fsSL https://raw.githubusercontent.com/6syv422snb-sketch/clining/claude/pensive-ramanujan-ujvk5m/course-bot/setup.sh)
set -e
BRANCH=claude/pensive-ramanujan-ujvk5m
DIR=/opt/clining

echo "== 1/4 Устанавливаю Docker и git (2–3 минуты) =="
if ! command -v docker >/dev/null 2>&1; then
  apt-get update -y
  apt-get install -y docker.io docker-compose-v2 git curl
fi
command -v git >/dev/null 2>&1 || apt-get install -y git

echo "== 2/4 Скачиваю бота =="
if [ -d "$DIR/.git" ]; then
  git -C "$DIR" pull --ff-only
else
  git clone -b "$BRANCH" https://github.com/6syv422snb-sketch/clining.git "$DIR"
fi
cd "$DIR/course-bot"

echo "== 3/4 Настройки =="
[ -f .env ] || cp .env.example .env
ask() { # ask КЛЮЧ "Вопрос"
  local cur; cur=$(grep -E "^$1=" .env | head -1 | cut -d= -f2-)
  local hint=""; [ -n "$cur" ] && hint=" [Enter — оставить: $cur]"
  read -r -p "$2$hint: " val </dev/tty
  [ -z "$val" ] && return 0
  if grep -qE "^$1=" .env; then
    python3 - "$1" "$val" <<'PY'
import sys,re
k,v=sys.argv[1],sys.argv[2]
p='.env'; s=open(p,encoding='utf-8').read()
s=re.sub(r'(?m)^'+re.escape(k)+r'=.*$', lambda m: k+'='+v, s)
open(p,'w',encoding='utf-8').write(s)
PY
  else echo "$1=$val" >> .env; fi
}
ask BOT_TOKEN "Вставьте токен бота от @BotFather"
ask ADMIN_IDS "Telegram ID админов через запятую"
ask PAY_URL_BASE "Ссылка на оплату тарифа «Самостоятельный» (можно позже)"
ask PAY_URL_PRO "Ссылка на оплату тарифа «С сопровождением» (можно позже)"
ask POLICY_URL "Ссылка на политику конфиденциальности (можно позже)"
ask CONSENT_URL "Ссылка на согласие на обработку ПД (можно позже)"

if ! grep -qE '^BOT_TOKEN=.+' .env; then
  echo "Токен не указан. Запустите команду ещё раз и вставьте токен."; exit 1
fi

echo "== 4/4 Запускаю бота =="
mkdir -p data
docker compose up -d --build
sleep 5
docker compose ps
echo
echo "Готово! Напишите боту /start."
echo "Поменять настройки: запустите эту же команду ещё раз."
echo "Логи: cd $DIR/course-bot && docker compose logs -f"
