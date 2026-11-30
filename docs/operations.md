# Эксплуатация портала «Дом-Портал»

## 1. Требования

- Linux-сервер в РФ (152-ФЗ), 2 vCPU / 4 ГБ / 40 ГБ SSD.
- PostgreSQL 16, Python 3.12, nginx, tesseract-ocr с русским языком.
- Домен и TLS-сертификат (Let's Encrypt).

## 2. Переменные окружения

Скопируйте `deploy/.env.example` в `.env` и заполните:

| Переменная | Назначение |
|---|---|
| `DJANGO_DEBUG=0` | выключает отладочные страницы |
| `DJANGO_SECRET_KEY` | длинный случайный ключ |
| `DJANGO_ALLOWED_HOSTS` | домены через запятую |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | `https://домен` |
| `DJANGO_SECURE=1` | HTTPS-редирект, HSTS, защищённые cookie |
| `DATABASE_URL` | `postgres://user:pass@host:5432/portal` |
| `TESSERACT_CMD` | путь к tesseract для серверного OCR |
| `DJANGO_BACKUP_KEEP` | сколько копий базы хранить |

## 3. Установка

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt gunicorn "psycopg[binary]"
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py createsuperuser
gunicorn config.wsgi:application -c deploy/gunicorn.conf.py
```

Сервис: `deploy/portal.service` (systemd). Перед ним — nginx по `deploy/nginx.conf.example`:
статика и медиа отдаются nginx, приложение слушает `127.0.0.1:8000`.

## 4. Docker

```bash
cd deploy
cp .env.example .env    # заполнить пароли
docker compose up -d --build
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
```

## 5. Резервное копирование

```bash
python manage.py backup_db --keep 30
# PostgreSQL: используется pg_dump --format=custom в backups/
# SQLite: копия файла базы
```

Восстановление:

```bash
pg_restore --clean --no-owner -d portal backups/db-20261130-120000.dump
```

Регламент: ежедневно, хранить 30 дней, раз в месяц копия уезжает на отдельный носитель.
Проверка восстановления — раз в квартал на тестовой базе.

## 6. Проверка перед запуском

```bash
python manage.py check --deploy
python manage.py security_check
```

`security_check` проверяет: DEBUG, секретный ключ, ALLOWED_HOSTS, HTTPS-редирект,
защищённые cookie, HSTS, PostgreSQL, наличие бэкапов, отдачу медиа веб-сервером.

## 7. Мониторинг

- `/admin/` → «Журнал консоли» — вывод management-команд.
- «Очередь ГИС ЖКХ» — ошибки отправки.
- «Журнал доступа к ПДн» — обращения к персональным данным.
- Внешний мониторинг: HTTP 200 на `/` и `/about/`, диск, память, размер очередей.
- Логи gunicorn и nginx — в journald/файлы с ротацией.

## 8. Нагрузка

```bash
python scripts/loadtest.py --url http://127.0.0.1:7900/ --requests 500 --concurrency 20
```

Для 10 000 одновременных пользователей нужно: 4–8 процессов gunicorn (sync),
PgBouncer, кэш сессий в Redis, объектное хранилище для фото, CDN для статики,
горизонтальное масштабирование за балансировщиком.

## 9. Обновление

```bash
git pull
pip install -r requirements.txt
python manage.py migrate
python manage.py collectstatic --noinput
systemctl restart portal
```

Перед обновлением — `backup_db`. Откат: восстановить дамп и предыдущую версию кода.
