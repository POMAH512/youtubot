# AGENTS.md — заметки по окружению и деплою (youtubot)

## Что это
Публичное ядро `youtubot` (поиск/скачивание с YouTube) + два тонких адаптера
(Telegram-бот, CLI) + воркер (файловый контракт `request.txt → .ogg`).
См. `README.md`. Бот `tg_request/tg.py` — архив, в git не коммитится.

## Разработка (локально, Windows)
```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[bot,dev]"
$env:PYTHONPATH = "$PWD\src"; .\.venv\Scripts\python -m pytest
.\.venv\Scripts\python -m ruff check src tests
```
`python-telegram-bot` — опциональный extra `[bot]`; без него импорт
`youtubot.adapters.telegram_bot` не резолвится (это нормально).

## Секреты
- `.env` и `cookies.txt` — только на машине, **в git не попадают** (см. `.gitignore`).
- `tg_request/` (архив старого бота-заказчика) — в `.gitignore`.
- Токены не хардкодим: `TELEGRAM_BOT_TOKEN` из окружения.

## Флаг «закачка с ютуба не работает»
При bot-check YouTube пишется файл-флаг `.ytdlp_blocked` (в `download.py`:
`mark_bot_block`/`clear_bot_block`/`cooldown_active`; env `YOUTUBOT_BOTBLOCK_COOLDOWN`,
по умолчанию 1800 с). Пока флаг свежий — `download_and_convert` возвращает `None`
и закачки пропускаются. Сброс — при первой успешной загрузке.

## Сервер
- Хост: `212.34.154.180`, пользователь `Roman`, SSH-порт `22`.
- Хост-ключ (ed25519): `SHA256:9v6ogCroz/42j2m6Lsr61Y8c1pT6FJTieON2ZMPzHVs`.
- `Roman` добавлен в группу `docker` (Docker работает без sudo). `sudo` у него нет.
- Системные `ffmpeg` (`/usr/bin/ffmpeg`) и `deno` (`/usr/local/bin/deno`) уже стоят.

### Как ходим на сервер (Windows PowerShell 5.1)
PowerShell ломает кавычки/скобки при вызове нативных exe. Правила:
- Команды на сервер — через `plink`:
  ```powershell
  & "C:\Program Files\PuTTY\plink.exe" -ssh -batch `
      -hostkey "SHA256:9v6ogCroz/42j2m6Lsr61Y8c1pT6FJTieON2ZMPzHVs" `
      -pw "<password>" Roman@212.34.154.180 'cd youtubot && ls -la'
  ```
  Удалённую строку передавать одной одинарной кавычкой, без вложенных двойных
  кавычек и круглых скобок (иначе bash получит битые аргументы).
- Файлы — через `pscp`, обязательно **`-P 22`** (по умолчанию pscp лезет на 55555):
  ```powershell
  & "C:\Program Files\PuTTY\pscp.exe" -P 22 -pw "<password>" `
      -hostkey "SHA256:9v6ogCroz/42j2m6Lsr61Y8c1pT6FJTieON2ZMPzHVs" `
      "Roman@212.34.154.180:youtubot/y.py" ".\_incoming\"
  ```

## Деплой (docker compose)
```bash
# на сервере, в ~/youtubot
docker compose up -d --build
docker compose logs -f worker
```
- Docker Compose **v2** ставится без root как CLI-плагин:
  `mkdir -p ~/.docker/cli-plugins && curl -fsSL
  https://github.com/docker/compose/releases/latest/download/docker-compose-linux-x86_64
  -o ~/.docker/cli-plugins/docker-compose && chmod +x ~/.docker/cli-plugins/docker-compose`.
  Старый `docker-compose` v1 (1.29.2) на пересоздании падает с `KeyError: 'ContainerConfig'` — не использовать.
- Образ собирается один, сервисов два (`worker`, `bot`). `downloads/` — bind-том,
  `cookies.txt` — read-only (entrypoint копирует в writable, т.к. yt-dlp перезаписывает cookiejar).
- `user: "1000:1000"` в compose обязателен: файлы на host принадлежат `Roman` (uid 1000).

### Переключение (cutover) с легаси
1. Бэкап: `tar czf ~/youtubot-backup-$(date +%F).tgz -C ~ youtubot`
2. Стоп: `pkill -f "python3 tg.py"; pkill -f "python3 y.py"; pkill -f "python3 pi.py"`
3. Убрать из crontab строку с `pi_keeper.sh` (`crontab -e`).
4. Удалить легаси: `you.py yotubot.py test.py api.py radio.py audioextract.py
   script_name.py *.bak*` и `ffmpeg/` (системный ffmpeg уже есть), старые логи.
5. `docker compose up --build -d`, смоук-тест: положить `request.txt` → дождаться `.ogg`.

### Обновление yt-dlp
Версия фиксируется на сборке образа (не автообновляется в рантайме). Раз в
неделю cron у `Roman` запускает `deploy/update.sh`: свежий пересбор образа
(`--pull` + `--build-arg CACHEBUST=$(date +%s)`) и пересоздание сервисов.
Crontab-строка: `0 4 * * 1 /home/Roman/youtubot/deploy/update.sh >> update.log 2>&1`.
