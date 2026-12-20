# Деплой (podman + quadlet + systemd timer)

Ниже `<app>` — имя демона после `scripts/init.sh` (по умолчанию `mydaemon`),
`<owner>/<repo>` — репозиторий на GitHub.

## Схема

```
push в main ─► test (ubuntu-latest) ─► build (ubuntu-latest): podman build → ghcr.io/<owner>/<repo>:{latest,sha}
                                          │
                                          ▼
              deploy (self-hosted, метка vars.DEPLOY_RUNNER, по умолчанию uveon) ── ssh ──► хост деплоя:
                 podman login/pull (GITHUB_TOKEN запуска) → <app> --check с конфигом хоста
                 → установка quadlet-юнитов → daemon-reload → enable/restart таймера
```

- Сборка не идёт на in-house раннере: он контейнерный, в нём нет podman и sudo.
  Ему нужен только `ssh`.
- В GHCR и пушит, и пуллит `GITHUB_TOKEN` запуска (`packages: write`): живёт
  только во время run, отдельный PAT для реестра не нужен.
- Исходников на хосте нет: код только в образе, конфиг и юниты — в `~/.config`.
- PR гоняют только тесты. В самом репозитории-шаблоне build/deploy не запускаются
  (`github.event.repository.is_template`).

## 1. Хост деплоя (один раз)

Требования: rootless podman у пользователя деплоя, systemd user session,
sshd, сетевой доступ до ghcr.io.

```bash
loginctl enable-linger "$USER"
mkdir -p ~/.config/<app>/templates
$EDITOR ~/.config/<app>/config.yaml     # по образцу config.example.yaml из репозитория
chmod 600 ~/.config/<app>/config.yaml
```

Креды приложения живут только здесь. Без этого файла деплой падает на шаге `--check`.

## 2. Секреты репозитория (доступ к хосту)

```bash
ssh-keygen -t ed25519 -f ~/.ssh/<app>_deploy -C <app>-deploy -N ''
ssh-copy-id -i ~/.ssh/<app>_deploy.pub USER@HOST
ssh-keyscan -p 22 HOST > /tmp/known_hosts

./scripts/set-secrets.sh --host HOST --user USER --key ~/.ssh/<app>_deploy \
    [--port N] --known-hosts /tmp/known_hosts
./scripts/set-secrets.sh --list
```

| Секрет | Обязательный | Назначение |
| --- | --- | --- |
| `DEPLOY_HOST` | да | Адрес хоста деплоя |
| `DEPLOY_USER` | да | Пользователь (rootless podman, linger) |
| `DEPLOY_SSH_KEY` | да | Приватный ключ деплоя |
| `DEPLOY_PORT` | нет | Порт SSH (по умолчанию 22) |
| `DEPLOY_KNOWN_HOSTS` | нет | known_hosts; без него — `accept-new` при первом подключении |

Переменные репозитория (Settings → Variables, необязательно):

| Переменная | По умолчанию | Назначение |
| --- | --- | --- |
| `DEPLOY_RUNNER` | `uveon` | Метка self-hosted раннера для job `deploy` |
| `APP_NAME` | имя репозитория | Имя юнитов и `~/.config/<app>`, если отличается от имени репо |

Раннер с нужной меткой должен быть доступен репозиторию (на уровне организации
или репо). `set-secrets.sh` проверяет это и предупреждает, если раннера нет.

## 3. Расписание

`deploy/<app>.timer`, по умолчанию по будням в 09:00:

```bash
systemd-analyze calendar 'Mon..Fri *-*-* 09:00:00'
```

Изменение таймера применяется следующим деплоем (таймер перезапускается).

## Эксплуатация на хосте

```bash
systemctl --user start <app>.service          # разовый запуск
journalctl --user -u <app> -n 100 --no-pager  # логи
systemctl --user list-timers <app>.timer
podman volume inspect systemd-<app>-data      # состояние между запусками

# ручная проверка конфига
podman run --rm --userns=keep-id:uid=1001,gid=1001 \
  -v ~/.config/<app>/config.yaml:/etc/<app>/config.yaml:ro,Z \
  ghcr.io/<owner>/<repo>:latest --check
```

Разовый прогон с `--dry-run` после деплоя — Actions → Deploy → Run workflow → `dry_run`.

## Ручная установка (без CI)

```bash
podman login --authfile ~/.config/containers/auth.json ghcr.io -u USER
podman pull ghcr.io/<owner>/<repo>:latest
sh deploy/install-units.sh deploy <app> ghcr.io/<owner>/<repo>:latest
systemctl --user enable --now <app>.timer
```
