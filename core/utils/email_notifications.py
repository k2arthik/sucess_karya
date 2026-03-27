import logging
from django.core.mail import send_mail
from django.conf import settings
from django.contrib.auth.models import User

logger = logging.getLogger(__name__)

def send_enquiry_emails(booking, category_name, message):
    """
    Sends notification emails when a new enquiry is raised for a booking.
    - To Devotee: Confirmation of receipt.
    - To Admins: Alert regarding the new enquiry.
    """
    try:
        # 1. To Devotee
        try:
            devotee_email = getattr(booking.devotee, 'email', None) if booking.devotee else None
            if devotee_email:
                send_mail(
                    'Enquiry Received — Karya Siddhi',
                    f"Namaste {booking.devotee_name},\n\n"
                    f"We have received your enquiry regarding your booking #{booking.id} ({booking.service}).\n\n"
                    f"Category: {category_name}\n"
                    f"Your Message: {message}\n\n"
                    f"Our team will review your query and contact you within 24-48 hours.\n\n"
                    f"Regards,\nKarya Siddhi Team",
                    settings.DEFAULT_FROM_EMAIL,
                    [devotee_email],
                    fail_silently=True
                )
        except Exception as e:
            logger.error(f"Failed to send enquiry confirmation to devotee for Booking #{booking.id}: {e}")

        # 2. To Admins
        try:
            admin_emails = list(User.objects.filter(is_superuser=True).exclude(email='').values_list('email', flat=True)) or [settings.DEFAULT_FROM_EMAIL]
            if admin_emails:
                send_mail(
                    f'[New Enquiry] Booking #{booking.id} — {category_name}',
                    f"A new enquiry has been raised for Booking #{booking.id}.\n\n"
                    f"Devotee: {booking.devotee_name} ({booking.devotee.email if booking.devotee else 'N/A'})\n"
                    f"Category: {category_name}\n"
                    f"Message: {message}\n\n"
                    f"Please log in to the Admin Portal to respond.\n\n"
                    f"Regards,\nKarya Siddhi System",
                    settings.DEFAULT_FROM_EMAIL,
                    admin_emails,
                    fail_silently=True
                )
        except Exception as e:
            logger.error(f"Failed to send enquiry alert to admins for Booking #{booking.id}: {e}")

    except Exception as e:
        logger.error(f"General error in send_enquiry_emails for Booking #{booking.id}: {e}")
