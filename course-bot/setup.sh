#!/usr/bin/env bash
# Установка бота «Система записи» на чистый сервер Ubuntu одной командой.
# Запуск: bash <(curl -fsSL https://raw.githubusercontent.com/6syv422snb-sketch/clining/claude/pensive-ramanujan-ujvk5m/course-bot/setup.sh)
# Повторный запуск безопасен: обновит бота и позволит поменять настройки.
set -e
BRANCH=claude/pensive-ramanujan-ujvk5m
DIR=/opt/clining
APP="$DIR/course-bot"
SERVICE=coursebot

echo "== 1/5 Устанавливаю Python и git (1–2 минуты) =="
export DEBIAN_FRONTEND=noninteractive
apt-get update -y -qq
apt-get install -y -qq python3 python3-venv python3-pip git curl >/dev/null

echo "== 2/5 Скачиваю бота =="
if [ -d "$DIR/.git" ]; then
  git -C "$DIR" fetch -q origin "$BRANCH" && git -C "$DIR" reset -q --hard "origin/$BRANCH"
else
  git clone -q -b "$BRANCH" https://github.com/6syv422snb-sketch/clining.git "$DIR"
fi
cd "$APP"

echo "== 3/5 Настройки =="
[ -f .env ] || cp .env.example .env
getv() { grep -E "^$1=" .env | head -1 | cut -d= -f2-; }
setv() {
  python3 - "$1" "$2" <<'PY'
import sys, re
k, v = sys.argv[1], sys.argv[2]
p = '.env'; s = open(p, encoding='utf-8').read()
if re.search(r'(?m)^' + re.escape(k) + '=', s):
    s = re.sub(r'(?m)^' + re.escape(k) + r'=.*$', lambda m: k + '=' + v, s)
else:
    s += '\n' + k + '=' + v + '\n'
open(p, 'w', encoding='utf-8').write(s)
PY
}
ask() { # ask КЛЮЧ "Вопрос"
  local cur val hint=""
  cur=$(getv "$1"); [ -n "$cur" ] && hint=" [Enter — оставить: $cur]"
  read -r -p "$2$hint: " val </dev/tty
  val=$(echo "$val" | tr -d '[:space:]')
  [ -n "$val" ] && setv "$1" "$val"
  return 0
}
token_ok() { [[ "$1" =~ ^[0-9]{6,}:[A-Za-z0-9_-]{30,}$ ]]; }

cur=$(getv BOT_TOKEN)
if token_ok "$cur"; then
  read -r -p "Токен уже указан. Enter — оставить, или вставьте новый: " t </dev/tty
else
  t=""
fi
while ! token_ok "$(getv BOT_TOKEN)" || [ -n "$t" ]; do
  if [ -z "$t" ]; then
    read -r -p "Вставьте токен бота от @BotFather (вид 123456789:AAH...): " t </dev/tty
  fi
  t=$(echo "$t" | tr -d '[:space:]')
  if token_ok "$t"; then setv BOT_TOKEN "$t"; t=""; break
  else echo "  ✗ Это не похоже на токен. Скопируйте его в @BotFather → /mybots → бот → API Token."; t=""
  fi
done
ask ADMIN_IDS "Telegram ID админов через запятую"
ask PAY_URL_BASE "Ссылка на оплату тарифа «Самостоятельный» (можно позже)"
ask PAY_URL_PRO "Ссылка на оплату тарифа «С сопровождением» (можно позже)"
ask POLICY_URL "Ссылка на политику конфиденциальности (можно позже)"
ask CONSENT_URL "Ссылка на согласие на обработку ПД (можно позже)"
chmod 600 .env

echo "== 4/5 Устанавливаю библиотеки =="
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt
mkdir -p data

echo "== 5/5 Запускаю бота =="
cat > /etc/systemd/system/$SERVICE.service <<UNIT
[Unit]
Description=Telegram-бот «Система записи»
After=network-online.target
Wants=network-online.target

[Service]
WorkingDirectory=$APP
ExecStart=$APP/.venv/bin/python bot.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable -q $SERVICE
systemctl restart $SERVICE
sleep 6
if systemctl is-active -q $SERVICE; then
  echo
  echo "✅ Готово! Бот работает. Откройте его в Telegram и нажмите /start."
  echo "Поменять настройки: запустите эту же команду ещё раз."
  echo "Посмотреть логи: journalctl -u $SERVICE -n 50"
else
  echo
  echo "❌ Бот не запустился. Последние строки лога:"
  journalctl -u $SERVICE -n 30 --no-pager
fi
