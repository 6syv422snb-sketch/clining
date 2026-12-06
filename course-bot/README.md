# Бот курса «Система записи · Метод «6 секунд»»

Telegram-бот воронки: согласие на обработку данных → подарок (чек-лист PDF) → 2 вопроса → прогрев из 7 сообщений → предложение курса со ссылкой на оплату в Skillspace.

## Что умеет

- Просит согласие на обработку персональных данных до сбора данных, отдельно спрашивает согласие на рассылку.
- Отдаёт подарок: `media/gift_6_sekund.pdf`.
- Задаёт 2 вопроса (кто вы, сколько клиентов из Instagram) и подстраивает ответ.
- Присылает прогрев по расписанию: история → мини-урок → цифры → предложение → ответы на возражения → напоминание о промокоде → последнее сообщение.
- Промокод действует 48 часов с момента предложения. После этого бот перестаёт его показывать.
- Кнопка «Я уже купила» останавливает продающие сообщения.
- Команды для участниц: `/course`, `/stop`, `/delete_me`, `/help`.
- Команды для админа: `/stats`, `/broadcast`, `/reload`, `/test_sequence`.
- Ссылка с меткой источника: `https://t.me/sistema_zapisi_bot?start=reels` — в `/stats` видно, откуда пришли люди (reels, taplink, stories…).

## Как поменять тексты

Все тексты лежат в файле **`content.yaml`**. Откройте его, поправьте нужное сообщение, сохраните и отправьте боту `/reload` (только с аккаунта админа). Код трогать не нужно.

Там же меняются задержки между сообщениями (`delay_minutes`: 1 день = 1440) и картинки (`image`, файл кладётся в папку `media`).

Проверить все сообщения прогрева разом: отправьте боту `/test_sequence`.

## Запуск на сервере

### 1. Создать бота

1. Откройте [@BotFather](https://t.me/BotFather) → `/newbot` → придумайте имя и ник (уже создан: `@sistema_zapisi_bot`).
2. Скопируйте токен вида `123456:ABC-...`.
3. Там же: `/setuserpic` — поставьте аватарку, `/setdescription` — короткое описание.

### 2. Арендовать сервер

Подойдёт самый простой VPS **в России** (данные пользователей по закону должны храниться в РФ): Timeweb Cloud, Selectel, Beget, REG.RU. Конфигурация: 1 CPU, 1 ГБ RAM, Ubuntu 24.04. Это примерно 200–400 ₽ в месяц.

### 3. Установить и запустить

**Быстрый способ — одна команда.** Подключитесь к серверу и вставьте:

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/6syv422snb-sketch/clining/claude/pensive-ramanujan-ujvk5m/course-bot/setup.sh)
```

Скрипт поставит Python, скачает бота в `/opt/clining`, спросит токен и ссылки и запустит бота как системную службу `coursebot` (сама перезапускается после сбоев и перезагрузки сервера). Docker не нужен: из России Docker Hub часто недоступен. Чтобы поменять настройки или обновить бота, запустите ту же команду ещё раз.

Управление ботом на сервере:

```bash
systemctl restart coursebot      # перезапуск после правки .env
journalctl -u coursebot -n 50    # последние строки лога
nano /opt/clining/course-bot/content.yaml   # тексты; потом /reload в боте
```

**Вручную через Docker** (если Docker Hub доступен):

Подключитесь к серверу по SSH и выполните. Если репозиторий приватный, git попросит логин GitHub и вместо пароля — токен доступа (GitHub → Settings → Developer settings → Personal access tokens).

```bash
apt update && apt install -y docker.io docker-compose-v2 git
git clone -b claude/pensive-ramanujan-ujvk5m https://github.com/6syv422snb-sketch/clining.git
cd clining/course-bot
cp .env.example .env
nano .env
```

В файле `.env` заполните:

| Поле | Что вписать |
|---|---|
| `BOT_TOKEN` | токен от BotFather |
| `ADMIN_IDS` | ваш Telegram ID (узнать у [@userinfobot](https://t.me/userinfobot)); несколько — через запятую |
| `PAY_URL_BASE`, `PAY_URL_PRO` | ссылки на оплату двух тарифов в Skillspace |
| `PRICE_BASE`, `PRICE_PRO` | цены тарифов |
| `POLICY_URL`, `CONSENT_URL` | ссылки на опубликованные политику и согласие |
| `PROMO_CODE`, `PROMO_DISCOUNT` | промокод (создайте такой же в Skillspace) и размер скидки |

Сохраните (`Ctrl+O`, `Enter`, `Ctrl+X`) и запустите:

```bash
docker compose up -d --build
```

Проверка: напишите боту `/start`. Логи:

```bash
docker compose logs -f
```

### 4. Обновление

После правки `content.yaml` на сервере — `/reload` в боте. После обновления кода:

```bash
git pull
docker compose up -d --build
```

## Где хранятся данные

`data/bot.db` — база SQLite с пользователями. Делайте копию раз в неделю:

```bash
cp data/bot.db ~/bot-backup-$(date +%F).db
```

## Важно

- Skillspace не сообщает боту об оплате, поэтому бот узнаёт о покупке только по кнопке «Я уже купила». Ссылки на закрытый канал и чат положите в первый урок на Skillspace.
- Перед запуском подайте уведомление в Роскомнадзор об обработке персональных данных и о трансграничной передаче (Telegram).
- Промокод из `.env` должен существовать в Skillspace, иначе он не сработает при оплате.

## Запуск без Docker (для разработки)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # заполнить
python bot.py
```
