# FPLC в облаке

## Что где живёт

| Часть | Где | Переживает выключение ПК |
|---|---|---|
| Сайт | GitHub Pages, `https://temajmix.github.io/fplc/` | да |
| Сбор лотов + сводка каждый час | GitHub Actions, `.github/workflows/hourly.yml` | да |
| База между запусками | `actions/cache` (SQLite) | да, пока жив кэш |
| Интерактивный бот | локально, `bot.bat` / Startup | нет |
| Алерты | локально, `src.alerts` в `run_once.bat` | нет |

## Как работает часовой workflow

1. `actions/checkout` — код из `master`.
2. `actions/cache` — восстанавливает `data/market.db` из последнего кэша.
3. `python -m src.crawl --all` — снимает 5 категорий (Roblox иногда отдаёт 404
   с зарубежного IP, тогда остаётся 4).
4. `python -m src.site` — генерирует статический сайт.
5. `peaceiris/actions-gh-pages` — публикует сайт в ветку `gh-pages`.
6. `python -m src.telegram --send` — отправляет сводку в `FPLC_TELEGRAM_CHAT`.

Расписание: `0 * * * *` (каждый час, UTC). Ручной запуск:

```powershell
gh workflow run hourly.yml --repo temajmix/fplc -f send_digest=true
gh run list --repo temajmix/fplc --limit 3
```

## Секреты

- `FPLC_TELEGRAM_TOKEN` — токен бота.
- `FPLC_TELEGRAM_CHAT` — id канала или `@username`.

Бот сам ставит `FPLC_TELEGRAM_CHAT`, когда его добавляют в канал:
`my_chat_member` → `gh secret set` → первая сводка в канал.

Проверить секреты:

```powershell
gh secret list --repo temajmix/fplc
```

## Канал

1. `https://t.me/FunPayExtAnalyticBot?startchannel=true`
2. Выбрать канал, дать право «Публикация сообщений».
3. Бот пришлёт первую сводку и сохранит chat_id в секрет GitHub.
4. Дальше сводка приходит каждый час без твоего ПК.

## Локальный бот

`bot.bat` (или Startup `FPLC Bot.bat`) поднимает интерактивного бота:
`/market`, `/top`, `/check`, `/calc`, `/alerts`, `/site`, `/help`. Он нужен для команд и алертов; сводка в
канал от него не зависит. `--configure` обновляет команды, описание и меню-кнопку.

## VPS

Бот и алерты живут на VPS `157.228.189.201` (тот же, что Azurite; отдельный
`/opt/fplc`, без вмешательства в Azurite).

- `fplc-bot.service` — бот 24/7, `Restart=always`.
- `fplc-hourly.timer` — каждый час: crawl всех 5 категорий + проверка алертов.
- Диск: ~440 МБ свободно, поэтому сайт на VPS не генерируется — только бот,
  сбор и алерты; сайт публикует GitHub Actions.
- Сводку в канал отправляет GitHub Actions (5 категорий, если Roblox не 404).
  VPS-данные (5 категорий) используются ботом и алертами.

Проверка:

```bash
ssh -i ~/.ssh/azurite_deploy_20261027 root@157.228.189.201 \
  "systemctl status fplc-bot fplc-hourly.timer --no-pager; tail -20 /opt/fplc/logs/crawl.log"
```

Перезапуск после обновления кода:

```bash
scp -i ~/.ssh/azurite_deploy_20261027 src/telegram.py root@157.228.189.201:/opt/fplc/src/
ssh -i ~/.ssh/azurite_deploy_20261027 root@157.228.189.201 "systemctl restart fplc-bot"
```

## Если GitHub перестанет пускать FunPay

Запасной вариант — VPS (сейчас занят Azurite, свободно ~490 МБ на диске):
отдельный venv в `/opt/fplc`, systemd-таймер на crawl+digest и сервис бота.
Перед деплоем согласовать, потому что это боевой сервер Azurite.
