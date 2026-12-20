# reporting-daemon-template

Шаблон для быстрого старта одноразового демона (one-shot job), который пишет
AI-агент по спекам OpenSpec. Готовый образ уезжает в контейнер на хосте через
in-house self-hosted раннер.

Механика повторяет `jira-monitor` и `tempo-collector`:

- **Код:** Python 3.13, `requests` + Jinja2 + PyYAML. Одна итерация на запуск:
  collect → process → render → deliver. CLI-контракт: `--check`, `--dry-run`, `--loop`.
- **Разработка агентом:** правила в [`AGENTS.md`](AGENTS.md) (`CLAUDE.md` на него
  ссылается), спеки и изменения в [`openspec/`](openspec).
- **CI/CD:** тесты и сборка на `ubuntu-latest`, затем push в приватный GHCR
  с `GITHUB_TOKEN`. Деплой идёт с self-hosted раннера (`uveon`) по SSH:
  `podman pull`, `--check` с конфигом хоста, установка quadlet-юнитов и таймера.
- **Рантайм:** rootless podman, quadlet `.container`/`.volume` и systemd user
  timer. Конфиг оператора лежит в `~/.config/<app>/`, в GitHub хранится только
  доступ к хосту.

## Быстрый старт

1. **Use this template → Create a new repository** (например, `Uveon-tools/my-collector`).
2. Переименовать плейсхолдер:
   ```bash
   git clone git@github.com:<owner>/my-collector.git && cd my-collector
   ./scripts/init.sh my-collector "Что делает демон"
   pip install -e ".[dev]" && pytest
   git commit -am "init: my-collector" && git push
   ```
   Имя репозитория должно совпадать с именем из `init.sh`, иначе задайте
   переменную `APP_NAME`.
3. Подготовить хост и секреты: [`deploy/README.md`](deploy/README.md), разделы 1–2.
4. Поставить агенту первую задачу, например:
   > Прочитай AGENTS.md. Опиши в openspec/project.md назначение демона: <…>.
   > Создай change `bootstrap-<capability>` (proposal, tasks, дельта спеки) и
   > реализуй его, заменив заглушки collect/process/deliver в pipeline.py.
5. Merge в `main` → автоматический деплой.

## Структура

```
AGENTS.md / CLAUDE.md        правила для агента
openspec/                    project.md, specs/, changes/ (+archive/)
src/mydaemon/
  cli.py                     --check / --dry-run / --loop, коды выхода 0/1/2
  config.py                  YAML → dataclasses, все ошибки разом
  http.py                    ретраи 429/5xx, AuthError, маскировка секретов в логах
  pipeline.py                collect → process → render → deliver (заглушки)
  templates/message.md.j2    встроенный шаблон вывода
tests/                       pytest + responses
config.example.yaml          документирует каждый параметр
deploy/
  Containerfile              python:3.13-slim, uid 1001
  mydaemon.container/.volume quadlet-юниты
  mydaemon.timer             расписание
  install-units.sh           установка юнитов на хосте (CI и вручную)
scripts/
  init.sh                    переименование плейсхолдера (удаляет себя)
  set-secrets.sh             заливка DEPLOY_* секретов через gh
.github/workflows/deploy.yml test → build → deploy
```

## Локально

```bash
cp config.example.yaml config.yaml   # заполнить
python -m mydaemon --check
python -m mydaemon --dry-run
podman build -t localhost/mydaemon:dev -f deploy/Containerfile .
```
