import boto3
from bs4 import BeautifulSoup
from jinja2 import Environment, FileSystemLoader
from loguru import logger

from src.config import dirs
from src.config.settings import settings

environment = Environment(loader=FileSystemLoader(dirs.EMAIL_TEMPLATE_DIR))


def render(template_file_name: str, context: dict) -> str:
    template = environment.get_template(template_file_name)
    return template.render(context)


def html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, 'lxml')
    return soup.get_text(separator='\n', strip=True)


class EmailService:
    def __init__(self, aws_access_key_id: str, aws_secret_access_key: str, aws_region_name: str):
        self.client = boto3.client('ses',
                                   aws_access_key_id=aws_access_key_id,
                                   aws_secret_access_key=aws_secret_access_key,
                                   region_name=aws_region_name)

    def send_email(self,  sender_name: str, sender_email: str, recipient: str, subject: str, body_html: str) -> str:
        body_text = html_to_text(body_html)
        response = self.client.send_email(
            # display customized name alongside email address, making the email more readable
            Source=f'{sender_name} <{sender_email}>',
            Destination={'ToAddresses': [recipient]},
            Message={
                'Subject': {'Data': subject, 'Charset': "UTF-8"},
                'Body': {
                    'Html': {'Data': body_html, 'Charset': "UTF-8"},
                    'Text': {'Data': body_text, 'Charset': "UTF-8"},
                },
            },
        )
        logger.info(f"Email sent with MessageId: {response['MessageId']}")
        return response['MessageId']


email_service = EmailService(
    aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
    aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    aws_region_name=settings.AWS_REGION_NAME
)


def render_and_send_email(user_email: str, subject: str, template_file_name: str, context: dict) -> str:
    body_html = render(template_file_name, context)
    email_id = email_service.send_email(settings.SENDER_NAME, settings.SENDER_EMAIL, user_email, subject, body_html)
    return email_id
