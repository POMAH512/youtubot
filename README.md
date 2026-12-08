# youtubot

[English](README.en.md) | **Русский**

[![CI](https://github.com/POMAH512/youtubot/actions/workflows/ci.yml/badge.svg)](https://github.com/POMAH512/youtubot/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12-blue.svg)](pyproject.toml)
[![coverage](https://img.shields.io/badge/coverage-%E2%89%A580%25-brightgreen.svg)](https://github.com/POMAH512/youtubot/actions/workflows/ci.yml)

Ядро поиска/скачивания музыки с YouTube с двумя тонкими фронтендами:

| Компонент | Точка входа | Что делает |
|-----------|-------------|------------|
| **worker** | `youtubot-worker` | Следит за папками-каналами: находит `request.txt`, собирает волну из YouTube-Mix, пишет `playlist.txt` и докачивает отсутствующие треки в Opus/`.ogg` (радио-воркер). |
| **bot** | `youtubot-bot` | Telegram-адаптер: отвечает на запрос выбором треков (инлайн-кнопки, персональные очереди, обложки). |
| **cli** | `youtubot` | Разовый запуск: поиск и скачивание N треков в папку. |

Ядро (`config`, `library`, `search`, `download`, `urls`) **не зависит от Telegram** —
бот это лишь тонкий адаптер поверх него.

## Архитектура

```
                  ┌──────────────┐   request.txt    ┌────────────┐
  Telegram user ──►│ bot (адаптер) │───────────────►│            │
                  └──────────────┘                  │   worker   │──► playlist.txt
   web UI      ─────────────────── request.txt ──► │            │──► *.ogg (Opus)
                                                   └────────────┘   + known.txt
                                                        │
                                         ядро: search / download / library
```

Контракт воркера намеренно файловый: **что угодно**, положившее `request.txt`
с запросом в папку-канал, получает волну треков — бот, веб-морда или скрипт,
всё отвязано от логики скачивания.

## Быстрый старт

```bash
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[bot,dev]"     # без ",bot" если нужен только воркер
cp .env.example .env            # заполнить TELEGRAM_BOT_TOKEN и т.п.
```

Требуется **ffmpeg** и, для решения YouTube-подписей в yt-dlp, **deno** в `PATH`
(оба ставятся в Docker-образе). Пакет `yt-dlp-ejs` тянется как зависимость и
обеспечивает JS-решение подписей.

### Конфигурация (переменные окружения)

Где какой секрет должен лежать и как его получить — см. [`SECRETS.md`](SECRETS.md).

| Переменная | По умолчанию | Значение |
|------------|--------------|----------|
| `TELEGRAM_BOT_TOKEN` | — | Токен бота (только для bot). Хранить в `.env`. |
| `YOUTUBOT_DOWNLOADS_DIR` | `./downloads` | Корень загрузок. |
| `YOUTUBOT_MUSIC_DIRS` | `./downloads/pi:./downloads/pi-browser` | Папки для поиска `request.txt` (разделитель `os.pathsep`). |
| `YOUTUBOT_WEB_CHANNELS_ROOT` | `./downloads/web` | Персональные каналы — авто-подпапки. |
| `YTDLP_COOKIES` | `./cookies.txt` | Файл cookies для yt-dlp. |
| `YOUTUBOT_FALLBACK_QUERIES` | `зомб занят` | Пробуются по очереди, если запрос ничего не дал. |
| `YOUTUBOT_SELECT_COUNT` | `6` | Треков в волне (первый + N-1 случайных). |
| `YOUTUBOT_MAX_DURATION` | `420` | Максимальная длительность трека (с). |
| `YOUTUBOT_BOTBLOCK_COOLDOWN` | `1800` | Пауза после bot-check YouTube (с). |
| `YOUTUBOT_FFMPEG` / `YOUTUBOT_FFPROBE` | `ffmpeg`/`ffprobe` | Переопределение инструментов. |

## Использование

```bash
# разовое скачивание
youtubot "Егор Летов" -n 6 -o ./out

# воркер (следит за папками)
youtubot-worker

# telegram-бот
youtubot-bot
```

Контракт воркера на папку-канал:

- `request.txt` — вход: поисковый запрос.
- `playlist.txt` — выход: манифест волны — по одному **реальному базовому имени**
  скачанного файла в строке (без расширения). Названия нормализуются
  консервативно (`normalize_title`): буквы+цифры+пробелы, скобочные группы
  отбрасываются только целиком шумные; правило обязано совпадать с клиентом-радио
  побайтово.
- `known.txt` — локальная библиотека; совпавшие треки не скачиваются повторно.
- `*.ogg` — скачанные треки (Opus).

Полная спецификация протокола — [`docs/CONTRACT.md`](docs/CONTRACT.md):
атомарная запись запроса, формат манифеста ошибки, правила удаления, дедуп.

## Docker

```bash
cp .env.example .env
docker compose up --build -d
```

Два сервиса (`worker`, `bot`) из одного образа. `downloads/` — bind-том,
`cookies.txt` — read-only монтирование; секреты не попадают в образ.

## Тестирование

```bash
pip install -e ".[bot,dev]"
pytest --cov=youtubot --cov-report=term-missing
```

Покрытие — не ниже 80%, CI падает при снижении. Тесты не ходят в сеть и не
запускают внешние программы: вместо `yt-dlp`, `ffmpeg` и Telegram — заглушки.

## Разработка

```bash
make install   # editable install + dev-инструменты
make lint      # ruff check + ruff format --check
make fmt       # авто-формат
make test      # pytest
make cov       # pytest + покрытие (порог 80%)
```

### Соглашения

- Коммиты **атомарные**: одно логическое изменение на коммит.
- В теле — **почему**, а не «что»: первая строка краткая (императив), ниже — причина.

## Дисклеймер

Проект для личного использования. Скачивание контента с YouTube может нарушать
Условия использования YouTube; применяйте только к контенту, на скачивание
которого у вас есть право, на свой риск. Контент YouTube в репозиторий не
включён. `yt-dlp` используется как сторонняя зависимость (Unlicense).

## Лицензия

MIT — см. `LICENSE`.
