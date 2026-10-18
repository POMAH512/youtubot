# Секреты и переменные окружения (НЕ в git)

Реальные значения хранятся только на машине/сервере и **не коммитятся**. В репозитории —
только примеры (`.env.example`). Локальный хендбук `<notes-file>` (IP/hostkey/деплой) также
**никогда не коммитится** и лежит в `.gitignore`.

## Таблица

| Секрет | Где лежит | Как получить / сменить | Потребитель |
|---|---|---|---|
| `TELEGRAM_BOT_TOKEN` | `.env` (на сервере: `~/youtubot/.env`) | @BotFather → `/revoke` (или новый бот) → обновить `.env` → `docker compose up -d` | адаптер `bot` |
| `cookies.txt` (`YTDLP_COOKIES`) | `./cookies.txt` (на сервере: `~/youtubot/cookies.txt`, монтируется **read-only**) | экспорт куки из браузера с залогиненным YouTube-аккаунтом (формат Netscape) | `worker` / `download` (yt-dlp) |
| `YOUTUBOT_FALLBACK_QUERIES` | env / compose | список фолбэк-запросов поиска (по умолчанию «зомб занят») | `search` / `worker` |
| `YOUTUBOT_BOTBLOCK_COOLDOWN` | env / compose | секунды кулдауна при bot-check YouTube (по умолчанию 1800) | `download` |

Полный список переменных — в `README.md` / `README.en.md`.

## Как получить `cookies.txt`

1. Войти в YouTube в браузере.
2. Экспортировать куки в формате Netscape (расширение «Get cookies.txt» и аналоги).
3. Положить файл как `./cookies.txt` рядом с `docker-compose.yml` (в git **не** добавлять,
   `.gitignore` уже исключает).

## Проверки

```bash
git ls-files | grep -E '\.env|cookies'    # пусто
```

Перед переводом репозитория в public — чек-лист `PUBLISHING.md` (в частности `gitleaks detect`).
