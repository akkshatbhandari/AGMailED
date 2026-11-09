import json
import logging
import signal
from datetime import datetime, timezone

import pika
from sqlalchemy import text

from .database import SessionLocal
from .email_service import EmailService
from .rabbitmq import RabbitMQConsumer
from .s3_service import S3Service

logger = logging.getLogger("email_consumer.worker")

email_service = EmailService()
rabbitmq = RabbitMQConsumer()
s3_service = S3Service()

MAX_RETRIES = 3


def process_message(
    channel,
    method,
    properties,
    body,
):
    db = SessionLocal()
    message = {}

    try:
        # -----------------------------
        # Parse RabbitMQ message
        # -----------------------------
        message = json.loads(body.decode("utf-8"))
        print(f"Received message: {message}")

        email_job_id = message.get("email_job_id")
        recipient = message.get("recipient")
        subject = message.get("subject")
        email_body = message.get("body")
        html_body = message.get("html_body")
        s3_asset_key = message.get("s3_asset_key")
        retry_count = message.get("retry_count", 0)

        # Retrieve stored asset from S3 if referenced
        if s3_asset_key:
            try:
                html_body = s3_service.get_file(s3_asset_key)
            except Exception as s3_err:
                print(f"Warning: Could not fetch asset from S3 ({s3_asset_key}): {s3_err}")

        if not email_job_id:
            print("Warning: Received message without email_job_id. Discarding.")
            channel.basic_ack(delivery_tag=method.delivery_tag)
            return

        # -----------------------------
        # Check current job status
        # -----------------------------
        result = db.execute(
            text(
                """
                SELECT status
                FROM email_jobs
                WHERE id = :id
                """
            ),
            {"id": email_job_id},
        )
        row = result.fetchone()

        if row is None:
            print(f"Warning: Email job {email_job_id} does not exist in DB. Discarding.")
            channel.basic_ack(delivery_tag=method.delivery_tag)
            return

        current_status = row[0]

        # -----------------------------
        # Idempotency
        # -----------------------------
        if current_status == "SENT":
            print(f"Email job {email_job_id} already processed (status=SENT)")
            channel.basic_ack(delivery_tag=method.delivery_tag)
            return

        # -----------------------------
        # Mark PROCESSING
        # -----------------------------
        db.execute(
            text(
                """
                UPDATE email_jobs
                SET status = 'PROCESSING'
                WHERE id = :id
                """
            ),
            {"id": email_job_id},
        )
        db.commit()

        # -----------------------------
        # Send email (Delegates to active provider: SMTP / Resend)
        # -----------------------------
        email_service.send_email(
            recipient=recipient,
            subject=subject,
            body=email_body,
            html_body=html_body,
        )

        # -----------------------------
        # Mark SENT
        # -----------------------------
        db.execute(
            text(
                """
                UPDATE email_jobs
                SET
                    status = 'SENT',
                    sent_at = :sent_at
                WHERE id = :id
                """
            ),
            {
                "id": email_job_id,
                "sent_at": datetime.now(timezone.utc),
            },
        )
        db.commit()

        # -----------------------------
        # ACK RabbitMQ
        # -----------------------------
        channel.basic_ack(delivery_tag=method.delivery_tag)
        print(f"Email job {email_job_id} completed successfully")

    except Exception as error:
        print(f"Email processing failed for job {message.get('email_job_id')}: {error}")
        db.rollback()

        email_job_id = message.get("email_job_id")
        retry_count = message.get("retry_count", 0)

        try:
            if retry_count < MAX_RETRIES:
                next_retry = retry_count + 1
                print(f"Retrying job {email_job_id} (attempt {next_retry} of {MAX_RETRIES})...")

                if email_job_id:
                    db.execute(
                        text(
                            """
                            UPDATE email_jobs
                            SET
                                status = 'RETRYING',
                                retry_count = :retry_count
                            WHERE id = :id
                            """
                        ),
                        {
                            "id": email_job_id,
                            "retry_count": next_retry,
                        },
                    )
                    db.commit()

                # Re-publish message with updated retry count
                message["retry_count"] = next_retry
                channel.basic_publish(
                    exchange="",
                    routing_key=rabbitmq.queue,
                    body=json.dumps(message),
                    properties=pika.BasicProperties(
                        delivery_mode=2,
                        content_type="application/json",
                    ),
                )
                # Acknowledge the failed attempt from the main queue
                channel.basic_ack(delivery_tag=method.delivery_tag)

            else:
                print(f"Job {email_job_id} exceeded max retries ({MAX_RETRIES}). Routing to DLQ.")

                if email_job_id:
                    db.execute(
                        text(
                            """
                            UPDATE email_jobs
                            SET status = 'FAILED'
                            WHERE id = :id
                            """
                        ),
                        {"id": email_job_id},
                    )
                    db.commit()

                # Reject with requeue=False: RabbitMQ routes it to the configured Dead Letter Queue
                channel.basic_reject(
                    delivery_tag=method.delivery_tag,
                    requeue=False,
                )

        except Exception as recovery_error:
            print(f"Error handling retry/DLQ recovery for job {email_job_id}: {recovery_error}")
            db.rollback()
            # If recovery logic also fails, reject without requeue to prevent tight loop
            channel.basic_reject(delivery_tag=method.delivery_tag, requeue=False)

    finally:
        db.close()


def start_worker():
    rabbitmq.connect()

    def shutdown_handler(signum, frame):
        signal_name = signal.Signals(signum).name
        print(f"\n[Shutdown] Received {signal_name}. Stopping consumer gracefully...")
        try:
            if rabbitmq.channel and rabbitmq.channel.is_open:
                rabbitmq.channel.stop_consuming()
        except Exception as e:
            print(f"[Shutdown] Error stopping consumption: {e}")

    # Register OS signals for graceful termination (Ctrl+C and Docker/K8s stop)
    signal.signal(signal.SIGINT, shutdown_handler)
    signal.signal(signal.SIGTERM, shutdown_handler)

    print("================================")
    print("Email Consumer Started")
    print(f"Queue: {rabbitmq.queue}")
    print(f"DLQ: {rabbitmq.dlq}")
    print(f"Email Provider: {email_service.provider.__class__.__name__}")
    print("Waiting for messages...")
    print("================================")

    rabbitmq.channel.basic_consume(
        queue=rabbitmq.queue,
        on_message_callback=process_message,
        auto_ack=False,
    )

    try:
        rabbitmq.channel.start_consuming()
    except Exception as e:
        print(f"Consumer encountered exception: {e}")
    finally:
        print("[Shutdown] Closing RabbitMQ connection...")
        rabbitmq.close()
        print("[Shutdown] Consumer stopped cleanly.")


if __name__ == "__main__":
    start_worker()
