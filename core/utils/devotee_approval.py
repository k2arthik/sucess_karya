from django.conf import settings
from django.core.mail import send_mail


def send_devotee_registration_admin_notification(profile):
    """Notify admin when a new Devotee registers."""
    try:
        admin_email = settings.DEFAULT_FROM_EMAIL
        subject = f"New Devotee Registration: {profile.fullname}"
<<<<<<< HEAD
        message = (
            f"A new Devotee has registered.\n\n"
            f"Name: {profile.fullname}\n"
            f"Email:{profile.user.email if profile.user and profile.user.email else 'N/A'}\n"
            f"Mobile: {profile.mobile}\n"
            f"Address: {profile.location}\n"
            f"Created at: {profile.created_at if hasattr(profile, 'created_at') else 'N/A'}\n"
=======
        site_url = getattr(settings, 'SITE_URL', 'http://127.0.0.1:8000')
        admin_portal_url = f"{site_url}/admin-portal/"
        message = (
            f"A new Devotee has registered.\n\n"
            f"Name: {profile.fullname}\n"
            f"Email: {profile.user.email if profile.user and profile.user.email else 'N/A'}\n"
            f"Mobile: {profile.mobile}\n"
            f"Created at: {profile.created_at if hasattr(profile, 'created_at') else 'N/A'}\n\n"
            f"View in Admin Portal: {admin_portal_url}\n"
>>>>>>> 8685380187d52ff19db18657235b7bf3e4101380
        )
        if admin_email:
            send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [admin_email], fail_silently=True)
    except Exception:
<<<<<<< HEAD
        pass
=======
        pass
>>>>>>> 8685380187d52ff19db18657235b7bf3e4101380
