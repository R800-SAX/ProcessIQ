from celery import Celery


def make_celery(app) -> Celery:
    """Create a Celery instance bound to the Flask application context."""
    tasks_eager = bool(app.config.get("TASKS_EAGER", True))
    redis_url = (app.config.get("REDIS_URL") or "").strip()

    if tasks_eager or not redis_url:
        broker = "memory://"
        backend = "cache+memory://"
        tasks_eager = True
    else:
        broker = app.config.get("CELERY_BROKER_URL", redis_url)
        backend = app.config.get("CELERY_RESULT_BACKEND", redis_url)

    celery = Celery(
        app.import_name,
        broker=broker,
        backend=backend,
    )
    celery.conf.update(
        task_always_eager=tasks_eager,
        task_store_eager_result=tasks_eager,
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        task_time_limit=600,
    )

    class ContextTask(celery.Task):
        def __call__(self, *args, **kwargs):
            with app.app_context():
                return self.run(*args, **kwargs)

    celery.Task = ContextTask
    return celery
