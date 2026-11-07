from dataclasses import dataclass


@dataclass
class EmailMessage:

    event_type: str

    email_job_id: int

    recipient: str

    subject: str

    body: str

    html_body: str | None = None

    s3_asset_key: str | None = None

    retry_count: int = 0