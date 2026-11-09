from fastapi import FastAPI, Response, status
from sqlalchemy import text

from .database import Base
from .database import engine

from .routes.users import router as users_router

# Import models so SQLAlchemy knows about them.
from .models.user import User
from .models.email_job import EmailJob
from .models.outbox import OutboxEvent
from .services.queue_service import QueueService


app = FastAPI(
    title="Email Queue System",
    description="Asynchronous email queue using Neon PostgreSQL, RabbitMQ and S3",
    version="2.0.0",
)


@app.on_event("startup")
def startup():
    Base.metadata.create_all(
        bind=engine
    )


@app.get("/health")
def health(response: Response):
    """Deep health check verifying connectivity to PostgreSQL and RabbitMQ."""
    health_status = {
        "status": "healthy",
        "database": "connected",
        "rabbitmq": "connected",
        "version": "2.0.0",
    }
    is_healthy = True

    # 1. Check PostgreSQL connection
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as e:
        health_status["database"] = f"error: {str(e)}"
        is_healthy = False

    # 2. Check RabbitMQ connection
    try:
        qs = QueueService()
        ch = qs._get_channel()
        if not ch or ch.is_closed:
            raise RuntimeError("RabbitMQ channel could not be opened")
        qs.close()
    except Exception as e:
        health_status["rabbitmq"] = f"error: {str(e)}"
        is_healthy = False

    if not is_healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        health_status["status"] = "unhealthy"

    return health_status


app.include_router(users_router)
