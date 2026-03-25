from celery import shared_task
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from django.conf import settings
from django.contrib.auth.models import User
from .models import Booking, Puja
import logging

logger = logging.getLogger(__name__)

@shared_task
def send_unified_booking_notification_task(booking_id):
    """
    Sends a unified booking confirmation email to Admin, Devotee, and Purohit.
    """
    try:
        booking = Booking.objects.select_related('assigned_purohit', 'devotee', 'puja').get(id=booking_id)
        
        # 1. Prepare common context
        context = {
            'booking': booking,
            'site_url': getattr(settings, 'SITE_URL', 'http://localhost:8000'),
        }

        # 2. Get Admin Emails
        admin_emails = list(User.objects.filter(is_superuser=True).exclude(email='').values_list('email', flat=True))
        if not admin_emails:
            admin_emails = [settings.DEFAULT_FROM_EMAIL]

        # 3. User Statistics for Admin (Total count for this devotee)
        user_stats = {
            'total_count': Booking.objects.filter(devotee=booking.devotee).count()
        }

        # --- RECIPIENTS ---
        # A. Devotee
        # B. Primary Purohit
        # C. Admin (with extra details)

        recipients = [
            {'email': booking.devotee.email, 'is_admin': False, 'dashboard_url': f"{context['site_url']}/devotee/dashboard/"},
            {'email': booking.assigned_purohit.user.email, 'is_admin': False, 'dashboard_url': f"{context['site_url']}/purohit/dashboard/"},
            {'email': admin_emails, 'is_admin': True, 'dashboard_url': f"{context['site_url']}/admin-portal/"},
        ]

        for r_group in recipients:
            current_context = context.copy()
            current_context['is_admin'] = r_group['is_admin']
            current_context['dashboard_url'] = r_group['dashboard_url']
            if r_group['is_admin']:
                current_context['user_stats'] = user_stats

            html_content = render_to_string('dashboard/email/unified_booking_confirmation.html', current_context)
            text_content = strip_tags(html_content)
            
            subject = f"Booking Confirmation: {booking.puja.title if booking.puja else booking.service} (ID #{booking.id})"
            
            email_list = r_group['email'] if isinstance(r_group['email'], list) else [r_group['email']]
            
            # Remove any empty or invalid emails
            email_list = [e for e in email_list if e and '@' in e]
            
            if email_list:
                email = EmailMultiAlternatives(
                    subject,
                    text_content,
                    settings.DEFAULT_FROM_EMAIL,
                    email_list
                )
                email.attach_alternative(html_content, "text/html")
                email.send()
                
        return f"Notifications sent for Booking #{booking_id}"

    except Booking.DoesNotExist:
        logger.error(f"Booking #{booking_id} not found for notification.")
    except Exception as e:
        logger.error(f"Error in send_unified_booking_notification_task: {str(e)}")
        raise e
