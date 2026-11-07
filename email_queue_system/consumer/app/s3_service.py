import boto3

from .config import settings


class S3Service:

    def __init__(self):
        kwargs = {
            "aws_access_key_id": settings.S3_ACCESS_KEY,
            "aws_secret_access_key": settings.S3_SECRET_KEY,
            "region_name": settings.S3_REGION,
        }
        if settings.S3_ENDPOINT_URL:
            kwargs["endpoint_url"] = settings.S3_ENDPOINT_URL

        self.client = boto3.client("s3", **kwargs)
        self.bucket = settings.S3_BUCKET_NAME

    def get_file(self, object_key: str) -> str:
        """Download and decode a text/HTML object from S3."""
        response = self.client.get_object(
            Bucket=self.bucket,
            Key=object_key,
        )
        return response["Body"].read().decode("utf-8")

