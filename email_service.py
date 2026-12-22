
import smtplib
import os
from email.message import EmailMessage

def send_email(receiver, subject, message):

    sender = os.getenv("GMAIL_EMAIL")
    app_password = os.getenv("GMAIL_APP_PASSWORD")

    email = EmailMessage()
    email["From"] = sender
    email["To"] = receiver
    email["Subject"] = subject

    email.set_content(message)

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(sender, app_password)
        smtp.send_message(email)

    return True

    
