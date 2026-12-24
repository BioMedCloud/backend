from src.api.routers.auth import RegisterEmailVerficationContext
from src.utils.email import html_to_text, render


def test_render_html_and_text():
    context = RegisterEmailVerficationContext(
        user_email='user@example.com',
        verification_code='ABC123',
        expire_minutes=5
    )
    html = render("register_email_verification.html", context.model_dump())
    text = html_to_text(html)
    print(html)
    print(text)
