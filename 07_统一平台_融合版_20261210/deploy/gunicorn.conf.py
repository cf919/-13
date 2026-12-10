"""Gunicorn 配置（统一平台 07 版）。

用法：gunicorn -c deploy/gunicorn.conf.py app:app
注意：本平台默认使用 SQLite；多 worker 写并发能力有限，生产建议切 MySQL 后再加 worker。
"""
import os

bind = os.environ.get("TEA_BIND", "127.0.0.1:8000")
workers = int(os.environ.get("TEA_WORKERS", "2"))
threads = int(os.environ.get("TEA_THREADS", "4"))
worker_class = "gthread"
timeout = 120
graceful_timeout = 30
keepalive = 5

accesslog = os.environ.get("TEA_ACCESS_LOG", "/var/log/tea-platform/access.log")
errorlog = os.environ.get("TEA_ERROR_LOG", "/var/log/tea-platform/error.log")
loglevel = os.environ.get("TEA_LOG_LEVEL", "info")
access_log_format = '%(h)s %(l)s %(u)s %(t)s "%(r)s" %(s)s %(b)s %(D)sus'