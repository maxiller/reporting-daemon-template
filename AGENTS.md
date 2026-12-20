# Правила для агента

Проект — одноразовый демон (one-shot job): **collect → process → render → deliver**.
Запускается systemd-таймером в rootless podman на хосте деплоя. Код пишет агент,
человек ревьюит спеки и PR.

## Порядок работы (OpenSpec)

1. Любое изменение поведения начинается с change в `openspec/changes/<id>/`:
   `proposal.md` (зачем и что), `tasks.md` (чек-лист), при необходимости
   `design.md` и дельта спеки `specs/<capability>/spec.md`
   (`## ADDED|MODIFIED|REMOVED Requirements`, у каждого требования есть `#### Scenario:`).
2. Реализация идёт строго по `tasks.md`, задачи отмечаются `[x]` по мере выполнения.
3. После мержа change переносится в `openspec/changes/archive/YYYY-MM-DD-<id>/`,
   а дельта вливается в `openspec/specs/`.
4. Мелкие правки без смены поведения (опечатки, рефакторинг под тесты) — без change.

## Инварианты (не нарушать)

- **Секреты не коммитятся.** Конфиг приложения — один YAML (`config.yaml`
  в `.gitignore`). Каждый новый параметр документируется в `config.example.yaml`.
  В GitHub Secrets — только доступ к хосту (`DEPLOY_*`).
- **Все HTTP-вызовы — через `<pkg>.http.request`**: ретраи на 429/5xx/обрывы,
  401/403 → `AuthError`, заголовки авторизации маскируются в DEBUG-логах.
  Никаких vendor SDK без явного решения в design.md.
- **CLI-контракт:** `--check` (проверить конфиг, шаблоны и креды, ничего не меняя),
  `--dry-run` (вывести результат в stdout, не доставлять), `--loop` (опционально).
  Коды выхода: `0` ок, `1` ошибка запуска, `2` ошибка конфига. Деплой опирается
  на `--check` — его нельзя ломать или делать «всегда успешным».
- **Одна итерация на запуск.** Расписание — только в `deploy/<app>.timer`,
  не в коде.
- **Контейнер:** uid 1001, `ENTRYPOINT` = CLI, пути задаются env в Containerfile
  (`<APP>_CONFIG`, `<APP>_STATE_DIR`). Состояние — только в `/var/lib/<app>`
  (named volume). Операторские файлы (конфиг, шаблоны, промпты) монтируются
  read-only из `~/.config/<app>/` и **никогда не перезаписываются деплоем**.
- **Тесты:** `pytest` + `responses`, внешние API мокаются фикстурами,
  сеть в тестах не используется. Новая логика — новый тест.
- Workflow деплоя (`.github/workflows/deploy.yml`) менять только через change.

## Проверка перед коммитом

```bash
pip install -e ".[dev]" && pytest
podman build -t localhost/<app>:dev -f deploy/Containerfile .   # если трогали зависимости/Containerfile
```
