from ..config import settings


class EmailService:

    @staticmethod
    def create_welcome_email(
        name: str,
        email: str,
    ) -> dict:

        body_text = f"""Hello {name},

Welcome to our application!

Your account has been successfully created.

Thank you,
Email Queue System
"""

        html_body = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>Welcome to our application</title>
</head>
<body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333; margin: 0; padding: 20px;">
  <div style="max-width: 600px; margin: auto; border: 1px solid #e0e0e0; border-radius: 8px; padding: 24px; background: #ffffff;">
    <h2 style="color: #2b6cb0;">Welcome, {name}!</h2>
    <p>We are delighted to have you on board. Your account has been successfully created and configured.</p>
    <hr style="border: none; border-top: 1px solid #eaeaea; margin: 20px 0;">
    <p style="font-size: 0.9em; color: #718096;">
      Thank you,<br>
      <strong>Email Queue System</strong>
    </p>
  </div>
</body>
</html>
"""

        return {
            "recipient": email,
            "subject": "Welcome to our application",
            "body": body_text,
            "html_body": html_body,
        }
