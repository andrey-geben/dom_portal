# Дом · Портал

Информационная система ТСЖ «На садовой» (Нижний Тагил, ул. Садовая, 52):
паспорт дома, приборы учёта, показания, заявки и осмотры.

Прототип. Данные демонстрационные.

## Запуск

```powershell
cd D:\Проекты\TSZH
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

python manage.py migrate
python manage.py seed_demo
python manage.py createsuperuser
python manage.py runserver
```

Открыть:

- сайт — http://127.0.0.1:7900/
- админка — http://127.0.0.1:7900/admin/

Порт 7900 задан по умолчанию в `core/management/commands/runserver.py`
(8000 занят BuildDoc). Если нужен другой — `python manage.py runserver 8100`.

## Структура

```
TSZH/
├── config/          настройки, маршруты, wsgi/asgi
├── core/            дом, помещения, люди, права собственности
├── meters/          приборы учёта и показания
├── templates/       базовый шаблон и страницы
├── static/css/      стили
├── manage.py
├── PLAN.md          план этапов
└── requirements.txt
```

## Вход жителя

На главной — «Вход для жителя». Телефон вводится в любом формате:
`+7 900 000-00-01`, `8 900 000 00 01`, `9000000001`.

После `seed_demo` доступны демо-номера `+7 900 000-00-01` … `+7 900 000-00-08`.
Пароля нет: это прототип, перед продакшном появится одноразовый код.

## Модели

- `House` — дом: адрес, год, этажность, площади, конструктив.
- `Premise` — помещение: квартира, нежилое, машиноместо, кладовая.
- `Person` — собственник или наниматель.
- `Ownership` — право собственности с периодом действия.
- `Meter` — прибор учёта: тип, заводской номер, поверка, МПИ.
- `Reading` — показание за расчётный период с источником и статусом.

## Команды

```powershell
python manage.py seed_demo      # демо-данные: дом, 97 квартир, приборы
python manage.py test           # тесты
python manage.py check          # проверка конфигурации
python manage.py send_verification_reminders --dry-run   # показать, кому пора на поверку
python manage.py send_verification_reminders             # разослать напоминания
```

## Переменные окружения

Скопируйте `.env.example` в `.env` и задайте значения:

- `DJANGO_SECRET_KEY` — секретный ключ (обязательно для продакшна);
- `DJANGO_DEBUG` — `1` для разработки, `0` для продакшна;
- `DJANGO_ALLOWED_HOSTS` — список хостов через запятую.
