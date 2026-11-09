import json
import time
import logging
import signal
import sys
import threading

from datetime import datetime

from sqlalchemy.orm import Session

from ..database import SessionLocal
from ..models.outbox import OutboxEvent
from ..services.queue_service import QueueService

logger = logging.getLogger("email_queue.outbox_publisher")

class OutboxPublisher:

    def __init__(self):

        self.queue_service = QueueService()
        self._is_running = True
        self._shutdown_event = threading.Event()    

        # Register OS signal handlers for graceful shutdown 
        signal.signal(signal.SIGINT, self._handle_exit_signal)
        signal.signal(signal.SIGTERM, self._handle_exit_signal)
    
    def _handle_exit_signal(self, signum, frame):
        signal_name = signal.Signals(signum).name
        print(f"\n[Shutdown] Received {signal_name}. Finishing current batch and shutting down gracefully...")
        self._is_running = False
        self._shutdown_event.set() # Wakes up sleep immediately without waiting 2 seconds


    def publish_pending_events(self):

        db: Session = SessionLocal()

        try:
            events = (
                db.query(OutboxEvent)
                .filter(
                    OutboxEvent.status == "PENDING"
                )
                .order_by(
                    OutboxEvent.id
                )
                .with_for_update(skip_locked = True)
                .limit(10)
                .all()
            )

            for event in events:
                # If a shutdown was requested mid-batch, stop picking new items
                if not self._is_running:
                    break

                try:
                    message = json.loads(
                        event.payload
                    )

                    print(
                        f"Publishing outbox event "
                        f"{event.id}"
                    )

                    self.queue_service.publish(
                        message
                    )

                    event.status = "PUBLISHED"

                    event.published_at = (
                        datetime.utcnow()
                    )

                    db.commit()

                    print(
                        f"Event {event.id} published"
                    )

                except Exception as error:

                    db.rollback()

                    print(
                        f"Failed to publish "
                        f"event {event.id}: "
                        f"{error}"
                    )

        finally:
            db.close()

    def run(self):

        print(
            "=============================="
        )

        print(
            "Outbox Publisher Started"
        )

        print(
            "=============================="
        )

        try:
            while self._is_running:
                self.publish_pending_events()
                # Responsive sleep: waits 2 seconds OR wakes up immediately on shutdown
                self._shutdown_event.wait(timeout=2.0)
        
        finally:
            self._cleanup()
    
    def _cleanup(self):
        print("[Shutdown] Closing RabbitMQ connection...")
        try:
            self.queue_service.close()
        except Exception as e:
            print(f"[Shutdown] Error closing queue connection: {e}")
        
        print("[Shutdown] Outbox Publisher stopped cleanly.")

if __name__ == "__main__":
    publisher = OutboxPublisher()
    publisher.run()