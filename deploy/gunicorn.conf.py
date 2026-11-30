# Прод-конфигурация портала (WSGI gunicorn)

bind = "127.0.0.1:8000"
workers = 4
worker_class = "sync"
timeout = 60
graceful_timeout = 30
keepalive = 5
max_requests = 1000
max_requests_jitter = 100
accesslog = "-"
errorlog = "-"
loglevel = "info"
