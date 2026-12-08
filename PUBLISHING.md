# Публикация репозитория (чек-лист)

Сейчас репозиторий **приватный**. Перед переводом в public выполнить по порядку.

## 0. Предусловие: секреты
- [ ] Перевыпустить токены Telegram-бота (боевой светился в `docker logs` до фикса `httpx`).
      Обновить `~/youtubot/.env` на сервере → `docker compose up -d`.
- [ ] Убедиться, что `.env`, `cookies.txt`, `tg_request/`, `_incoming/` **не** в индексе
      (`git ls-files | grep -E '\.env|cookies'` → пусто).

## 1. История от `<notes-file>` — ✅ уже вычищено

> **Правило: локальные заметки для агента (`<notes-file>`) не коммитятся.** Держать в `.gitignore`.

Выполнено: `git-filter-repo --path <notes-file> --invert-paths` (HEAD `5ae2a0d`, 14 коммитов),
force-push, dependabot-ветки со старым blob удалены. Шаги ниже — для справки/повтора. Проверка:

```bash
git log --all --oneline -- <notes-file>          # пусто
git rev-list --all --objects | grep notes    # пусто
```

Переписать историю (выбрать один способ):

```bash
# A) filter-repo
git filter-repo --path <notes-file> --invert-paths
git push --force origin main

# B) или пересобрать историю с нуля (история не ценна):
#    git checkout --orphan clean && git rm -r --cached . \
#      && git add -A && git commit -m "Initial commit" \
#      && git branch -M clean main && git push -f origin main
```

- [x] dependabot-ветки на remote удалены (они несли старую историю):
      `dependabot/docker/python-3.14-slim`, `dependabot/github_actions/actions/checkout-7`,
      `dependabot/github_actions/actions/setup-python-7`.
- [x] Повторная проверка: `git log --all --oneline -- <notes-file>` → пусто;
      `git rev-list --all --objects | grep -iE 'notes|<SERVER_IP>'` → пусто.

## 2. Секрет-скан всей истории
- [ ] `gitleaks detect --source . -v` (или `gitleaks git -v`) — 0 утечек.
- [ ] Ручная подстраховка:
      `git log -p --all | grep -iE '<SERVER_IP>|SHA256:<HOSTKEY>|<BOT_TOKEN_PATTERN>|<PASSWORD_FRAGMENT>'` → пусто.

## 3. Переключение в public
- [ ] **Оговорка про GitHub:** после force-push старые объекты какое-то время остаются достижимыми
      по прямому SHA (до GC). Веток/PR со старым blob уже нет, но для 100% гарантии — пересоздать
      репозиторий или обратиться в GitHub Support. Оценить, критично ли это для hostkey/IP.
- [ ] `gh repo edit POMAH512/youtubot --visibility public --accept-visibility-change-consequences`
- [ ] Проверить на GitHub: description/topics на месте, CI зелёный, badges в README рендерятся.
- [ ] Прогнать `make lint && make test && make cov` локально (≥80%).

## 4. После публикации
- [ ] Ещё раз глазами пройти README (RU) и `README.en.md` на предмет приватных деталей.
- [ ] Убедиться, что в репо нет скриншотов/логов с токенами или адресами.
