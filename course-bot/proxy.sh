#!/usr/bin/env bash
# Подключить бота к Telegram через второй сервер за границей (SSH-туннель).
# База с данными остаётся на этом сервере в РФ, через зарубежный идут только запросы к Telegram.
# Запуск на сервере с ботом: bash /opt/clining/course-bot/proxy.sh
set -e
APP=/opt/clining/course-bot
KEY=/root/.ssh/tg_proxy

read -r -p "IP-адрес зарубежного сервера: " IP </dev/tty
IP=$(echo "$IP" | tr -d '[:space:]')
if ! [[ "$IP" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]]; then
  echo "❌ Это не IP-адрес (нужно вида 85.193.12.34). Ничего не изменено, запустите заново."; exit 1
fi

mkdir -p /root/.ssh && chmod 700 /root/.ssh
[ -f "$KEY" ] || ssh-keygen -q -t ed25519 -N "" -f "$KEY"
echo "Сейчас один раз попросит пароль root от ЗАРУБЕЖНОГО сервера (символы не видны — это нормально):"
ssh-copy-id -i "$KEY.pub" -o StrictHostKeyChecking=accept-new "root@$IP"

cat > /etc/systemd/system/tgproxy.service <<UNIT
[Unit]
Description=SSH-туннель к Telegram через $IP
After=network-online.target
Wants=network-online.target

[Service]
ExecStart=/usr/bin/ssh -N -D 127.0.0.1:1080 -i $KEY -o ServerAliveInterval=20 -o ServerAliveCountMax=3 -o ExitOnForwardFailure=yes -o StrictHostKeyChecking=accept-new root@$IP
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable -q --now tgproxy
systemctl restart tgproxy
sleep 3

echo "Проверяю связь с Telegram через туннель..."
code=$(curl -s -o /dev/null -m 15 -w "%{http_code}" --socks5-hostname 127.0.0.1:1080 https://api.telegram.org || true)
if [ "$code" != "302" ] && [ "$code" != "200" ]; then
  echo "❌ Через туннель Telegram не отвечает (код $code). Проверьте IP и что зарубежный сервер включён."
  exit 1
fi

cd "$APP"
.venv/bin/pip install -q -r requirements.txt
if grep -q '^TG_PROXY=' .env; then
  sed -i 's#^TG_PROXY=.*#TG_PROXY=socks5://127.0.0.1:1080#' .env
else
  echo 'TG_PROXY=socks5://127.0.0.1:1080' >> .env
fi
systemctl restart coursebot
sleep 5
systemctl is-active -q coursebot && echo "✅ Готово! Бот работает через зарубежный сервер. Нажмите /start в боте." || journalctl -u coursebot -n 20 --no-pager
