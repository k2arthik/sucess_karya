from django.conf import settings
from django.core.mail import send_mail


def send_devotee_registration_admin_notification(profile):
    """Notify admin when a new Devotee registers."""
    try:
        admin_email = settings.DEFAULT_FROM_EMAIL
        subject = f"New Devotee Registration: {profile.fullname}"
        message = (
            f"A new Devotee has registered.\n\n"
            f"Name: {profile.fullname}\n"
            f"Email:{profile.user.email if profile.user and profile.user.email else 'N/A'}\n"
            f"Mobile: {profile.mobile}\n"
            f"Address: {profile.location}\n"
            f"Created at: {profile.created_at if hasattr(profile, 'created_at') else 'N/A'}\n"
        )
        if admin_email:
            send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [admin_email], fail_silently=True)
    except Exception:
        pass