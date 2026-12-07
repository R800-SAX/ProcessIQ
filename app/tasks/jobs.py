from celery import Celery


def make_celery(app) -> Celery:
    """Create a Celery instance bound to the Flask application context."""
    celery = Celery(
        app.import_name,
        broker=app.config.get("CELERY_BROKER_URL", "redis://127.0.0.1:6379/1"),
        backend=app.config.get("CELERY_RESULT_BACKEND", "redis://127.0.0.1:6379/2"),
    )
    celery.conf.update(
        task_always_eager=app.config.get("TASKS_EAGER", True),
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
