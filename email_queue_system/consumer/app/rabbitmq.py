import pika

from .config import settings


class RabbitMQConsumer:

    def __init__(self):
        self.connection = None
        self.channel = None
        self.queue = settings.RABBITMQ_QUEUE
        self.dlq = getattr(settings, "RABBITMQ_DLQ", "email_dead_letter_queue")

    def connect(self):
        if getattr(settings, "RABBITMQ_URL", None):
            parameters = pika.URLParameters(settings.RABBITMQ_URL)
        else:
            credentials = pika.PlainCredentials(
                settings.RABBITMQ_USER,
                settings.RABBITMQ_PASSWORD,
            )

            parameters = pika.ConnectionParameters(
                host=settings.RABBITMQ_HOST,
                port=settings.RABBITMQ_PORT,
                credentials=credentials,
                heartbeat=60,
                blocked_connection_timeout=30,
            )

        self.connection = pika.BlockingConnection(parameters)
        self.channel = self.connection.channel()

        # Ensure Dead Letter Queue exists
        self.channel.queue_declare(
            queue=self.dlq,
            durable=True,
        )

        # Ensure main queue exists with Dead Letter routing configured
        self.channel.queue_declare(
            queue=self.queue,
            durable=True,
            arguments={
                "x-dead-letter-exchange": "",
                "x-dead-letter-routing-key": self.dlq,
            },
        )

        # Process one message at a time.
        self.channel.basic_qos(
            prefetch_count=1
        )

    def close(self):
        if self.connection and not self.connection.is_closed:
            self.connection.close()
