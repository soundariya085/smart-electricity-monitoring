import smtplib
from email.message import EmailMessage

def send_email(receiver, subject, message):

    sender = "soundariyacs123@gmail.com"
    app_password = "mzdr pmjl xzeu pumq"

    email = EmailMessage()
    email["From"] = sender
    email["To"] = receiver
    email["Subject"] = subject

    email.set_content(message)

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(sender, app_password)
        smtp.send_message(email)

    return True