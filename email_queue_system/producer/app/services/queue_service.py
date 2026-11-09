import json
import logging
import pika

from ..config import settings

logger = logging.getLogger("email_queue.queue_service")

class QueueService:

    def __init__(self):
        self.host = settings.RABBITMQ_HOST
        self.port = settings.RABBITMQ_PORT
        self.username = settings.RABBITMQ_USER
        self.password = settings.RABBITMQ_PASSWORD
        self.queue = settings.RABBITMQ_QUEUE
        self.dlq = getattr(settings, "RABBITMQ_DLQ", "email_dead_letter_queue")

        self._connection = None
        self._channel = None

    def _get_channel(self):
        """Returns an active channel, reconnecting if closed or None."""
        if self._connection is None or self._connection.is_closed:
            if getattr(settings, "RABBITMQ_URL", None):
                parameters = pika.URLParameters(settings.RABBITMQ_URL)
            else:
                credentials = pika.PlainCredentials(self.username, self.password)
                parameters = pika.ConnectionParameters(
                    host=self.host,
                    port=self.port,
                    credentials=credentials,
                    heartbeat=60,
                    blocked_connection_timeout=30,
                )

            self._connection = pika.BlockingConnection(parameters)
            self._channel = None

        if self._channel is None or self._channel.is_closed:
            self._channel = self._connection.channel()
            # Enable delivery confirmation
            self._channel.confirm_delivery()

            # Ensure DLQ exists
            self._channel.queue_declare(queue=self.dlq, durable=True)

            # Ensure main queue exists with DLX configured
            self._channel.queue_declare(
                queue = self.queue,
                durable = True,
                arguments = {
                    "x-dead-letter-exchange": "",
                    "x-dead-letter-routing-key": self.dlq,
                },
            )

        return self._channel

    def publish(self, message: dict):

        channel = self._get_channel()

        channel.basic_publish(
            exchange="",
            routing_key = self.queue,
            body = json.dumps(message),
            properties = pika.BasicProperties(
                delivery_mode = 2, # Persistent message on disk
                content_type = "application/json",
            ),
        )
    
    def close(self):
        if self._connection and not self._connection.is_closed:
            self._connection.close()