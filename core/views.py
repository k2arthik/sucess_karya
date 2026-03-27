from django import forms
from django.shortcuts import render, get_object_or_404, redirect
from decimal import Decimal
from django.db import models
from django.urls import reverse
import threading
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from .models import (
    PriestProfile, DevoteeProfile, PriestAvailability, Booking, NewsletterSubscriber,
    Photo, Video, Blog, BookingAdditionalPriest, BookingFeedback, BookingEnquiry,
    Puja, PujaCategory, EnquiryCategory,
    HomeHeroConfig, SpiritualJourneyStep, SankalpPillar, Testimonial, HomeAboutConfig
)
from .utils.booking_status import complete_due_bookings
from django.core.paginator import Paginator
from django.http import JsonResponse, HttpResponse
from django.template.loader import get_template
from xhtml2pdf import pisa
from payments.services.refund_service import calculate_refund_amount, process_refund
import json
from django.core.exceptions import ValidationError
from .forms import (
    PriestRegistrationForm, PriestLoginForm, PriestEditForm, 
    DevoteeRegistrationForm, PurohitResetPasswordForm
)
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from django.utils import timezone
from datetime import datetime, time, timedelta
from django.db.models import Q, Prefetch
from django.core.mail import send_mail
from django.conf import settings
import random
import os
import uuid
from django.core.files.storage import default_storage
from django.core.files.base import ContentFile

def log_debug(message):
    """Log debug messages to a file with robust encoding."""
    log_path = os.path.join(settings.BASE_DIR, 'debug_log.txt')
    try:
        with open(log_path, 'a', encoding='utf-8') as f:
            timestamp = timezone.now().strftime("%Y-%m-%d %H:%M:%S")
            f.write(f"[{timestamp}] {message}\n")
    except Exception as e:
        print(f"Error writing to log: {str(e)}")

def format_time_display(time_obj):
    """Helper to format time for emails."""
    if not time_obj: return ""
    if isinstance(time_obj, str):
        # Already a string? try to parse if needed or return as is
        return time_obj
    return time_obj.strftime("%I:%M %p")

def get_service_title(service_slug):
    """Helper to get Puja title by slug with a safe fallback."""
    title = Puja.objects.filter(slug=service_slug).values_list('title', flat=True).first()
    return title or service_slug.replace('-', ' ').title()

def get_service_by_slug(service_slug):
    """Helper to fetch active Puja by slug with fuzzy alias matching."""
    from django.http import Http404
    service = Puja.objects.filter(slug=service_slug, is_active=True).first()
    if not service and service_slug:
        term = service_slug.lower().strip()
        # Aliases for Ganesh/Ganapathi
        if any(x in term for x in ['ganapathi', 'vinayaka', 'pillayar', 'ganesh']):
            service = Puja.objects.filter(slug__icontains='ganesh', is_active=True).first()
        
        # General fallback by title matching
        if not service:
            service = Puja.objects.filter(title__icontains=term.replace('-', ' '), is_active=True).first()
            
    if not service:
        raise Http404(f"Divine service '{service_slug}' not found")
    return service


def save_temp_file(file_obj):
    """Helper to save a file temporarily in MEDIA_ROOT/temp_registrations/"""
    if not file_obj:
        return None
    try:
        # Create a unique temp name
        ext = os.path.splitext(file_obj.name)[1]
        temp_filename = f"reg_{uuid.uuid4().hex}{ext}"
        temp_path = os.path.join('temp_registrations', temp_filename)
        path = default_storage.save(temp_path, ContentFile(file_obj.read()))
        return path
    except Exception as e:
        log_debug(f"Error saving temp file: {e}")
        return None


def home(request):
    """Render the home page with dynamic configuration."""
    featured_services = Puja.objects.filter(is_active=True, is_featured=True).order_by('display_order', 'title')[:8]
    
    # Home Page Configs
    hero_config = HomeHeroConfig.objects.filter(is_active=True).first()
    journey_steps = SpiritualJourneyStep.objects.all().order_by('display_order', 'step_number')
    pillars = SankalpPillar.objects.all().order_by('display_order', 'title')
    testimonials = Testimonial.objects.filter(is_active=True).order_by('display_order', '-date_added')
    about_config = HomeAboutConfig.objects.first()
    photos = Photo.objects.all().order_by('-created_at')[:6]
    videos = Video.objects.all().order_by('-created_at')[:3]

    return render(request, 'pages/home.html', {
        'featured_services': featured_services,
        'hero': hero_config,
        'journey_steps': journey_steps,
        'pillars': pillars,
        'testimonials': testimonials,
        'about': about_config,
        'photos': photos,
        'videos': videos,
    })

def about(request):
    """Render the about page."""
    return render(request, 'pages/about.html')

def services(request):
    """Render the services page."""
    categories = (
        PujaCategory.objects.filter(is_active=True)
        .prefetch_related(
            Prefetch(
                'pujas',
                queryset=Puja.objects.filter(is_active=True).order_by('display_order', 'title')
            )
        )
        .order_by('display_order', 'name')
    )
    return render(request, 'pages/services.html', {
        'service_categories': categories,
        'parent_booking_id': request.GET.get('parent_booking_id', '')
    })

def service_detail(request, service_slug):
    """Render the detailed page for a specific service."""
    service = get_service_by_slug(service_slug)
    required_purohits = service.required_purohits

    context = {
        'service': service,
        'service_slug': service_slug,
        'today_date': timezone.localtime(timezone.now()).date().isoformat(),
        'parent_booking_id': request.GET.get('parent_booking_id', '')
    }
    return render(request, 'pages/service_detail.html', context)

def temples(request):
    """Render the temples page."""
    return render(request, 'pages/temples.html')

def contact(request):
    """Handle contact form submission and render page."""
    if request.method == 'POST':
        name = request.POST.get('name')
        email = request.POST.get('email')
        mobile = request.POST.get('mobile')
        service = request.POST.get('service', 'Not Specified')
        message = request.POST.get('message')
        
        log_debug(f"Contact form submitted by {name} ({email})")
        
        # 1. Email to Admin
        admin_emails = list(User.objects.filter(is_superuser=True).exclude(email='').values_list('email', flat=True)) or [settings.DEFAULT_FROM_EMAIL]
        admin_body = (
            f"New Contact Form Submission\n\n"
            f"Name: {name}\n"
            f"Email: {email}\n"
            f"Phone: {mobile}\n"
            f"Service: {service}\n"
            f"Message: {message}\n"
        )
        
        try:
            # Notify Admins
            send_mail(
                f'New Inquiry: {name}',
                admin_body,
                settings.DEFAULT_FROM_EMAIL,
                admin_emails,
                fail_silently=True
            )
            
            # 2. Confirmation to User
            user_body = (
                f"Namaste {name},\n\n"
                f"Thank you for reaching out to Karya Siddhi Pooja Services.\n\n"
                f"We have received your message regarding '{service}' and our representative will contact you shortly at {mobile} or via this email.\n\n"
                f"Your Message Summary:\n\"{message}\"\n\n"
                f"Regards,\nKarya Siddhi Team"
            )
            send_mail(
                'Thank you for contacting Karya Siddhi',
                user_body,
                settings.DEFAULT_FROM_EMAIL,
                [email],
                fail_silently=True
            )
            
            return redirect('contact_success')
        except Exception as e:
            log_debug(f"Error sending contact emails: {e}")
            messages.error(request, "There was an error sending your message. Please try again or call us directly.")
            
    return render(request, 'pages/contact.html')

def contact_success(request):
    """Render the contact success page with auto-redirect logic."""
    return render(request, 'pages/contact_success.html')

def subscribe_newsletter(request):
    """Handle newsletter subscription via AJAX with duplicate checks."""
    if request.method == 'POST':
        email = request.POST.get('email', '').strip().lower()
        if not email:
            return JsonResponse({'status': 'error', 'message': 'Email is required.'}, status=400)
        
        # Check if already subscribed
        if NewsletterSubscriber.objects.filter(email=email).exists():
            return JsonResponse({'status': 'exists', 'message': 'You have already subscribed.'})
        
        log_debug(f"Newsletter subscription request for: {email}")
        
        # 1. Email to Admin
        admin_emails = list(User.objects.filter(is_superuser=True).exclude(email='').values_list('email', flat=True)) or [settings.DEFAULT_FROM_EMAIL]
        admin_body = f"New Newsletter Subscriber\n\nEmail: {email}\n\nThis user wants to receive Dharmic updates."
        
        try:
            # Save to database
            NewsletterSubscriber.objects.create(email=email)
            
            # Notify Admins
            send_mail(
                'New Newsletter Subscriber',
                admin_body,
                settings.DEFAULT_FROM_EMAIL,
                admin_emails,
                fail_silently=True
            )
            
            # 2. Confirmation to User
            user_body = (
                f"Namaste,\n\n"
                f"Thank you for joining the Karya Siddhi spiritual community.\n\n"
                f"You are now subscribed to receive our daily panchang updates, ritual guides, and special temple event notifications.\n\n"
                f"Stay blessed,\nKarya Siddhi Team"
            )
            send_mail(
                'Welcome to Karya Siddhi Community',
                user_body,
                settings.DEFAULT_FROM_EMAIL,
                [email],
                fail_silently=True
            )
            
            return JsonResponse({'status': 'success', 'message': 'Successfully subscribed.'})
        except Exception as e:
            log_debug(f"Error in newsletter subscription: {e}")
            return JsonResponse({'status': 'error', 'message': 'Internal server error.'}, status=500)
            
    return JsonResponse({'status': 'error', 'message': 'Invalid request method.'}, status=405)

def login_view(request):
    """Handle Devotee login."""
    log_debug(f"login_view called with method {request.method}")
    next_url = request.GET.get('next') or request.POST.get('next') or ''

    def get_role_based_redirect(user, target_url):
        # 1. Never redirect back to login/logout pages
        forbidden_paths = [reverse('login'), reverse('admin_login'), reverse('purohit_login'), reverse('logout')]
        if target_url in forbidden_paths or not target_url:
            target_url = None

        # 2. Check Role permissions for 'next' target
        if target_url:
            is_admin_path = target_url.startswith('/admin-portal/') or target_url.startswith('/admin-bookings/')
            is_priest_path = target_url.startswith('/purohit/')
            
            if is_admin_path and not user.is_superuser:
                messages.error(request, "Access denied. Admin portal requires administrator privileges.")
                target_url = None
            elif is_priest_path and not hasattr(user, 'priest_profile'):
                messages.error(request, "Access denied. Priest portal requires a Purohit profile.")
                target_url = None

        if target_url:
            return target_url

        # 3. Default Dashboards
        if hasattr(user, 'priest_profile'):
            return reverse('purohit_dashboard')
        if user.is_superuser:
            return reverse('admin_dashboard')
        return reverse('devotee_dashboard')

    if request.user.is_authenticated:
        log_debug(f"User already authenticated: {request.user}")
        return redirect(get_role_based_redirect(request.user, next_url))

    if request.method == 'POST':
        login_id = request.POST.get('login_id') or request.POST.get('mobile') # Compatibility with old templates during transition
        if login_id:
            login_id = login_id.strip()
            
        password = request.POST.get('password')
        log_debug(f"Login attempt for login_id: {login_id}")

        user_obj = None
        if login_id and '@' in login_id:
            # Try to find user by email (case-insensitive)
            user_obj = User.objects.filter(email__iexact=login_id).first()
        else:
            # Try to find Devotee by mobile
            devotee_profile = DevoteeProfile.objects.filter(mobile=login_id).first()
            if devotee_profile:
                user_obj = devotee_profile.user

        if user_obj:
            user = authenticate(request, username=user_obj.username, password=password)
            if user is not None:
                login(request, user)
                return redirect(get_role_based_redirect(user, next_url))
            else:
                messages.error(request, "Invalid credentials.")
        else:
            messages.error(request, "Account with this mobile number or email does not exist.")

    return render(request, 'pages/login.html', {'next': next_url})

def signup_selector_view(request):
    """Render the signup selector page."""
    return render(request, 'pages/signup_selector.html')

def signup_view(request):
    """
    Handle Devotee registration - Step 1: Validate form + Captcha, send OTP.
    Step 2 (OTP verification) handled by otp_verify_view.
    """
    log_debug(f"signup_view called with method {request.method}")
    if request.user.is_authenticated:
        return redirect('devotee_dashboard')

    if request.method == 'POST':
        form = DevoteeRegistrationForm(request.POST)
        if form.is_valid():
            log_debug("DevoteeRegistrationForm is valid")
            email = form.cleaned_data['email']

            # Store registration data in session temporarily
            request.session['pending_registration'] = {
                'type': 'devotee',
                'email': email,
                'password': form.cleaned_data['password'],
                'fullname': form.cleaned_data['fullname'],
                'mobile': form.cleaned_data['mobile'],
                'address': form.cleaned_data.get('address', ''),
            }

            # Generate and send OTP via email
            from .otp_utils import create_and_send_otp
            create_and_send_otp(email=email, purpose='registration')
            log_debug(f"OTP sent to {email}")

            messages.info(request, f"A 6-digit OTP has been sent to {email}. Please enter it to complete your registration.")
            return redirect('otp_verify')
        else:
            log_debug(f"DevoteeRegistrationForm is INVALID: {form.errors}")
    else:
        # Pre-fill from session if available
        pending = request.session.get('pending_registration')
        initial_data = {}
        if pending and pending.get('type') == 'devotee':
            initial_data = {
                'fullname': pending.get('fullname'),
                'mobile': pending.get('mobile'),
                'email': pending.get('email'),
                'address': pending.get('address'),
            }
        form = DevoteeRegistrationForm(initial=initial_data)
    return render(request, 'pages/signup.html', {'form': form})


def otp_verify_view(request):
    """
    Step 2 of registration: Verify OTP and create user account atomically.
    Works for both Devotee and Purohit registrations.
    """
    from .otp_utils import verify_otp
    from .forms import OTPVerificationForm
    from django.db import transaction

    pending = request.session.get('pending_registration')
    if not pending:
        messages.error(request, "Session expired or invalid access. Please start registration again.")
        return redirect('signup')

    user_type = pending.get('type', 'devotee')
    email = pending.get('email', '')
    
    log_debug(f"[OTP VIEW DEBUG] Session pending data: {pending}")

    if request.method == 'POST':
        form = OTPVerificationForm(request.POST)
        if form.is_valid():
            otp_code = form.cleaned_data['otp_code']
            if verify_otp(email=email, otp_code=otp_code, purpose='registration'):
                try:
                    with transaction.atomic():
                        # Create User Account
                        username = email.split('@')[0] + "_" + str(User.objects.count())
                        user = User.objects.create_user(username=username, email=email, password=pending['password'])

                        if user_type == 'devotee':
                            profile = DevoteeProfile.objects.create(
                                user=user,
                                fullname=pending['fullname'],
                                mobile=pending['mobile'],
                                address=pending.get('address', ''),
                            )
                            # Admin Notification
                            from .utils.devotee_approval import send_devotee_registration_admin_notification
                            threading.Thread(target=send_devotee_registration_admin_notification, args=(profile,)).start()
                            
                            # Auto-login
                            login(request, user)
                            
                            redirect_target = 'devotee_dashboard'
                            success_msg = "Registration successful! Welcome to your dashboard."
                        else:  # purohit
                            from .utils.purohit_approval import send_purohit_registration_admin_notification
                            profile = PriestProfile.objects.create(
                                user=user,
                                fullname=pending['fullname'],
                                mobile=pending['mobile'],
                                experience=pending.get('experience', 0),
                                language=pending.get('language', []),
                                location=pending.get('location', ''),
                                specialization=pending.get('specialization', ''),
                                gothram=pending.get('gothram', ''),
                                qualification=pending.get('qualification', ''),
                                qualification_place=pending.get('qualification_place', ''),
                                formal_vedic_training=pending.get('formal_vedic_training', False),
                                knows_smaardham=pending.get('knows_smaardham', False),
                                organize_scientifically=pending.get('organize_scientifically', False),
                                can_perform_rituals=pending.get('can_perform_rituals', True),
                                services=pending.get('services', []),
                                status='PENDING'
                            )
                            # Handle persisted files from Step 1
                            temp_files = request.session.get('pending_priest_files', {})
                            try:
                                if temp_files.get('photo') and default_storage.exists(temp_files['photo']):
                                    with default_storage.open(temp_files['photo']) as f:
                                        profile.photo.save(os.path.basename(temp_files['photo']), f, save=False)
                                
                                if temp_files.get('certificate') and default_storage.exists(temp_files['certificate']):
                                    with default_storage.open(temp_files['certificate']) as f:
                                        profile.certificate.save(os.path.basename(temp_files['certificate']), f, save=False)
                                        
                                if temp_files.get('id_proof') and default_storage.exists(temp_files['id_proof']):
                                    with default_storage.open(temp_files['id_proof']) as f:
                                        profile.id_proof.save(os.path.basename(temp_files['id_proof']), f, save=False)
                                
                                profile.save()
                                
                                # Notify Admin (In background thread to optimize response time)
                                from .utils.purohit_approval import send_purohit_registration_admin_notification
                                threading.Thread(target=send_purohit_registration_admin_notification, args=(profile,)).start()

                                # Cleanup temp files
                                for key, path in temp_files.items():
                                    if path and default_storage.exists(path):
                                        default_storage.delete(path)
                            except Exception as fe:
                                log_debug(f"Error restoring files from temp storage: {fe}")

                            redirect_target = 'purohit_login'
                            success_msg = "Registration successful! Please wait for admin approval."

                    # Send welcome emails
                    try:
                        fullname = pending.get('fullname', 'User')
                        if user_type == 'devotee':
                            send_mail(
                                'Welcome to Karya Siddhi',
                                f'Hello {fullname},\n\nThank you for registering as a Devotee on Karya Siddhi. Your spiritual journey starts here.',
                                settings.DEFAULT_FROM_EMAIL,
                                [email],
                                fail_silently=True,
                            )
                            # Admin Notification
                            send_mail(
                                'New Devotee Registration',
                                f'A new devotee has registered:\nName: {fullname}\nEmail: {email}',
                                settings.DEFAULT_FROM_EMAIL,
                                [settings.DEFAULT_FROM_EMAIL],
                                fail_silently=True,
                            )
                        else:
                            send_mail(
                                'Welcome to Karya Siddhi - Priest Registration',
                                f'Hello {fullname},\n\nYour registration as a Purohit is successful.',
                                settings.DEFAULT_FROM_EMAIL,
                                [email],
                                fail_silently=True,
                            )
                            # Admin Notification
                            send_mail(
                                'New Priest Registration',
                                f'A new priest has registered:\nName: {fullname}\nEmail: {email}\nMobile: {pending.get("mobile", "N/A")}',
                                settings.DEFAULT_FROM_EMAIL,
                                [settings.DEFAULT_FROM_EMAIL],
                                fail_silently=True,
                            )
                    except Exception as e:
                        log_debug(f"Email error after registration: {e}")

                    # Clear session
                    del request.session['pending_registration']
                    messages.success(request, success_msg)
                    return redirect(redirect_target)

                except Exception as e:
                    log_debug(f"Error creating user after OTP verification: {e}")
                    messages.error(request, "Registration failed due to a server error. Please try again.")
            else:
                messages.error(request, "Invalid or expired OTP. Please try again or request a new OTP.")
    else:
        form = OTPVerificationForm()

    return render(request, 'pages/otp_verify.html', {
        'form': form,
        'email': email,
        'user_type': user_type,
    })


def resend_otp(request):
    """
    Resend OTP using the info already in the session.
    Prevents users from having to re-enter all registration details.
    """
    pending = request.session.get('pending_registration')
    if not pending:
        messages.error(request, "Session expired. Please start registration again.")
        return redirect('signup_selector')

    email = pending.get('email')
    if not email:
        messages.error(request, "Invalid session data. Please start registration again.")
        return redirect('signup_selector')

    from .otp_utils import create_and_send_otp
    create_and_send_otp(email=email, purpose='registration')
    
    messages.success(request, f"A new OTP has been sent to {email}.")
    return redirect('otp_verify')


def blogs(request):
    """Render the blogs page with pagination."""
    blog_list = Blog.objects.all().order_by('-date', '-created_at')
    paginator = Paginator(blog_list, 9) # 9 cards per page as requested
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    return render(request, 'pages/blogs.html', {'page_obj': page_obj})

def photos_view(request):
    """Render the photos page with pagination."""
    photo_list = Photo.objects.all().order_by('-created_at')
    paginator = Paginator(photo_list, 9) # 9 cards per page as requested
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    return render(request, 'pages/photos.html', {'page_obj': page_obj})

def videos_view(request):
    """Render the videos page with pagination."""
    video_list = Video.objects.all().order_by('-created_at')
    paginator = Paginator(video_list, 9) # 9 cards per page as requested
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    return render(request, 'pages/videos.html', {'page_obj': page_obj})

def cart(request):
    """Render the cart/checkout page."""
    if not request.user.is_authenticated:
        messages.info(request, "Please login as a devotee to view your cart.")
        return redirect('login')
        
    if hasattr(request.user, 'priest_profile') or request.user.is_superuser:
        messages.warning(request, "Admins and Purohits cannot access the shopping cart.")
        return redirect('purohit_dashboard' if hasattr(request.user, 'priest_profile') else 'admin_dashboard')
        
    cart_items = Booking.objects.filter(devotee=request.user, status='in_cart').order_by('-created_at')
    total_amount = sum(item.amount or 0 for item in cart_items)
    
    # Calculate Remaining Lock Time
    remaining_seconds = None
    token = request.session.get('booking_lock_token')
    if token and cart_items.exists():
        from core.models import TemporarySlotLock
        from django.utils import timezone
        # Get active locks for this session (even if expired) to display the "EXPIRED" state correctly
        session_locks = TemporarySlotLock.objects.filter(token=token, is_active=True).order_by('-expires_at')
        if session_locks.exists():
            first_lock = session_locks.first()
            time_diff = first_lock.expires_at - timezone.now()
            remaining_seconds = int(time_diff.total_seconds())
    
    return render(request, 'pages/cart.html', {
        'cart_items': cart_items,
        'total_amount': total_amount,
        'cart_count': cart_items.count(),
        'remaining_seconds': remaining_seconds
    })

@login_required
def remove_from_cart(request, booking_id):
    """Remove a booking from the cart."""
    booking = get_object_or_404(Booking, id=booking_id, devotee=request.user, status='in_cart')
    
    # Release temporary lock for this specific slot
    token = request.session.get('booking_lock_token')
    if token and booking.assigned_purohit:
        TemporarySlotLock.objects.filter(
            token=token,
            priest=booking.assigned_purohit,
            date=booking.booking_date,
            start_time=booking.start_time
        ).update(is_active=False)

    booking.delete()
    messages.success(request, "Item removed from cart.")
    return redirect('cart')

@login_required
def clear_cart(request):
    """Clear all items in the cart."""
    cart_items = Booking.objects.filter(devotee=request.user, status='in_cart')
    
    # Release all temporary locks for this session
    token = request.session.get('booking_lock_token')
    if token:
        TemporarySlotLock.objects.filter(token=token).update(is_active=False)

    cart_items.delete()
    messages.success(request, "Cart cleared.")
    return redirect('cart')

def purohit_login(request):
    """Handle Priest login."""
    next_url = request.GET.get('next') or request.POST.get('next') or ''
    
    if request.user.is_authenticated:
        if hasattr(request.user, 'priest_profile'):
            return redirect('purohit_dashboard')
        else:
            messages.error(request, "You are already logged in as a devotee.")
            return redirect('devotee_dashboard')
            
    if request.method == 'POST':
        form = PriestLoginForm(request.POST)
        if form.is_valid():
            login_id = form.cleaned_data['login_id']
            if login_id:
                login_id = login_id.strip()
                
            password = form.cleaned_data['password']
            
            user_obj = None
            if login_id and '@' in login_id:
                # Try as email (case-insensitive)
                user_obj = User.objects.filter(email__iexact=login_id).first()
            else:
                # Try as mobile
                priest_profile = PriestProfile.objects.filter(mobile=login_id).first()
                if priest_profile:
                    user_obj = priest_profile.user

            if user_obj:
                # Use the associated User's username for authentication
                user = authenticate(request, username=user_obj.username, password=password)
                if user is not None:
                    # Additional check: ensure this user is actually a Purohit and is APPROVED
                    if hasattr(user, 'priest_profile'):
                        profile = user.priest_profile
                        if profile.status == 'APPROVED':
                            login(request, user)
                            target = next_url if (next_url and not next_url.startswith('/admin')) else 'purohit_dashboard'
                            return redirect(target)
                        elif profile.status == 'PENDING':
                            messages.warning(request, "Your account is pending approval from the administrator. You will be notified once it's active.")
                        else:
                            messages.error(request, "Your account has been rejected. Please contact support for more information.")
                    else:
                        messages.error(request, "This account is not registered as a Purohit.")
                else:
                    messages.error(request, "Invalid credentials.")
            else:
                messages.error(request, "Account with this mobile number or email does not exist.")
    else:
        form = PriestLoginForm()
    return render(request, 'pages/purohit_login.html', {'form': form, 'next': next_url})

def purohit_signup(request):
    """
    Handle Priest registration - Step 1: Validate form + Captcha, send OTP.
    Step 2 (OTP verification) shared with signup_view via otp_verify_view.
    """
    log_debug(f"purohit_signup called with method {request.method}")
    if request.user.is_authenticated and hasattr(request.user, 'priest_profile'):
        return redirect('purohit_dashboard')

    if request.method == 'POST':
        form = PriestRegistrationForm(request.POST, request.FILES)
        if form.is_valid():
            log_debug("PriestRegistrationForm is valid")
            email = form.cleaned_data['email']
            
            # Generate and send OTP via email
            from .otp_utils import create_and_send_otp
            create_and_send_otp(email=email, purpose='registration')

            # Save uploaded files temporarily (Step 1 -> Step 2 transition)
            photo_path = save_temp_file(request.FILES.get('photo'))
            cert_path = save_temp_file(request.FILES.get('certificate'))
            id_path = save_temp_file(request.FILES.get('id_proof'))

            # Store registration data in session temporarily
            request.session['pending_registration'] = {
                'type': 'purohit',
                'email': email,
                'password': form.cleaned_data['password'],
                'fullname': form.cleaned_data.get('fullname', ''),
                'mobile': form.cleaned_data.get('mobile', ''),
                'experience': form.cleaned_data.get('experience', 0),
                'language': form.cleaned_data.get('language', ''),
                'location': form.cleaned_data.get('location', ''),
                'specialization': form.cleaned_data.get('specialization', ''),
                'gothram': form.cleaned_data.get('gothram', ''),
                'qualification': form.cleaned_data.get('qualification', ''),
                'qualification_place': form.cleaned_data.get('qualification_place', ''),
                'formal_vedic_training': form.cleaned_data.get('formal_vedic_training', False),
                'knows_smaardham': form.cleaned_data.get('knows_smaardham', False),
                'organize_scientifically': form.cleaned_data.get('organize_scientifically', False),
                'can_perform_rituals': form.cleaned_data.get('can_perform_rituals', True),
                'services': [s.strip() for s in request.POST.getlist('services')],
            }
            request.session['pending_priest_files'] = {
                'photo': photo_path,
                'certificate': cert_path,
                'id_proof': id_path,
            }
            log_debug(f"OTP sent to {email} for purohit registration. Files saved temp.")

            messages.info(request, f"A 6-digit OTP has been sent to {email}. Please verify to complete registration.")
            return redirect('otp_verify')
        else:
            log_debug(f"PriestRegistrationForm is INVALID: {form.errors}")
    else:
        # Pre-fill from session if available
        pending = request.session.get('pending_registration')
        initial_data = {}
        if pending and pending.get('type') == 'purohit':
            initial_data = {
                'fullname': pending.get('fullname'),
                'mobile': pending.get('mobile'),
                'email': pending.get('email'),
                'experience': pending.get('experience'),
                'language': pending.get('language'),
                'location': pending.get('location'),
                'specialization': pending.get('specialization'),
                'gothram': pending.get('gothram'),
                'qualification': pending.get('qualification'),
                'qualification_place': pending.get('qualification_place'),
                'formal_vedic_training': pending.get('formal_vedic_training'),
                'knows_smaardham': pending.get('knows_smaardham'),
                'organize_scientifically': pending.get('organize_scientifically'),
                'can_perform_rituals': pending.get('can_perform_rituals'),
            }
        form = PriestRegistrationForm(initial=initial_data)
    from .models import Puja
    services = Puja.objects.filter(is_active=True).order_by('display_order', 'title')
    return render(request, 'pages/purohit_signup.html', {'form': form, 'services': services})
    
def _handle_priest_booking_action(request, profile):
    """
    Shared helper to handle POST actions for booking updates (Accept/Reject/Cancel).
    Used by priest_bookings and purohit_dashboard.
    Returns a redirect response if an action was processed, otherwise None.
    """
    from .models import Booking
    from django.db.models import Q
    from django.utils import timezone
    from datetime import datetime, timedelta
    from django.core.mail import send_mail
    from django.conf import settings
    from django.contrib.auth.models import User
    
    if request.method != 'POST':
        return None

    booking_id = request.POST.get('booking_id')
    action = request.POST.get('action')
    new_status = request.POST.get('status')
    
    if not booking_id:
        return None

    # Determine redirect target based on current URL name
    current_url_name = request.resolver_match.url_name if request.resolver_match else 'priest_bookings'
    redirect_target = current_url_name if current_url_name in ['priest_bookings', 'purohit_dashboard'] else 'priest_bookings'

# Fetch the booking, ensuring it belongs to this priest (as primary or additional)
    # First try as primary priest
    booking = None
    is_additional_priest_action = False
    additional_priest_rel = None

    try:
        booking = Booking.objects.get(Q(pk=booking_id) & Q(assigned_purohit=profile))
    except Booking.DoesNotExist:
        pass

    if not booking:
        # Try as additional priest via BookingAdditionalPriest
        try:
            additional_priest_rel = BookingAdditionalPriest.objects.get(
                booking_id=booking_id,
                priest=profile
            )
            booking = additional_priest_rel.booking
            is_additional_priest_action = True
        except BookingAdditionalPriest.DoesNotExist:
            messages.error(request, "Booking not found or access denied.")
            return redirect(redirect_target)

    # --- If this priest is an additional priest, handle their individual status ---
    if is_additional_priest_action and additional_priest_rel:
        if action == 'purohit_cancel' or new_status == 'cancelled':
            if additional_priest_rel.status == 'confirmed':
                # 24h guard for confirmed additional priests
                booking_datetime = timezone.make_aware(datetime.combine(booking.booking_date, booking.start_time))
                if booking_datetime < timezone.now() + timedelta(hours=24):
                    messages.error(request, "Cancellations must be made at least 24 hours before the Puja time.")
                    return redirect(redirect_target)

            additional_priest_rel.status = 'cancelled_by_purohit'
            additional_priest_rel.save()
            booking.extra_priest_cancelled = True
            booking.save(skip_validation=True)
            booking.restore_slot_availability(priest=profile)
            # Notify relevant parties
            try:
                service_title = get_service_title(booking.service)
                admin_emails = list(User.objects.filter(is_superuser=True).exclude(email='').values_list('email', flat=True)) or [settings.DEFAULT_FROM_EMAIL]
                
                # Reassignment URL for Admin
                site_url = getattr(settings, 'SITE_URL', 'http://127.0.0.1:8000')
                reassign_url = f"{site_url}/admin-bookings/{booking.id}/reassign/?role=extra&relation_id={additional_priest_rel.id}"
                devotee_dashboard_url = f"{site_url}/devotee/dashboard/"

                send_mail(
                    f'Additional Priest Removed from Booking #{booking.id}',
                    f"Hello {booking.devotee_name},\n\nPurohit {profile.fullname} has withdrawn from your booking for '{service_title}' on {booking.booking_date}.\n\nOur admin team will follow up if reassignment is needed.\n\nYou can view your booking here: {devotee_dashboard_url}\n\nRegards,\nKarya Siddhi Team",
                    settings.DEFAULT_FROM_EMAIL,
                    [booking.devotee.email],
                    fail_silently=True,
                )
                send_mail(
                    f'[Alert] Additional Priest Withdrew from Booking #{booking.id}',
                    f"Purohit {profile.fullname} has withdrawn from Booking #{booking.id} ({service_title}) on {booking.booking_date}.\n"
                    f"Devotee: {booking.devotee_name} ({booking.devotee_phone})\n\n"
                    f"Action Required: Please reassign another additional priest.\n"
                    f"Reassign Link: {reassign_url}\n"
                    f"Admin Portal: {site_url}/admin-portal/",
                    settings.DEFAULT_FROM_EMAIL,
                    admin_emails,
                    fail_silently=True,
                )
            except Exception as e:
                log_debug(f"Email error on additional priest cancellation: {e}")
            messages.success(request, "You have withdrawn from this booking.")
            return redirect(redirect_target)

        elif new_status == 'confirmed':
            additional_priest_rel.status = 'confirmed'
            additional_priest_rel.save()
            try:
                service_title = get_service_title(booking.service)
                site_url = getattr(settings, 'SITE_URL', 'http://127.0.0.1:8000')
                priest_dashboard_url = f"{site_url}/purohit/dashboard/"
                devotee_dashboard_url = f"{site_url}/devotee/dashboard/"
                
                send_mail(
                    f'You confirmed Booking #{booking.id}',
                    f"Hello {profile.fullname},\n\nYou have confirmed your role as additional priest for '{service_title}' on {booking.booking_date}.\n\nDevotee: {booking.devotee_name} ({booking.devotee_phone})\n\nView details on your dashboard: {priest_dashboard_url}\n\nRegards,\nKarya Siddhi Team",
                    settings.DEFAULT_FROM_EMAIL,
                    [request.user.email],
                    fail_silently=True,
                )
                send_mail(
                    f'Additional Priest Confirmed for Booking #{booking.id}',
                    f"Purohit {profile.fullname} has confirmed their role as additional priest for '{service_title}' on {booking.booking_date}.\nDevotee: {booking.devotee_name}\n\nView your booking here: {devotee_dashboard_url}",
                    settings.DEFAULT_FROM_EMAIL,
                    [booking.devotee.email],
                    fail_silently=True,
                )
            except Exception as e:
                log_debug(f"Email error on additional priest confirmation: {e}")
            messages.success(request, "You have confirmed this booking.")
            return redirect(redirect_target)

        messages.error(request, "Unknown action.")
        return redirect(redirect_target)



    # --- Case 1: Purohit explicit cancel action ---
    if action == 'purohit_cancel':
        if booking.status not in ['pending', 'confirmed']:
            messages.error(request, "This booking cannot be cancelled in its current status.")
            return redirect(redirect_target)

        # 24h guard
        booking_datetime = timezone.make_aware(datetime.combine(booking.booking_date, booking.start_time))
        if booking_datetime < timezone.now() + timedelta(hours=24):
            messages.error(request, "Cancellations must be made at least 24 hours before the Puja time.")
            return redirect(redirect_target)
        
        new_status = 'cancelled_by_purohit'
        booking.lead_priest_cancelled = True

    # --- Case 2: Status update (Accept/Reject) ---
    if not new_status:
        return None

    # STRICT RULE: Priest can only cancel/reject if puja is in valid state
    if new_status == 'cancelled':
        if not (booking.status in ['pending', 'confirmed', 'pending_payment', 'payment_completed']):
            messages.error(request, "Cancellation is not allowed for this booking status.")
            return redirect(redirect_target)
        
        # If already confirmed, enforce 24h rule
        if booking.status == 'confirmed':
            booking_datetime = timezone.make_aware(datetime.combine(booking.booking_date, booking.start_time))
            if booking_datetime < timezone.now() + timedelta(hours=24):
                messages.error(request, "Confirmed bookings can only be cancelled at least 24 hours before the Puja time.")
                return redirect(redirect_target)

    old_status = booking.status
    booking.status = new_status
    booking.save(skip_validation=True)
    
    # Restore availability if priest cancelled/rejected
    if new_status in ['cancelled', 'cancelled_by_purohit']:
        booking.restore_slot_availability(priest=profile)
    
    # --- Update Priest Performance & Notifications ---
    from .models import Notification, PriestPerformance
    performance, _ = PriestPerformance.objects.get_or_create(priest=profile)
    
    if new_status == 'confirmed' and old_status == 'pending':
        performance.total_assigned += 1
        performance.update_rating()
        # Notify Devotee
        Notification.objects.create(
            user=booking.devotee,
            title='Booking Confirmed!',
            message=f"Priest {profile.fullname} has confirmed your booking for {get_service_title(booking.service)}.",
            notification_type='booking_confirmed'
        )
    elif new_status in ['cancelled', 'cancelled_by_purohit']: # Priest Cancelled or Rejected
        performance.total_assigned += 1 
        if old_status == 'pending':
            performance.rejected_count += 1
        performance.update_rating()

        # Admin Reassignment URL
        site_url = settings.SITE_URL if hasattr(settings, 'SITE_URL') else 'http://localhost:8001'
        reassign_url = f"{site_url}/admin-bookings/{booking.id}/reassign/?role=lead"

        # Notify Admin
        admin_users = User.objects.filter(is_superuser=True)
        admin_emails = list(admin_users.exclude(email='').values_list('email', flat=True)) or [settings.DEFAULT_FROM_EMAIL]
        
        for admin in admin_users:
            Notification.objects.create(
                user=admin,
                title='Booking Action by Priest',
                message=f"Priest {profile.fullname} has {new_status}ed/rejected Booking #{booking.id}.",
                notification_type='booking_cancelled'
            )
        
        # Email Admin with Reassignment Link
        try:
            send_mail(
                f'[Alert] Priest {new_status.title()}ed Booking #{booking.id}',
                f"Purohit {profile.fullname} has {new_status}ed/rejected Booking #{booking.id} ({get_service_title(booking.service)}) on {booking.booking_date}.\n\n"
                f"Devotee: {booking.devotee_name} ({booking.devotee_phone})\n\n"
                f"Action Required: Please reassign another priest.\n"
                f"Reassign Link: {reassign_url}",
                settings.DEFAULT_FROM_EMAIL,
                admin_emails,
                fail_silently=True,
            )
        except Exception as ee:
            log_debug(f"Admin alert email failed: {ee}")
    elif new_status == 'completed' and old_status != 'completed':
        performance.completed_successful += 1
        performance.update_rating()
    
    # If rejected/cancelled, restore availability
    if new_status in ['cancelled', 'cancelled_by_purohit']:
        booking.restore_slot_availability()
    
    # Send status update email and notify admin
    try:
        service_title = get_service_title(booking.service)
        
        # Link for Admin to reassign
        reassign_url = f"{settings.SITE_URL if hasattr(settings, 'SITE_URL') else ''}/admin-bookings/{booking.id}/reassign/"
        
        # Metadata summary
        data_summary = (
            f"Booking ID: #{booking.id}\n"
            f"Service: {service_title}\n"
            f"Date: {booking.booking_date}\n"
            f"Slot: {booking.get_slot_type_display()}\n"
            f"Time: {format_time_display(booking.start_time)} - {format_time_display(booking.end_time)}\n"
        )
        
        # Baseline URLs
        site_url = getattr(settings, 'SITE_URL', 'http://127.0.0.1:8000')
        devotee_dashboard_url = f"{site_url}/devotee/dashboard/"
        priest_dashboard_url = f"{site_url}/purohit/dashboard/"
        admin_portal_url = f"{site_url}/admin-portal/"

        # 1. To Devotee: Direct status update
        if new_status == 'confirmed':
            devotee_subject = 'Booking CONFIRMED – Karya Siddhi'
            devotee_msg = (
                f"Namaste {booking.devotee_name},\n\n"
                f"Great news! Your booking for '{service_title}' has been CONFIRMED by Priest {profile.fullname}.\n\n"
                f"Booking Summary:\n{data_summary}\n"
                f"Priest Contact: {profile.fullname} ({profile.mobile})\n\n"
                f"The priest will reach out to you shortly. You can also view details on your dashboard:\n{devotee_dashboard_url}\n\n"
                f"Regards,\nKarya Siddhi Team"
            )
        elif new_status in ['cancelled', 'cancelled_by_purohit']:
            is_rejection = (old_status == 'pending')
            subject_prefix = 'Booking REJECTED' if is_rejection else 'Booking CANCELLED by Priest'
            devotee_subject = f'{subject_prefix} – Karya Siddhi'
            
            if is_rejection:
                reason_part = "could not be confirmed by the priest at this time."
            else:
                reason_part = "has been cancelled by the priest after initial acceptance."

            devotee_msg = (
                f"Namaste {booking.devotee_name},\n\n"
                f"We regret to inform you that your booking for '{service_title}' on {booking.booking_date} {reason_part}\n\n"
                f"Our admin team will reach out to you shortly to either reassign your request to another priest or process a full refund. You can track this in your dashboard: {devotee_dashboard_url}\n\n"
                f"Regards,\nKarya Siddhi Team"
            )
        else:
            devotee_subject = f'Booking Status Update: {new_status.capitalize()}'
            devotee_msg = (
                f"Namaste {booking.devotee_name},\n\n"
                f"The status of your booking has changed to: {new_status.capitalize()}.\n\n"
                f"Check your dashboard for updates: {devotee_dashboard_url}\n\n"
                f"Regards,\nKarya Siddhi Team"
            )

        try:
            devotee_email = getattr(booking.devotee, 'email', None) if booking.devotee else None
            if devotee_email:
                send_mail(
                    devotee_subject,
                    devotee_msg,
                    settings.DEFAULT_FROM_EMAIL,
                    [devotee_email],
                    fail_silently=True,
                )
        except Exception as e:
            log_debug(f"Error sending devotee status email for Booking #{booking.id}: {e}")
        
        # 2. To Admin: Report
        admin_emails = list(User.objects.filter(is_superuser=True).exclude(email='').values_list('email', flat=True)) or [settings.DEFAULT_FROM_EMAIL]
        
        if new_status == 'confirmed':
            admin_subject = f'[Confirmed] Booking #{booking.id} - {service_title}'
            admin_body = (
                f"A priest has accepted a booking request.\n\n"
                f"{data_summary}\n"
                f"{contact_details}\n"
                f"Status: CONFIRMED\n\n"
                f"View in Admin Portal: {admin_portal_url}\n\n"
                f"Regards,\nKarya Siddhi System"
            )
        elif new_status in ['cancelled', 'cancelled_by_purohit']:
            is_rejection = (old_status == 'pending')
            label = "REJECTED" if is_rejection else "CANCELLED BY PRIEST"
            admin_subject = f'[{label}] Booking #{booking.id} - {service_title}'
            admin_body = (
                f"The assigned priest has {label.lower()} the booking.\n\n"
                f"Action Required: Please reassign another priest if possible.\n\n"
                f"Reassign Link: {reassign_url}\n"
                f"Admin Portal: {admin_portal_url}\n\n"
                f"Summary:\n{data_summary}\n"
                f"{contact_details}\n\n"
                f"Regards,\nKarya Siddhi System"
            )
        else:
            admin_subject = f'Admin Alert: Booking #{booking.id} {new_status.capitalize()}'
            admin_body = (
                f"Booking Status Changed\n\n"
                f"Booking ID: #{booking.id}\n"
                f"Change: {old_status.capitalize()} -> {new_status.capitalize()}\n"
                f"Action By: {profile.fullname}\n"
                f"Devotee: {booking.devotee_name}\n"
                f"Service: {service_title}\n"
                f"Date: {booking.booking_date}\n\n"
                f"Admin Portal: {admin_portal_url}\n\n"
                f"Regards,\nKarya Siddhi System"
            )
        
        try:
            if admin_emails:
                send_mail(
                    admin_subject,
                    admin_body,
                    settings.DEFAULT_FROM_EMAIL,
                    admin_emails,
                    fail_silently=True,
                )
        except Exception as e:
            log_debug(f"Error sending admin status email for Booking #{booking.id}: {e}")

        # 3. To Priest: Confirmation of action
        if new_status == 'confirmed':
            priest_subject = f'Success: You accepted Booking #{booking.id}'
            priest_msg = (
                f"Hello {profile.fullname},\n\n"
                f"You have successfully CONFIRMED the booking for '{service_title}'.\n\n"
                f"{data_summary}\n"
                f"Devotee Contact: {booking.devotee_name} ({booking.devotee_phone})\n\n"
                f"Please ensure you arrive on time. View details on your dashboard: {priest_dashboard_url}\n\n"
                f"Regards,\nKarya Siddhi Team"
            )
        elif new_status in ['cancelled', 'cancelled_by_purohit']:
            is_rejection = (old_status == 'pending')
            label = "rejected" if is_rejection else "cancelled"
            priest_subject = f'Booking #{booking.id} {label.capitalize()}'
            priest_msg = (
                f"Hello {profile.fullname},\n\n"
                f"You have successfully {label} the booking for '{service_title}' on {booking.booking_date}.\n"
                f"The slot has been freed and the admin team has been notified for reassignment.\n\n"
                f"Manage your schedule here: {priest_dashboard_url}\n\n"
                f"Regards,\nKarya Siddhi Team"
            )
        else:
            priest_subject = f'Success: Status updated to {new_status.capitalize()}'
            priest_msg = (
                f"Hello {profile.fullname},\n\n"
                f"You have successfully marked Booking #{booking.id} as {new_status.capitalize()}.\n\n"
                f"Your dashboard has been updated to reflect this change: {priest_dashboard_url}\n\n"
                f"Regards,\nKarya Siddhi Team"
            )
            
        try:
            priest_email = getattr(request.user, 'email', None)
            if priest_email:
                send_mail(
                    priest_subject,
                    priest_msg,
                    settings.DEFAULT_FROM_EMAIL,
                    [priest_email],
                    fail_silently=True,
                )
        except Exception as e:
            log_debug(f"Error sending priest status update email for Booking #{booking.id}: {e}")
            
    except Exception as e:
        log_debug(f"Error in outer status update email preparation for Booking #{booking.id}: {e}")

    messages.success(request, f"Booking updated to {new_status.capitalize()}.")
    return redirect(redirect_target)

@login_required
def purohit_dashboard(request):
    """Render the Purohit dashboard."""
    try:
        profile = request.user.priest_profile
    except PriestProfile.DoesNotExist:
        messages.error(request, "You do not have a Purohit profile.")
        return redirect('home')
    
    # Auto-complete due bookings for this priest
    complete_due_bookings(
        Booking.objects.filter(
            Q(assigned_purohit=profile) |
            Q(additional_priest_relationships__priest=profile)
        ).distinct()
    )
        
    # Handle booking actions (Shared Helper)
    response = _handle_priest_booking_action(request, profile)
    if response:
        return response
        
    # Map service slugs/names to pretty titles for display
    # Map service slugs/names to pretty titles for display
    pretty_services = []
    
    # Handle cases where services might be stored as a string or list
    raw_services = profile.services
    if isinstance(raw_services, str):
        # Try to parse as JSON first in case it's a stringified list
        try:
            parsed = json.loads(raw_services)
            if isinstance(parsed, list):
                raw_services = parsed
            else:
                # Comma separated string
                raw_services = [s.strip() for s in raw_services.split(',') if s.strip()]
        except json.JSONDecodeError:
            # Not JSON, assume comma-separated
            raw_services = [s.strip() for s in raw_services.split(',') if s.strip()]
    
    # Ensure it's a list for iteration
    if not isinstance(raw_services, list):
        raw_services = []

    for s in raw_services:
        service_title = Puja.objects.filter(slug=s).values_list('title', flat=True).first()
        if service_title:
            pretty_services.append(service_title)
        else:
            pretty_services.append(s.strip())
            
    # Add dynamic booking data
    # Analytics for charts
    all_bookings = Booking.objects.filter(
        Q(assigned_purohit=profile) | Q(additional_priest_relationships__priest=profile)
    ).distinct()
    total_bookings = all_bookings.count()
    completed_bookings = all_bookings.filter(status='completed').count()
    accepted_bookings = all_bookings.filter(status='confirmed').count()
    rejected_bookings = all_bookings.filter(status__in=['cancelled', 'cancelled_by_purohit']).count()
    
    # Completion Rate formula: (Completed / Total) * 100
    completion_rate = 0
    if total_bookings > 0:
        completion_rate = round((completed_bookings / total_bookings) * 100)

    upcoming_bookings = all_bookings.filter(
        booking_date__gte=timezone.now().date()
    ).exclude(
        status__in=['cancelled', 'cancelled_by_purohit']
    ).distinct().order_by('booking_date', 'start_time')[:5]

    upcoming_availabilities = PriestAvailability.objects.filter(
        priest=profile,
        date__gte=timezone.now().date()
    ).order_by('date')[:10]

    # Calculate pending count (Primary + Additional)
    pending_primary = all_bookings.filter(status='pending').count()
    pending_additional = BookingAdditionalPriest.objects.filter(
        priest=profile, 
        status='pending',
        booking__status__in=['pending', 'confirmed', 'pending_payment', 'payment_completed']
    ).count()
    pending_count = pending_primary + pending_additional

    # --- FIX: Define additional_assignments BEFORE using it in the loop below ---
    additional_assignments = BookingAdditionalPriest.objects.filter(
        priest=profile
    ).select_related('booking', 'booking__assigned_purohit').order_by('-booking__booking_date')

    for b in upcoming_bookings:
        # Determine 24h guard (reused for both lead and assistant)
        booking_datetime = timezone.make_aware(datetime.combine(b.booking_date, b.start_time))
        is_safe_time = booking_datetime >= timezone.now() + timedelta(hours=24)

        if b.assigned_purohit == profile:
            b.assigned_status = b.status
            b.is_lead = True
            # Lead can cancel if booking.status is confirmed AND it's > 24h away
            b.can_cancel_self = (b.status == 'confirmed' and is_safe_time)
        else:
            # Check assignment through-model
            assignment = additional_assignments.filter(booking=b).first()
            b.assigned_status = assignment.status if assignment else b.status
            b.is_lead = False
            # Assistant can cancel if THEIR status is confirmed AND it's > 24h away
            b.can_cancel_self = (b.assigned_status == 'confirmed' and is_safe_time)

    # Format languages for display
    display_languages = ", ".join(profile.language) if profile.language else "Not specified"

    # --- Enhancement: Total Revenue (completed bookings) ---
    from django.db.models import Sum
    total_revenue = all_bookings.filter(status='completed').aggregate(
        total=Sum('amount')
    )['total'] or 0

    # --- Enhancement: Average Rating from PriestPerformance ---
    try:
        avg_rating = round(float(profile.performance.rating), 1)
    except Exception:
        avg_rating = 5.0

    # --- Enhancement: Total upcoming availability slots count ---
    total_upcoming_slots = PriestAvailability.objects.filter(
        priest=profile,
        date__gte=timezone.now().date()
    ).count()

    return render(request, 'pages/purohit_dashboard.html', {
        'profile': profile,
        'pretty_services': pretty_services,
        'display_languages': display_languages,
        'gothram': profile.gothram,
        'qualification': profile.qualification,
        'qualification_place': profile.qualification_place,
        'formal_vedic_training': profile.formal_vedic_training,
        'knows_smaardham': profile.knows_smaardham,
        'organize_scientifically': profile.organize_scientifically,
        'can_perform_rituals': profile.can_perform_rituals,
        'total_bookings': total_bookings,
        'completed_bookings': completed_bookings,
        'accepted_bookings': accepted_bookings,
        'rejected_bookings': rejected_bookings,
        'completion_rate': completion_rate,
        'total_revenue': total_revenue,
        'avg_rating': avg_rating,
        'total_upcoming_slots': total_upcoming_slots,
        'upcoming_bookings': upcoming_bookings,
        'upcoming_availabilities': upcoming_availabilities,
        'additional_assignments': additional_assignments,
        'pending_count': pending_count
    })
    
@login_required
def priest_availability(request):
    """View for managing priest availability."""
    return render(request, 'pages/priest_availability.html', {
        'today_date': timezone.now().date().isoformat()
    })


@login_required
def api_get_availability(request):
    """API to get availability for a specific date."""
    date_str = request.GET.get('date')
    if not date_str:
        return JsonResponse({'error': 'Date required'}, status=400)
    
    try:
        # Ensure user has a priest profile
        if not hasattr(request.user, 'priest_profile'):
             return JsonResponse({'error': 'Priest profile required'}, status=403)

        availability = PriestAvailability.objects.filter(
            priest=request.user.priest_profile,
            date=date_str
        ).first()
        
        if not availability:
            return JsonResponse({'exists': False})
        
        return JsonResponse({
            'exists': True,
            'morning': {
                'available': availability.morning_available,
                'start': availability.morning_start,
                'end': availability.morning_end
            },
            'afternoon': {
                'available': availability.afternoon_available,
                'start': availability.afternoon_start,
                'end': availability.afternoon_end
            },
            'evening': {
                'available': availability.evening_available,
                'start': availability.evening_start,
                'end': availability.evening_end
            },
            'custom_slots': availability.custom_slots,
            'notes': availability.notes
        })
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

@login_required
def api_save_availability(request):
    """API to save availability for a specific date."""
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)
    
    try:
        # Ensure user has a priest profile
        if not hasattr(request.user, 'priest_profile'):
             return JsonResponse({'error': 'Priest profile required'}, status=403)

        data = json.loads(request.body)
        date_str = data.get('date')
        
        if not date_str:
            return JsonResponse({'error': 'Date required'}, status=400)
        
        # Get or create availability object
        availability, created = PriestAvailability.objects.get_or_create(
            priest=request.user.priest_profile,
            date=date_str
        )
        
        # Update fields
        availability.morning_available = data.get('morning', {}).get('available', False)
        if availability.morning_available:
            availability.morning_start = data.get('morning', {}).get('start')
            availability.morning_end = data.get('morning', {}).get('end')
        else:
            availability.morning_start = None
            availability.morning_end = None
            
        availability.afternoon_available = data.get('afternoon', {}).get('available', False)
        if availability.afternoon_available:
            availability.afternoon_start = data.get('afternoon', {}).get('start')
            availability.afternoon_end = data.get('afternoon', {}).get('end')
        else:
            availability.afternoon_start = None
            availability.afternoon_end = None
            
        availability.evening_available = data.get('evening', {}).get('available', False)
        if availability.evening_available:
            availability.evening_start = data.get('evening', {}).get('start')
            availability.evening_end = data.get('evening', {}).get('end')
        else:
            availability.evening_start = None
            availability.evening_end = None
            
        availability.custom_slots = data.get('custom_slots', [])
        availability.notes = data.get('notes', '')
        
        availability.full_clean() # Run validation logic defined in model
        availability.save()
        
        return JsonResponse({'success': True, 'message': 'Availability saved successfully'})
        
    except ValidationError as e:
        return JsonResponse({'error': str(e)}, status=400)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

def api_public_priest_availability(request, priest_id):
    """Public API to get availability for a specific priest (for booking).
    
    Per redesign: always return slots regardless of PriestAvailability record.
    Booking should never be blocked by availability status.
    """
    try:
        lock_token = request.session.session_key
        date_str = request.GET.get('date')
        if not date_str:
            return JsonResponse({'error': 'Date required'}, status=400)
        
        priest = get_object_or_404(PriestProfile, pk=priest_id)
        
        # Availability record is optional — used only for notes
        availability = PriestAvailability.objects.filter(
            priest=priest,
            date=date_str
        ).first()

        # Always generate dynamic slots regardless of availability record
        from core.utils.slot_generator import SlotGeneratorService
        lock_token = request.session.get('booking_lock_token')
        
        dynamic_slots = SlotGeneratorService.generate_slots(
            date_str=date_str,
            priest=priest,
            session_lock_token=lock_token
        )

        # Enhance slots with priest_count (either 1 or 0 for a single priest API)
        for s in dynamic_slots:
            s['priest_count'] = 1 if s['available'] else 0

        return JsonResponse({
            'exists': True,
            'slots': dynamic_slots,
            'date': date_str,
            'notes': availability.notes if availability else '',
            'morning': any(s['available'] for s in dynamic_slots if s['start'] < '12:00'),
            'afternoon': any(s['available'] for s in dynamic_slots if '12:00' <= s['start'] < '17:00'),
            'evening': any(s['available'] for s in dynamic_slots if s['start'] >= '17:00'),
        })
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

def api_service_availability(request, service_slug):
    """API to get overall availability for a service across all priests, with per-slot counts."""
    lock_token = None
    service_obj = None
    try:
        from django.utils import timezone
        date_str = request.GET.get('date')
        if not date_str:
            return JsonResponse({'error': 'Date required'}, status=400)
            
        if service_slug and service_slug != 'custom':
            service_obj = Puja.objects.filter(slug=service_slug).first()
        
        # Optional slot parameters for filtering the available_priests list
        lock_token = request.session.get('booking_lock_token')
        slot_type = request.GET.get('slot_type')
        start_time_req = request.GET.get('start_time')
        end_time_req = request.GET.get('end_time')
        language_req = request.GET.get('language')
        
        # Optional priest_id to ensure they are included in candidates (fallback fix)
        priest_id = request.GET.get('priest_id')
        
        # 1. Find all priests offering this service
        all_priests = PriestProfile.objects.filter(status='APPROVED')
        candidate_priests = []
        if service_slug and service_slug != 'custom':
            # Create a set of potential matching keys (slug, title, etc.)
            search_term = service_slug.lower().strip()
            lookup_keys = {search_term, search_term.replace('-', ''), search_term.replace('-', ' ')}
            
            if service_obj:
                t = service_obj.title.lower().strip()
                lookup_keys.update([t, t.replace(' ', '-'), t.replace(' ', '')])
                
            # Special Alias handling (e.g., Ganesh vs Ganapathi)
            if 'ganesh' in search_term or (service_obj and 'ganesh' in service_obj.title.lower()):
                lookup_keys.update(['ganapathi', 'vinayaka', 'pillayar'])

            for p in all_priests:
                p_services = [s.lower().strip() for s in (p.services or [])]
                # Match if ANY of our lookup keys exist in the priest's service list
                if any(lk in p_services for lk in lookup_keys):
                    # Check language if requested
                    if language_req:
                        p_langs = [l.lower().strip() for l in (p.language or [])]
                        if language_req.lower().strip() in p_langs:
                            candidate_priests.append(p)
                    else:
                        candidate_priests.append(p)
        else:
            if language_req:
                for p in all_priests:
                    p_langs = [l.lower().strip() for l in (p.language or [])]
                    if language_req.lower().strip() in p_langs:
                        candidate_priests.append(p)
            else:
                candidate_priests = list(all_priests)

        if priest_id:
            try:
                # Ensure the specific priest being booked is ALWAYS in the candidate list
                spec_p = PriestProfile.objects.filter(id=priest_id).first()
                if spec_p and spec_p not in candidate_priests:
                    # Even if specific priest doesn't match language exactly, 
                    # if they are specifically requested we include them
                    candidate_priests.append(spec_p)
            except:
                pass
        
        # Initialize counts locally with explicit typing for Pyre
        m_count: int = 0
        a_count: int = 0
        e_count: int = 0
        custom_counts: dict[str, int] = {}
        
        availability_summary = {
            'morning_count': 0,
            'afternoon_count': 0,
            'evening_count': 0,
            'custom_slots': {}, # label: count
            'has_any': False,
            'available_priests': []
        }

        from core.utils.slot_generator import SlotGeneratorService
        lock_token = request.session.get('booking_lock_token')

        # 1. Fetch required priests for this service
        required_purohits = 1
        if service_obj:
            required_purohits = int(service_obj.required_purohits)

        # 2. Candidate priests already fetched above with priest_id fallback
        print(f"DEBUG: api_service_avail - Service: {service_slug}, Date_req: {date_str}, Candidates count: {len(candidate_priests)}")

        # 3. Generate dynamic slots for this date by unioning all candidate priest slots
        all_slots = []
        slot_fingerprints = set()
        
        booking_date = SlotGeneratorService.parse_date(date_str)
        date_str = booking_date.strftime('%Y-%m-%d') # Normalize for internal use
        
        # First, collect priest-specific slots (priest's own availability records take priority)
        priest_start_times = set()
        for priest in candidate_priests:
            p_slots = SlotGeneratorService.generate_slots(date_str=date_str, priest=priest)
            for ps in p_slots:
                fp = f"{ps['start']}-{ps['end']}"
                if fp not in slot_fingerprints:
                    all_slots.append(ps)
                    slot_fingerprints.add(fp)
                    priest_start_times.add(ps['start'])

        # Add base business slots ONLY for start times not already covered by priest slots
        # Optimized: If a priest has a slot within 15 mins of a base slot, we consider it covered.
        base_slots = SlotGeneratorService.generate_slots(date_str=date_str)
        for s in base_slots:
            s_start_h = int(s['start'].split(':')[0])
            s_start_m = int(s['start'].split(':')[1])
            is_covered = False
            for pt in priest_start_times:
                pt_h = int(pt.split(':')[0])
                pt_m = int(pt.split(':')[1])
                # If difference is less than 30 mins, it's covered
                if abs((pt_h*60 + pt_m) - (s_start_h*60 + s_start_m)) < 30:
                    is_covered = True
                    break
            
            if not is_covered:
                fp = f"{s['start']}-{s['end']}"
                if fp not in slot_fingerprints:
                    all_slots.append(s)
                    slot_fingerprints.add(fp)
        
        # Sort master list by start time
        all_slots.sort(key=lambda x: x['start'])
        
        # 4. For each unique slot, count how many priests are available
        available_priests_for_requested_slot = []
        for slot in all_slots:
            slot_start = datetime.strptime(slot['start'], '%H:%M').time()
            slot_end = datetime.strptime(slot['end'], '%H:%M').time()
            
            # Reset flags for this master slot definition
            slot['priest_count'] = 0
            slot['available_priests'] = []
            slot['booked'] = False # Will be set to True ONLY if EVERY priest is booked (or if required count can't be met)
            # Actually, 'booked' is priest-specific. For the group API, 'available' is more important.
            # But let's set booked=True if NO priests are free.
            
            free_priests_for_this_slot = 0

            for priest in candidate_priests:
                avail_entry = PriestAvailability.objects.filter(priest=priest, date=booking_date).first()

                is_avail = SlotGeneratorService.check_priest_availability(priest, booking_date, slot_start, slot_end)
                # Fallback removed - strictly follow check_priest_availability (requires record)
                
                is_booked = SlotGeneratorService.is_slot_booked(priest, date_str, slot_start, slot_end, lock_token)
                
                if is_avail and not is_booked:
                    free_priests_for_this_slot += 1
                    p_data = {
                        'id': priest.id,
                        'fullname': priest.fullname,
                        'photo': priest.photo.url if priest.photo else None,
                        'experience': priest.experience,
                        'location': priest.location
                    }
                    slot['priest_count'] += 1
                    slot['available_priests'].append(p_data)
                    
                    if start_time_req and end_time_req:
                        try:
                            req_start = datetime.strptime(start_time_req, '%H:%M').time()
                            req_end = datetime.strptime(end_time_req, '%H:%M').time()
                            if slot_start == req_start and slot_end == req_end:
                                available_priests_for_requested_slot.append(p_data)
                        except:
                            pass
            
            slot['is_past'] = timezone.make_aware(datetime.combine(booking_date, slot_start)) < timezone.localtime(timezone.now())
            slot['available'] = not slot['is_past'] and (slot['priest_count'] >= required_purohits)
            # A service-wide slot is 'booked' if NO available priests are free
            slot['booked'] = (not slot['is_past']) and (len(candidate_priests) > 0) and (free_priests_for_this_slot < required_purohits)

        # Legacy keys for fallback compatibility
        has_morning = any(s['priest_count'] > 0 for s in all_slots if s['start'] < '12:00')
        has_afternoon = any(s['priest_count'] > 0 for s in all_slots if '12:00' <= s['start'] < '16:00')
        has_evening = any(s['priest_count'] > 0 for s in all_slots if s['start'] >= '16:00')

        # Construct final response
        return JsonResponse({
            'exists': True,
            'slots': all_slots,
            'date': date_str,
            'morning': has_morning,
            'afternoon': has_afternoon,
            'evening': has_evening,
            'required_purohits': required_purohits,
            'available_priests': available_priests_for_requested_slot, # Populate for modal
            'has_any': any(s['available'] for s in all_slots)
        })
    except Exception as e:
        log_debug(f"API ERROR (service_availability): {str(e)}")
        return JsonResponse({'error': str(e)}, status=500)

def book_service(request, service_slug):
    """List priests available for a specific service."""
    if service_slug == 'custom':
        service = {
            'title': 'Custom Service',
            'price': 'Agreed Amount',
            'short_description': 'Consult with the priest for a custom ritual or service.'
        }
    else:
        service = Puja.objects.filter(slug=service_slug, is_active=True).first()
        
    if not service:
        # Fallback if not found in data dict (shouldn't happen if slug is valid)
        return redirect('services')
        
    # Find priests who offer this service
    if service_slug == 'custom':
        priests = PriestProfile.objects.filter(status='APPROVED')
    else:
        # Use canonical slug and fuzzy matching for finding candidates
        canonical_slug = service.slug if service else service_slug
        search_term = canonical_slug.lower().strip()
        lookup_keys = [search_term, search_term.replace('-', ''), search_term.replace('-', ' ')]
        
        # Special Alias handling for Ganesh/Ganapathi in the search list
        if any(x in search_term for x in ['ganesh', 'ganapathi', 'vinayaka']):
             lookup_keys.extend(['ganapathi', 'vinayaka', 'pillayar', 'ganesh-puja', 'ganesh'])
        
        req_lang = (request.GET.get('language') or '').lower().strip()
        
        all_aps = PriestProfile.objects.filter(status='APPROVED')
        priest_ids = []
        for p in all_aps:
            # 1. Ritual Match
            p_services = [s.lower().strip() for s in (p.services or [])]
            if any(lk in p_services for lk in lookup_keys):
                # 2. Language Match (if requested)
                if req_lang:
                    p_langs = [l.lower().strip() for l in (p.language or [])]
                    if req_lang in p_langs or any(req_lang in pl for pl in p_langs):
                        priest_ids.append(p.id)
                else:
                    priest_ids.append(p.id)
        
        priests = PriestProfile.objects.filter(id__in=priest_ids)
    
    # Filtering by date/slot for priest list if provided
    selected_date = request.GET.get('date') or request.POST.get('booking_date')
    selected_slot = request.GET.get('slot') or request.POST.get('slot_type')
    
    # Correcting dynamic/custom mismatch
    if selected_slot == 'dynamic':
        selected_slot = 'custom'
    
    # Devotee details to carry forward
    devotee_data = {
        'name': request.GET.get('devotee_name', ''),
        'gothram': request.GET.get('gothram', ''),
        'nakshatram': request.GET.get('nakshatram', ''),
        'date': selected_date,
        'slot': selected_slot,
        'language': request.GET.get('language', ''),
        'parent_booking_id': request.GET.get('parent_booking_id', ''),
    }

    # Validation: Prevent past dates/slots
    now = timezone.localtime(timezone.now())
    today = now.date()
    current_time = now.time()

    if selected_date:
        try:
            b_date = datetime.strptime(selected_date, '%Y-%m-%d').date()
            if b_date < today:
                messages.error(request, "Selected date is in the past.")
                selected_date = None # Stop filtering by past date
            elif b_date == today and selected_slot:
                # Helper to check slot times (approximate for the dropdown)
                # Morning: 12 PM, Afternoon: 4 PM, Evening: 9 PM
                slot_hours = {'morning': 12, 'afternoon': 16, 'evening': 21}
                if current_time.hour >= slot_hours.get(selected_slot, 0):
                     messages.error(request, "The selected time slot has already passed for today.")
                     selected_slot = None
        except:
            pass

    if selected_date and selected_slot:
        from core.utils.slot_generator import SlotGeneratorService
        available_priest_ids = []
        
        try:
            b_date = datetime.strptime(selected_date, '%Y-%m-%d').date()
            lock_token = request.session.session_key
            
            # Determine start/end times based on slot type or specific HH:MM
            if selected_slot == 'morning':
                slot_ranges = [('06:00', '12:00')]
            elif selected_slot == 'afternoon':
                slot_ranges = [('12:00', '17:00')]
            elif selected_slot == 'evening':
                slot_ranges = [('17:00', '21:00')]
            elif ':' in selected_slot:
                # Specific time chosen, assume 1 hour duration or check if it matches a business slot
                slot_ranges = [(selected_slot, (datetime.strptime(selected_slot, '%H:%M') + timedelta(hours=1)).strftime('%H:%M'))]
            else:
                slot_ranges = []

            for p in priests:
                p_avail = False
                for start_s, end_s in slot_ranges:
                    s_start = datetime.strptime(start_s, '%H:%M').time()
                    s_end = datetime.strptime(end_s, '%H:%M').time()
                    
                    is_avail = SlotGeneratorService.check_priest_availability(p, b_date, s_start, s_end)
                    is_booked = SlotGeneratorService.is_slot_booked(p, selected_date, s_start, s_end, lock_token)
                    
                    if is_avail and not is_booked:
                        p_avail = True
                        break
                
                if p_avail:
                    available_priest_ids.append(p.id)
            
            # Apply strict filtering: Only show priests who are actually available
            priests = priests.filter(id__in=available_priest_ids)
            
        except Exception as e:
            log_debug(f"Filtering Error: {str(e)}")
            pass

    context = {
        'service': service,
        'service_slug': service_slug,
        'priests': priests,
        'devotee_data': devotee_data
    }
    return render(request, 'pages/booking_service_priests.html', context)

# @login_required removed for manual check to handle redirect and messages better
def book_priest(request, priest_id):
    """Show booking form for a specific priest."""
    from .models import PriestProfile, Booking
    if not request.user.is_authenticated:
        messages.info(request, "Please login as a devotee to book a service.")
        return redirect('login')
    priest = get_object_or_404(PriestProfile, pk=priest_id)
    service_slug = request.GET.get('service')
    service = Puja.objects.filter(slug=service_slug, is_active=True).first() if service_slug else None
    
    # Parse minimum service price for form pre-fill
    service_min_price = 0
    service_price = service.price if service else None
    if service_price is not None:
        try:
            service_min_price = int(service_price)
        except (ValueError, TypeError):
            service_min_price = 0
    required_purohits = service.required_purohits if service else 1

    context = {
        'priest': priest,
        'assigned_purohit': priest,
        'service': service,
        'service_slug': service_slug,
        'today_date': timezone.localtime(timezone.now()).date().isoformat(),
        'service_min_price': service_min_price,
        'required_purohits': required_purohits,
        'prefill_data': {
            'name': request.GET.get('devotee_name', ''),
            'gothram': request.GET.get('gothram', ''),
            'nakshatram': request.GET.get('nakshatram', ''),
            'date': request.GET.get('date', ''),
            'slot': request.GET.get('slot', ''),
            'parent_booking_id': request.GET.get('parent_booking_id', ''),
        }
    }

    # Note: 15-minute Temporary Slot Lock
    # If the user has arrived here with a specific date and slot, we hold it for them.
    b_date_str = request.GET.get('date')
    selected_slot = request.GET.get('slot')
    
    if b_date_str and selected_slot:
        try:
            b_date = datetime.strptime(b_date_str, '%Y-%m-%d').date()
            lock_start = None
            lock_end = None
            
            if selected_slot == 'morning':
                lock_start, lock_end = time(6, 0), time(12, 0)
            elif selected_slot == 'afternoon':
                lock_start, lock_end = time(12, 0), time(17, 0)
            elif selected_slot == 'evening':
                lock_start, lock_end = time(17, 0), time(21, 0)
            elif ':' in selected_slot:
                try:
                    lock_start = datetime.strptime(selected_slot, '%H:%M').time()
                    # Default custom slot to 2 hours for locking purposes if end not provided
                    lock_end = (datetime.combine(b_date, lock_start) + timedelta(minutes=120)).time()
                except: pass

            if lock_start and lock_end:
                if not request.session.get('booking_lock_token'):
                    import uuid
                    request.session['booking_lock_token'] = uuid.uuid4().hex
                
                from core.models import TemporarySlotLock
                token = request.session['booking_lock_token']
                
                # Dynamic Sliding Timer: Refresh all existing locks in this session
                TemporarySlotLock.refresh_session_locks(token)
                
                # Use update_or_create to refresh the 15-min timer if they reload
                TemporarySlotLock.objects.update_or_create(
                    priest=priest,
                    date=b_date,
                    start_time=lock_start,
                    token=token,
                    defaults={
                        'end_time': lock_end,
                        'slot_type': selected_slot if selected_slot in ['morning', 'afternoon', 'evening'] else 'custom',
                        'expires_at': timezone.now() + timedelta(minutes=15),
                        'is_active': True
                    }
                )
        except Exception as e:
            log_debug(f"Temporary Lock assignment failed: {str(e)}")

    if request.method == 'POST':
        # Handle booking submission
        booking_date = request.POST.get('booking_date')
        # Determine slot type and times
        slot_type = request.POST.get('slot_type')
        if slot_type == 'dynamic':
            slot_type = 'custom'
        start_time = request.POST.get('start_time')
        end_time = request.POST.get('end_time')
        special_requests = request.POST.get('special_requests', '')
        # Support multiple additional priests â€” getlist returns all values for the same key
        additional_priest_ids = request.POST.getlist('additional_priest_id')
        # Filter out empty strings
        additional_priest_ids = [pid for pid in additional_priest_ids if pid]
        
        # Basic validation
        if not all([booking_date, slot_type, start_time, end_time]):
             messages.error(request, "Please fill all required fields.")
        else:
            # Backend Validation: Prevent past dates/times AND enforce dynamic lead time
            from core.utils.config import get_config
            from datetime import timedelta, datetime, time
            min_lead_time_val = get_config('MIN_BOOKING_LEAD_TIME', 48)
            try:
                min_lead_time_hours = int(min_lead_time_val)
            except (ValueError, TypeError):
                min_lead_time_hours = 48

            now = timezone.localtime(timezone.now())
            lead_time_limit = now + timedelta(hours=min_lead_time_hours)
            
            try:
                # Convert booking_date string to date object
                b_date = datetime.strptime(booking_date, '%Y-%m-%d').date()
                
                # Convert start_time to time object
                t_start = start_time
                if isinstance(t_start, str):
                    try:
                        if len(t_start.split(':')) == 2:
                            t_start = datetime.strptime(t_start, '%H:%M').time()
                        else:
                            t_start = datetime.strptime(t_start, '%H:%M:%S').time()
                    except:
                        pass
                
                if not isinstance(t_start, time):
                     messages.error(request, "Invalid time format.")
                     return render(request, 'pages/booking_form.html', context)

                booking_datetime = timezone.make_aware(datetime.combine(b_date, t_start))
                
                if booking_datetime < lead_time_limit:
                    messages.error(request, f"Bookings must be made at least {min_lead_time_hours} hours in advance. Earliest possible: {lead_time_limit.strftime('%d-%m-%Y %I:%M %p')}")
                    return render(request, 'pages/booking_form.html', context)

                try:
                    t_end = datetime.strptime(end_time, '%H:%M').time()
                except (ValueError, TypeError):
                    messages.error(request, "Invalid end time.")
                    return render(request, 'pages/booking_form.html', context)

                # Server-side availability verification
                from core.utils.slot_generator import SlotGeneratorService
                lock_token = request.session.get('booking_lock_token')
                if SlotGeneratorService.is_slot_booked(priest, booking_date, t_start, t_end, lock_token):
                    messages.error(request, "The selected time slot is already booked or temporarily held. Please choose another.")
                    return render(request, 'pages/booking_form.html', context)

                # Unrestricted Booking: We only assign the primary priest selected by the user.
                
                service_display = 'Custom Service'
                if service and hasattr(service, 'title'):
                    service_display = service.title
                elif service_slug and service_slug != 'custom':
                    service_display = service_slug.replace('-', ' ').title()

                parent_booking = None
                parent_id = request.POST.get('parent_booking_id')
                if parent_id:
                    parent_booking = Booking.objects.filter(pk=parent_id).first()

                # Make sure the session exists and has a uuid token
                if not request.session.session_key:
                    request.session.create()
                
                if 'booking_lock_token' not in request.session:
                    import uuid
                    request.session['booking_lock_token'] = uuid.uuid4().hex

                token = request.session['booking_lock_token']

                booking = Booking.objects.create(
                    assigned_purohit=priest,
                    parent_booking=parent_booking,
                    puja=service if not isinstance(service, dict) else None,
                    devotee=request.user,
                    service=service_display,
                    booking_date=booking_date,
                    slot_type=slot_type,
                    start_time=start_time,
                    end_time=end_time,
                    devotee_name=request.POST.get('devotee_name') or request.user.get_full_name() or request.user.username,
                    devotee_phone=request.POST.get('phone', ''),
                    devotee_address=request.POST.get('address', ''),
                    gothram=request.POST.get('gothram', ''),
                    nakshatram=request.POST.get('nakshatram', ''),
                    special_requests=special_requests,
                    amount=request.POST.get('amount') or service_min_price,
                    status='in_cart',
                    payment_status='PENDING',
                    cart_group_id=token,
                    required_purohits=service.required_purohits if (service and hasattr(service, 'required_purohits')) else 1
                )

                booking.full_clean()
                booking.save()

                # Make sure the session exists and has a uuid token
                if not request.session.session_key:
                    request.session.create()
                
                if 'booking_lock_token' not in request.session:
                    import uuid
                    request.session['booking_lock_token'] = uuid.uuid4().hex

                token = request.session['booking_lock_token']

                from core.models import TemporarySlotLock
                from datetime import timedelta
                
                # Dynamic Sliding Timer: Refresh all existing locks in this session
                TemporarySlotLock.refresh_session_locks(token)

                TemporarySlotLock.objects.create(
                    priest=priest,
                    date=b_date,
                    start_time=t_start,
                    end_time=datetime.strptime(end_time, '%H:%M').time(),
                    token=token,
                    expires_at=timezone.now() + timedelta(minutes=15),
                    is_active=True
                )

                summary_booking_id = parent_booking.id if parent_booking else booking.id
                
                messages.success(request, f"'{service_display}' added to your cart!")
                return redirect('cart')

            except ValidationError as e:
                # Handle dictionary errors or simple list errors
                if hasattr(e, 'message_dict'):
                    error_msg = "; ".join([f"{k}: {', '.join(v)}" for k, v in e.message_dict.items()])
                elif hasattr(e, 'messages'):
                    error_msg = e.messages[0]
                else:
                    error_msg = str(e)
                print("DEBUG: VALIDATION ERROR:", error_msg)
                messages.error(request, f"Booking failed: {error_msg}")
            except Exception as e:
                print("DEBUG: EXCEPTION:", str(e))
                import traceback
                traceback.print_exc()
                log_debug(f"Unexpected booking error: {e}")
                messages.error(request, f"An unexpected error occurred: {str(e)}")

    print("DEBUG: FALLING BACK TO RENDER 200")
    return render(request, 'pages/booking_form.html', context)

def booking_summary(request, booking_id):
    """Review booking and add extra services before payment."""
    from .models import Booking
    if not request.user.is_authenticated:
        return redirect('login')
    
    booking = get_object_or_404(Booking, pk=booking_id, devotee=request.user)
    
    # Only allow pending bookings
    if booking.payment_status == 'SUCCESS':
        return redirect('devotee_dashboard')
        
    context = {
        'booking': booking,
        'extra_services': booking.extra_services.all()
    }
    return render(request, 'pages/booking_summary.html', context)

def cancel_unpaid_booking(request, booking_id):
    """Allow devotees to cancel or edit an unpaid booking from the summary page."""
    from .models import Booking
    if not request.user.is_authenticated:
        return redirect('login')
        
    booking = get_object_or_404(Booking, pk=booking_id, devotee=request.user)
    
    if booking.payment_status == 'SUCCESS':
        messages.error(request, "This booking has already been paid for and cannot be cancelled here.")
        return redirect('devotee_dashboard')
        
    action = request.GET.get('action', 'cancel')
    
    # Keep the DB clean by deleting the unpaid pending booking and all its cascade children
    service_slug = booking.puja.slug if booking.puja else None
    
    # Release temporary lock
    token = request.session.get('booking_lock_token')
    if token and booking.assigned_purohit:
        TemporarySlotLock.objects.filter(
            token=token,
            priest=booking.assigned_purohit,
            date=booking.booking_date,
            start_time=booking.start_time
        ).update(is_active=False)

    booking.delete()
    
    if action == 'edit':
        messages.success(request, "Your previous selections have been cleared. You can adjust your booking now.")
        if service_slug:
            return redirect('book_service', service_slug=service_slug)
        return redirect('services')
    else:
        messages.success(request, "Your pending booking has been cancelled.")
        return redirect('services')

@login_required
def my_bookings(request):
    """List bookings for the logged-in devotee and handle status updates."""
    # Lazy import to avoid circular dependencies
    from .models import Booking, PriestProfile, DevoteeProfile
    from django.conf import settings
    
    try:
        profile = request.user.devotee_profile
    except DevoteeProfile.DoesNotExist:
        if hasattr(request.user, 'priest_profile'):
             bookings = Booking.objects.filter(assigned_purohit=request.user.priest_profile).order_by('-booking_date', '-start_time')
             return render(request, 'pages/priest_bookings.html', {'bookings': bookings})
        messages.error(request, "Devotee profile not found.")
        return redirect('home')

    # Auto-complete due bookings for this devotee
    complete_due_bookings(Booking.objects.filter(devotee=request.user))
        
    # Handle status updates via POST (Devotee canceling or marking complete)
    if request.method == 'POST':
        booking_id = request.POST.get('booking_id')
        action = request.POST.get('action')
        new_status = request.POST.get('status')


        # --- Partial Cancellation: Extra Priest Only ---
        if booking_id and action == 'cancel_extra':
            booking = get_object_or_404(Booking, pk=booking_id, devotee=request.user)
            relation_id = request.POST.get('relation_id')
            
            # Find the specific assignment to cancel
            if relation_id:
                rel = BookingAdditionalPriest.objects.filter(booking=booking, pk=relation_id).first()
            else:
                rel = BookingAdditionalPriest.objects.filter(booking=booking).exclude(status='cancelled').first()

            if rel:
                # Rule: Cancellation must be made at least 24 hours before the Puja time.
                booking_datetime = timezone.make_aware(datetime.combine(booking.booking_date, booking.start_time))
                if booking_datetime < timezone.now() + timedelta(hours=24):
                    messages.error(request, "Cancellations must be made at least 24 hours before the Puja time.")
                    return redirect('my_bookings')

                # STRICT RULE: Prevent cancellation if puja is not in pending/confirmed status
                if not (booking.status in ['pending', 'confirmed']):
                    messages.error(request, "Cancellation is not allowed for this booking status.")
                    return redirect('my_bookings')

                cancelled_priest = rel.priest
                rel.status = 'cancelled'
                rel.save()
                booking.save(skip_validation=True)

                # Restore the cancelled priest's availability slot
                booking.restore_slot_availability(priest=cancelled_priest)

                # Send Emails to ALL parties
                try:
                    admin_emails = list(User.objects.filter(is_superuser=True).exclude(email='').values_list('email', flat=True)) or [settings.DEFAULT_FROM_EMAIL]
                    
                    # 1. To Devotee
                    send_mail(
                        'Extra Priest Cancellation Confirmed',
                        f"Namaste {booking.devotee_name},\n\n"
                        f"Per your request, we have cancelled the additional priest ({cancelled_priest.fullname}) for your booking of '{booking.service}' on {booking.booking_date}.\n\n"
                        f"Note: Your primary priest ({booking.assigned_purohit.fullname}) remains assigned and the booking is still active.\n\n"
                        f"Regards,\nKarya Siddhi Team",
                        settings.DEFAULT_FROM_EMAIL,
                        [request.user.email],
                        fail_silently=False,
                    )

                    # 2. To Cancelled Priest
                    send_mail(
                        'Schedule Update: Additional Priest Booking Cancelled',
                        f"Hello {cancelled_priest.fullname},\n\n"
                        f"The devotee has cancelled your assignment as an additional priest for '{booking.service}' on {booking.booking_date}.\n\n"
                        f"Your schedule for this time slot is now FREE automatically.\n\n"
                        f"Regards,\nKarya Siddhi Team",
                        settings.DEFAULT_FROM_EMAIL,
                        [cancelled_priest.user.email],
                        fail_silently=False,
                    )

                    # 3. To Primary Priest
                    send_mail(
                        'Booking Update: Additional Priest Cancelled',
                        f"Hello {booking.assigned_purohit.fullname},\n\n"
                        f"This is an update for your booking of '{booking.service}' on {booking.booking_date}.\n\n"
                        f"The devotee has cancelled the additional priest ({cancelled_priest.fullname}). You are now the sole priest assigned to this service.\n\n"
                        f"The rest of the booking details remain unchanged.\n\n"
                        f"Regards,\nKarya Siddhi Team",
                        settings.DEFAULT_FROM_EMAIL,
                        [booking.assigned_purohit.user.email],
                        fail_silently=False,
                    )

                    # 4. To Admin
                    send_mail(
                        f'Admin Alert: Partial Cancellation for Booking #{booking.id}',
                        f"A devotee has cancelled the additional priest for Booking #{booking.id}.\n"
                        f"Service: {booking.service}\n"
                        f"Primary Priest: {booking.assigned_purohit.fullname}\n"
                        f"Cancelled Additional Priest: {cancelled_priest.fullname}\n"
                        f"Date: {booking.booking_date}\n\n"
                        f"Regards,\nKarya Siddhi System",
                        settings.DEFAULT_FROM_EMAIL,
                        admin_emails,
                        fail_silently=False,
                    )
                except Exception as e:
                    log_debug(f"Error sending partial cancellation emails: {str(e)}")

                messages.success(request, f"Additional priest {cancelled_priest.fullname} cancelled successfully.")
            return redirect('my_bookings')

        # --- Regular status update (cancel) ---
        if booking_id and new_status == 'cancelled':
            # Security check: Ensure devotee owns this booking
            booking = get_object_or_404(Booking, pk=booking_id, devotee=request.user)
            
            # Validation: Devotees can only change to 'cancelled'
            if new_status == 'cancelled':
                # Rule: A devotee can cancel a booking until the Puja start time.
                # Refund percentage depends on timing: >24h (90%), 0-24h (50%), <0h (None)
                booking_datetime = timezone.make_aware(datetime.combine(booking.booking_date, booking.start_time))
                now = timezone.now()
                
                if now >= booking_datetime:
                    messages.error(request, "Cancellations are not allowed once the ritual has started.")
                    return redirect('my_bookings')

                # STRICT RULE: Cancel ONLY if pending OR confirmed
                if booking.status in ['pending', 'confirmed']:
                    old_status = booking.status
                    booking.status = 'cancelled'
                    booking.save(skip_validation=True)

                    # Restore the priest's availability slot so others can book it
                    booking.restore_slot_availability()

                    # --- Automated Refund Processing ---
                    try:
                        refund_amt = calculate_refund_amount(booking)
                        booking.refund_amount = refund_amt
                        if refund_amt > 0:
                            booking.refund_status = 'pending'
                            booking.save(skip_validation=True)
                            
                            # Initiate PhonePe Refund
                            refund_obj = process_refund(booking, reason='Cancelled by devotee')
                            if refund_obj and refund_obj.refund_status == 'PROCESSED':
                                booking.refund_status = 'completed'
                            elif refund_obj:
                                booking.refund_status = 'initiated'
                            else:
                                booking.refund_status = 'failed'
                        else:
                            booking.refund_status = 'none'
                        booking.save(skip_validation=True)
                    except Exception as re:
                        log_debug(f"Refund automation failed for booking #{booking.id}: {re}")
                        booking.refund_status = 'failed'
                        booking.save(skip_validation=True)
                else:
                    messages.error(request, "Cancellation is not allowed for this booking status.")
                    return redirect('my_bookings')

                # Send detailed emails to all parties
                try:
                    admin_emails = list(User.objects.filter(is_superuser=True).exclude(email='').values_list('email', flat=True)) or [settings.DEFAULT_FROM_EMAIL]

                    extra_priests_list = list(booking.additional_priest_relationships.exclude(status='cancelled').select_related('priest'))
                    extra_names = ", ".join(rel.priest.fullname for rel in extra_priests_list)
                    
                    refund_amt = calculate_refund_amount(booking)
                    refund_percent = "0%"
                    if refund_amt > 0:
                        refund_percent = "90%" if refund_amt >= Decimal(str(booking.amount)) * Decimal('0.9') else "40%"

                    booking_summary = (
                        f"  Booking ID    : #{booking.id}\n"
                        f"  Service       : {booking.service}\n"
                        f"  Date          : {booking.booking_date}\n"
                        f"  Time          : {format_time_display(booking.start_time)} - {format_time_display(booking.end_time)}\n"
                        f"  Primary Priest: {booking.assigned_purohit.fullname}\n"
                        + (f"  Extra Priests : {extra_names}\n" if extra_names else "") +
                        f"  Total Amount  : ₹{booking.amount}\n"
                        f"  Refund Amount : ₹{refund_amt} ({refund_percent})\n"
                        f"  Status        : Cancelled\n"
                    )

                    # 1. To Devotee: Cancellation receipt
                    refund_note = f"A refund of ₹{refund_amt} ({refund_percent}) has been initiated to your original payment method." if refund_amt > 0 else "As per the policy (less than 2 hours before puja), no refund is applicable."
                    send_mail(
                        'Booking Cancellation Confirmed – Karya Siddhi',
                        f"Namaste {booking.devotee_name},\n\n"
                        f"Your booking for '{booking.service}' has been successfully cancelled.\n\n"
                        f"Summary of Cancellation:\n"
                        f"{booking_summary}\n\n"
                        f"Refund Status: {refund_note}\n\n"
                        f"Regards,\nKarya Siddhi Team",
                        settings.DEFAULT_FROM_EMAIL,
                        [booking.devotee.email],
                        fail_silently=True,
                    )

                    # 2. To Primary Priest: Slot is freed
                    send_mail(
                        'Schedule Update: Booking Cancelled by Devotee',
                        f"Hello {booking.assigned_purohit.fullname},\n\n"
                        f"The devotee ({booking.devotee_name}) has cancelled the booking for '{booking.service}' on {booking.booking_date}.\n\n"
                        f"Your {booking.slot_type} slot for this date has been automatically freed and is now available for other devotees.\n\n"
                        f"Regards,\nKarya Siddhi Team",
                        settings.DEFAULT_FROM_EMAIL,
                        [booking.assigned_purohit.user.email],
                        fail_silently=True,
                    )

                    # 3. To All Additional Priests (active ones)
                    extra_priests_list = list(booking.additional_priest_relationships.exclude(status='cancelled').select_related('priest'))
                    for rel in extra_priests_list:
                        try:
                            send_mail(
                                'Schedule Update: Additional Priest Assignment Cancelled',
                                f"Hello {rel.priest.fullname},\n\n"
                                f"The booking for '{booking.service}' on {booking.booking_date} has been cancelled by the devotee.\n\n"
                                f"Your schedule is now FREE for this slot.\n\n"
                                f"Regards,\nKarya Siddhi Team",
                                settings.DEFAULT_FROM_EMAIL,
                                [rel.priest.user.email],
                                fail_silently=True,
                            )
                        except Exception as e:
                            log_debug(f"Failed to notify additional priest {rel.priest.fullname}: {e}")

                    # 4. To Admin: Detail Alert
                    send_mail(
                        f'[ADMIN ALERT] Booking #{booking.id} Cancelled by Devotee',
                        f"Namaste Admin,\n\n"
                        f"A devotee has cancelled a confirmed booking. The assigned priest(s) have been notified and their slots have been restored.\n\n"
                        f"Detailed Summary:\n"
                        f"{booking_summary}\n"
                        f"Devotee Details: {booking.devotee_name} ({booking.devotee.email})\n\n"
                        f"Please check the Admin Portal for refund tracking: {settings.SITE_URL}/admin-portal/pujas/\n\n"
                        f"Regards,\nKarya Siddhi System",
                        settings.DEFAULT_FROM_EMAIL,
                        admin_emails,
                        fail_silently=True,
                    )
                except Exception as e:
                    log_debug(f"Error sending devotee cancellation emails for Booking #{booking.id}: {e}")

                messages.success(request, "Booking cancelled successfully. A confirmation email has been sent to you.")
            else:
                messages.error(request, "Invalid status update.")
            return redirect('my_bookings')

    bookings = Booking.objects.filter(devotee=request.user, payment_status='SUCCESS').order_by('-booking_date', '-start_time')
    return render(request, 'pages/my_bookings.html', {
        'profile': profile,
        'bookings': bookings,
        'enquiry_categories': EnquiryCategory.objects.filter(is_active=True).order_by('display_order', 'name')
    })

@login_required
def booking_success(request):
    """Render the booking success page."""
    booking_id = request.GET.get('id')
    booking = None
    if booking_id:
        booking = get_object_or_404(Booking, pk=booking_id, devotee=request.user)
        
    return render(request, 'pages/booking_success.html', {'booking': booking})

@login_required
def devotee_dashboard(request):
    """Render the Devotee dashboard."""
    try:
        profile = request.user.devotee_profile
    except DevoteeProfile.DoesNotExist:
        messages.error(request, "Devotee profile not found.")
        return redirect('home')

    # Auto-complete due bookings for this devotee
    complete_due_bookings(Booking.objects.filter(devotee=request.user))

    from django.db.models import Sum
    all_bookings = Booking.objects.filter(devotee=request.user, payment_status='SUCCESS')
    total_bookings = all_bookings.count()
    upcoming_count = all_bookings.filter(
        booking_date__gte=timezone.now().date()
    ).exclude(status__in=['cancelled', 'cancelled_by_purohit']).count()
    completed_count = all_bookings.filter(status='completed').count()
    total_spent = all_bookings.filter(status='completed').aggregate(
        total=Sum('amount')
    )['total'] or 0

    upcoming_bookings = all_bookings.filter(
        booking_date__gte=timezone.now().date(),
        parent_booking__isnull=True
    ).exclude(status__in=['cancelled', 'cancelled_by_purohit']).order_by('booking_date', 'start_time')[:5]

    # Recently completed for "Book Again" feature
    recent_completed = all_bookings.filter(status='completed').order_by('-booking_date')[:3]

    return render(request, 'pages/devotee_dashboard.html', {
        'profile': profile,
        'total_bookings': total_bookings,
        'upcoming_count': upcoming_count,
        'completed_count': completed_count,
        'total_spent': total_spent,
        'upcoming_bookings': upcoming_bookings,
        'recent_completed': recent_completed,
        'enquiry_categories': EnquiryCategory.objects.filter(is_active=True).order_by('display_order', 'name')
    })

@login_required
def priest_bookings(request):
    """List bookings for the logged-in priest."""
    if not hasattr(request.user, 'priest_profile'):
        messages.error(request, "Access denied. Priest profile required.")
        return redirect('home')
        
    profile = request.user.priest_profile
    
    # Lazy import
    from .models import Booking, BookingAdditionalPriest
    
    complete_due_bookings(
        Booking.objects.filter(
            Q(assigned_purohit=profile) |
            Q(additional_priest_relationships__priest=profile)
        ).distinct()
    )
    
    # Handle booking actions (Shared Helper)
    response = _handle_priest_booking_action(request, profile)
    if response:
        return response

    profile = request.user.priest_profile
    # base_query = Q(priest=profile) | Q(additional_priest=profile)
    # bookings = Booking.objects.filter(base_query).order_by('-booking_date', '-start_time')
    
    # pending_count = Booking.objects.filter(base_query, status='pending').count()
    
    # return render(request, 'pages/priest_bookings.html', {
    #     'bookings': bookings,
    #     'pending_count': pending_count
    # })

    # Primary priest bookings
    primary_bookings = Booking.objects.filter(
        assigned_purohit=profile,
        payment_status='SUCCESS'
    ).order_by('-booking_date', '-start_time')

    # Additional priest assignments (new system)
    additional_assignments = BookingAdditionalPriest.objects.filter(
        priest=profile,
        booking__payment_status='SUCCESS'
    ).select_related('booking', 'booking__assigned_purohit').order_by('-booking__booking_date')

    # Calculate pending count
    pending_primary = Booking.objects.filter(
        assigned_purohit=profile,
        status='pending',
        payment_status='SUCCESS'
    ).count()
    
    pending_additional = BookingAdditionalPriest.objects.filter(
        priest=profile, 
        status='pending',
        booking__payment_status='SUCCESS',
        booking__status__in=['pending', 'confirmed', 'payment_completed']
    ).count()
    
    pending_count = pending_primary + pending_additional

    # Process primary bookings for template
    for b in primary_bookings:
        booking_datetime = timezone.make_aware(datetime.combine(b.booking_date, b.start_time))
        b.can_cancel_self = (b.status == 'confirmed' and booking_datetime >= timezone.now() + timedelta(hours=24))

    # Process additional assignments for template
    for assignment in additional_assignments:
        booking_datetime = timezone.make_aware(datetime.combine(assignment.booking.booking_date, assignment.booking.start_time))
        assignment.can_cancel_self = (assignment.status == 'confirmed' and booking_datetime >= timezone.now() + timedelta(hours=24))

    return render(request, 'pages/priest_bookings.html', {
        'bookings': primary_bookings,
        'additional_assignments': additional_assignments,
        'current_priest': profile,
        'pending_count': pending_count
    })
    
def logout_view(request):
    """Handle general logout."""
    logout(request)
    messages.success(request, "You have been logged out.")
    return redirect('login')

def purohit_logout(request):
    """Handle Priest logout."""
    logout(request)
    messages.success(request, "You have been successfully logged out.")
    return redirect('home')

@login_required
def purohit_edit_profile(request):
    """Handle Priest profile update."""
    try:
        profile = request.user.priest_profile
    except PriestProfile.DoesNotExist:
        messages.error(request, "You do not have a Purohit profile.")
        return redirect('home')
        
    if request.method == 'POST':
        form = PriestEditForm(request.POST, request.FILES, instance=profile)
        if form.is_valid():
            # Handle services update separately as it's a list from checkboxes
            profile = form.save(commit=False)
            # Clean whitespaces from services list
            profile.services = [s.strip() for s in request.POST.getlist('services')]
            profile.save()
            messages.success(request, "Profile updated successfully.")
            return redirect('purohit_dashboard')
    else:
        form = PriestEditForm(instance=profile)
        
    return render(request, 'pages/purohit_edit_profile.html', {
        'form': form, 
        'profile': profile, 
        'services': Puja.objects.filter(is_active=True).order_by('display_order', 'title')
    })

def purohit_forgot_password(request):
    """Handle forgot password - step 1: verify email and send OTP."""
    if request.method == 'POST':
        email = request.POST.get('email')
        user = User.objects.filter(email=email).first()
        
        if user and hasattr(user, 'priest_profile'):
            # Generate OTP
            otp = str(random.randint(100000, 999999))
            
            # Store in session
            request.session['reset_email'] = email
            request.session['reset_otp'] = otp
            # Send Email
            try:
                # Simulate/Log OTP for testing
                log_debug(f"Attempting to send OTP email to {email}...")
                print(f"============================================")
                print(f"DEBUG OTP for {email}: {otp}")
                print(f"============================================")
                
                send_mail(
                    'Password Reset OTP',
                    f'Your OTP for password reset is: {otp}',
                    settings.DEFAULT_FROM_EMAIL,
                    [email],
                    fail_silently=False,
                )
                log_debug(f"OTP email sent successfully to {email}")
                messages.success(request, "OTP has been sent to your registered email.")
                return redirect('purohit_verify_otp')
            except Exception as e:
                log_debug(f"Error sending OTP email: {e}")
                messages.error(request, f"Error sending email: {str(e)}")
        else:
            messages.error(request, "Email address not registered as a Priest.")
    return render(request, 'pages/purohit_forgot_password.html')

def purohit_verify_otp(request):
    """Handle forgot password - step 2: verify OTP."""
    log_debug(f"purohit_verify_otp called with method {request.method}")
    if 'reset_email' not in request.session:
        log_debug("'reset_email' not in session, redirecting to forgot password")
        return redirect('purohit_forgot_password')
        
    if request.method == 'POST':
        entered_otp = request.POST.get('otp')
        session_otp = request.session.get('reset_otp')
        log_debug(f"Entered OTP: {entered_otp}, Session OTP: {session_otp}")
        
        if entered_otp == session_otp:
            log_debug("OTP matches! Setting otp_verified = True")
            request.session['otp_verified'] = True
            return redirect('purohit_reset_password')
        else:
            log_debug("OTP mismatch")
            messages.error(request, "Invalid OTP. Please try again.")
            
    return render(request, 'pages/purohit_verify_otp.html')

def purohit_reset_password(request):
    """Handle forgot password - step 3: reset password."""
    if 'reset_email' not in request.session or 'otp_verified' not in request.session:
        return redirect('purohit_forgot_password')
        
    if request.method == 'POST':
        form = PurohitResetPasswordForm(request.POST)
        if form.is_valid():
            new_pass = form.cleaned_data.get('password')
            email = request.session['reset_email']
            try:
                user = User.objects.get(email=email)
                user.set_password(new_pass)
                user.save()
                
                # Cleanup session
                if 'reset_email' in request.session: del request.session['reset_email']
                if 'reset_otp' in request.session: del request.session['reset_otp']
                if 'otp_verified' in request.session: del request.session['otp_verified']
                
                messages.success(request, "Password reset successful. Please login with new password.")
                return redirect('purohit_login')
            except Exception as e:
                messages.error(request, f"Error resetting password: {str(e)}")
    else:
        form = PurohitResetPasswordForm()
                
    return render(request, 'pages/purohit_reset_password.html', {'form': form})

# Devotee Forgot Password Views
def devotee_forgot_password(request):
    log_debug(f"devotee_forgot_password called with method {request.method}")
    if request.method == 'POST':
        email = request.POST.get('email')
        log_debug(f"Forgot password attempt for email: {email}")
        user = User.objects.filter(email=email).first()
        
        if user:
            otp = str(random.randint(100000, 999999))
            request.session['devotee_reset_email'] = email
            request.session['devotee_reset_otp'] = otp
            log_debug(f"OTP generated and stored in session: {otp}")
            
            try:
                log_debug(f"Attempting to send Devotee OTP email to {email}...")
                send_mail(
                    'Password Reset OTP',
                    f'Your OTP for password reset is: {otp}',
                    settings.DEFAULT_FROM_EMAIL,
                    [email],
                    fail_silently=False,
                )
                log_debug(f"Devotee OTP email sent successfully to {email}")
                messages.success(request, "OTP has been sent to your registered email.")
                return redirect('devotee_verify_otp')
            except Exception as e:
                log_debug(f"Email error during forgot password: {e}")
                messages.error(request, f"Error sending email: {str(e)}")
        else:
            log_debug("Email not found")
            messages.error(request, "Email address not registered.")
    return render(request, 'pages/devotee_forgot_password.html')

def devotee_verify_otp(request):
    log_debug(f"devotee_verify_otp called with method {request.method}")
    if 'devotee_reset_email' not in request.session:
        log_debug("'devotee_reset_email' not in session, redirecting")
        return redirect('devotee_forgot_password')
        
    if request.method == 'POST':
        entered_otp = request.POST.get('otp')
        session_otp = request.session.get('devotee_reset_otp')
        log_debug(f"Entered OTP: {entered_otp}, Session OTP: {session_otp}")
        
        if entered_otp == session_otp:
            log_debug("OTP matches! Setting devotee_otp_verified = True")
            request.session['devotee_otp_verified'] = True
            return redirect('devotee_reset_password')
        else:
            log_debug("OTP mismatch")
            messages.error(request, "Invalid OTP.")
    return render(request, 'pages/devotee_verify_otp.html')

def devotee_reset_password(request):
    if 'devotee_reset_email' not in request.session or 'devotee_otp_verified' not in request.session:
        return redirect('devotee_forgot_password')
        
    if request.method == 'POST':
        form = PurohitResetPasswordForm(request.POST) # Reusing this form as it has the same logic
        if form.is_valid():
            new_pass = form.cleaned_data.get('password')
            email = request.session['devotee_reset_email']
            try:
                user = User.objects.get(email=email)
                user.set_password(new_pass)
                user.save()
                
                # Cleanup
                del request.session['devotee_reset_email']
                del request.session['devotee_reset_otp']
                del request.session['devotee_otp_verified']
                
                messages.success(request, "Password reset successful.")
                return redirect('login')
            except Exception as e:
                messages.error(request, f"Error resetting password: {str(e)}")
    else:
        form = PurohitResetPasswordForm()

    return render(request, 'pages/devotee_reset_password.html', {'form': form})

# â”€â”€â”€ Admin Login â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
def admin_login_view(request):
    """Dedicated login page for superuser/admin access."""
    next_url = request.GET.get('next') or request.POST.get('next') or ''

    if request.user.is_authenticated:
        if request.user.is_superuser:
            target = next_url if (next_url and not next_url.startswith('/login')) else 'admin_dashboard'
            return redirect(target)
        else:
            messages.error(request, "Access denied. Admin privileges required.")
            return redirect('home')

    if request.method == 'POST':
        email_or_username = request.POST.get('email')
        if email_or_username:
            email_or_username = email_or_username.strip()
            
        password = request.POST.get('password')

        # Try case-insensitive email first
        user_obj = User.objects.filter(email__iexact=email_or_username).first()
        if not user_obj:
            # Then try username (username is usually case-sensitive in Django, but we'll try for compatibility)
            user_obj = User.objects.filter(username=email_or_username).first()

        if user_obj:
            user = authenticate(request, username=user_obj.username, password=password)
            if user is not None:
                if user.is_superuser:
                    login(request, user)
                    target = next_url if (next_url and not next_url.startswith('/login')) else 'admin_dashboard'
                    return redirect(target)
                else:
                    messages.error(request, "Access denied. This portal is for administrators only.")
            else:
                messages.error(request, "Invalid credentials.")
        else:
            messages.error(request, "No administrator account found with this email.")

    return render(request, 'pages/admin_login.html', {'next': next_url})

# Admin Booking Management Views
@user_passes_test(lambda u: u.is_superuser, login_url='admin_login')
def admin_bookings_manage(request):
    """View for superusers to manage all bookings."""
    from .models import Booking
    status_filter = request.GET.get('status', 'needs_attention')

    # Auto-complete any due bookings
    complete_due_bookings()
    
    # Only show/count bookings with successful payment
    bookings = Booking.objects.filter(parent_booking__isnull=True, payment_status='SUCCESS').prefetch_related('extra_services').order_by('-booking_date', '-start_time')
    
    if status_filter == 'needs_attention':
        # Show both types of cancellations that might need reassignment
        bookings = bookings.filter(status__in=['cancelled', 'cancelled_by_purohit'])
    elif status_filter:
        bookings = bookings.filter(status=status_filter)
        
    context = {
        'bookings': bookings,
        'status_filter': status_filter,
        'status_choices': Booking.STATUS_CHOICES
    }
    return render(request, 'pages/admin_bookings_manage.html', context)

@user_passes_test(lambda u: u.is_superuser, login_url='admin_login')
def admin_reassign_booking(request, booking_id):
    """View to re-assign a cancelled or slot-vacated booking to a new priest."""
    booking = get_object_or_404(Booking, pk=booking_id)

    # Determine which slot is being reassigned
    target_role = request.GET.get('role') or request.POST.get('role')
    relation_id = request.GET.get('relation_id') or request.POST.get('relation_id')

    if not target_role:
        if booking.lead_priest_cancelled: target_role = 'lead'
        elif booking.extra_priest_cancelled: target_role = 'additional'
        else: target_role = 'lead'

    # Security/Logic Check: Is the slot actually available for reassignment?
    if target_role == 'lead' and not (booking.lead_priest_cancelled or booking.status == 'cancelled'):
         # If lead didn't cancel and booking isn't fully cancelled, maybe they shouldn't reassign lead?
         # But admin might want to swap. Let's allow if they explicitly ask, but prioritize needs.
         pass
    
    # Block reassignment for past dates
    today = timezone.localtime(timezone.now()).date()
    if booking.booking_date < today:
        messages.error(request, "Reassignment is blocked for past dates.")
        return render(request, 'pages/admin_reassign_booking.html', {'booking': booking, 'priests': []})

    # Find priests to exclude (currently assigned to ANY slot in this booking)
    excluded_ids = []
    
    # 1. Primary Priest
    if booking.assigned_purohit:
        excluded_ids.append(booking.assigned_purohit.pk)
    
    # 1. Primary Priest
    if booking.assigned_purohit:
        excluded_ids.append(booking.assigned_purohit.pk)
    
    # 2. All Through-model Additional Priests (Active ones)
    from .models import BookingAdditionalPriest
    active_extra_priests = list(BookingAdditionalPriest.objects.filter(
        booking=booking
    ).exclude(status='cancelled').values_list('priest_id', flat=True))
    excluded_ids.extend(active_extra_priests)

    # 4. If reassigning a specific extra slot, exclude the priest who just cancelled it
    if target_role == 'extra' and relation_id:
        try:
            rel_to_replace = BookingAdditionalPriest.objects.get(pk=relation_id)
            excluded_ids.append(rel_to_replace.priest.pk)
        except BookingAdditionalPriest.DoesNotExist:
            pass

    # Find candidate priests based on services
    priests = PriestProfile.objects.filter(services__contains=booking.service).exclude(pk__in=excluded_ids).distinct()
    available_priests = []
    for priest in priests:
        avail = PriestAvailability.objects.filter(priest=priest, date=booking.booking_date).first()
        if avail:
            # Check for scheduling conflicts in existing bookings (ONLY Paid/Confirmed)
            has_conflict = Booking.objects.filter(
                Q(assigned_purohit=priest) | Q(additional_priest_relationships__priest=priest),
                booking_date=booking.booking_date,
                status__in=['payment_completed', 'confirmed', 'in_progress'],
                start_time__lt=booking.end_time,
                end_time__gt=booking.start_time
            ).distinct().exists()
            if not has_conflict:
                available_priests.append(priest)

    if request.method == 'POST':
        new_priest_id = request.POST.get('priest_id')
        if new_priest_id:
            new_priest = get_object_or_404(PriestProfile, pk=new_priest_id)
            
            # Track old priest for availability restoration
            old_priest_obj = None
            if target_role == 'lead':
                old_priest_obj = booking.assigned_purohit
            elif target_role == 'extra' and relation_id:
                rel = BookingAdditionalPriest.objects.filter(pk=relation_id).first()
                if rel: old_priest_obj = rel.priest

            old_priest_name = old_priest_obj.fullname if old_priest_obj else "Unknown"
            
            # Re-assign to the correct slot
            if target_role == 'lead':
                booking.assigned_purohit = new_priest
                booking.lead_priest_cancelled = False
            elif target_role == 'extra' and relation_id:
                # Through-model reassignment
                rel = get_object_or_404(BookingAdditionalPriest, pk=relation_id)
                old_priest_name = rel.priest.fullname
                rel.priest = new_priest
                rel.status = 'pending'
                rel.save()
            
            # Reset status if it was cancelled
            if booking.status in ['cancelled', 'cancelled_by_purohit'] and target_role == 'lead':
                booking.status = 'pending'
            
            booking.save(skip_validation=True)

            # --- Availability Management during Reassignment ---
            try:
                # 1. Restore for old priest
                if old_priest_obj:
                    booking.restore_slot_availability(priest=old_priest_obj)
                
                # 2. Block for new priest
                booking.block_slot_availability(priest=new_priest)
            except Exception as ae:
                log_debug(f"Availability update failed during reassignment: {ae}")

            # Notify all parties
            try:
                admin_emails = list(User.objects.filter(is_superuser=True).exclude(email='').values_list('email', flat=True)) or [settings.DEFAULT_FROM_EMAIL]

                
                if target_role == 'lead':
                    role_label = "Lead Purohit"
                elif target_role == 'extra':
                    role_label = "Additional Purohit"
                else:
                    role_label = "Purohit"

                # 1. To Devotee
                try:
                    devotee_email = getattr(booking.devotee, 'email', None) if booking.devotee else None
                    if devotee_email:
                        send_mail(
                            'Update: A New Purohit Has Been Assigned',
                            f"Namaste {booking.devotee_name},\n\n"
                            f"A new {role_label} has been assigned to your booking for '{booking.service}'.\n\n"
                            f"New Purohit: {new_priest.fullname}\n"
                            f"Date: {booking.booking_date}\n\n"
                            f"The new Purohit will confirm shortly. Check your dashboard for updates.\n\n"
                            f"Regards,\nKarya Siddhi Team",
                            settings.DEFAULT_FROM_EMAIL,
                            [devotee_email],
                            fail_silently=True,
                        )
                except Exception as e:
                    log_debug(f"Devotee email failed during reassignment of Booking #{booking.id}: {e}")

                # 2. To New Priest
                try:
                    new_priest_email = getattr(new_priest.user, 'email', None) if new_priest.user else None
                    if new_priest_email:
                        send_mail(
                            f'New Assignment: {booking.service} – Booking #{booking.id}',
                            f"Hello {new_priest.fullname},\n\n"
                            f"You have been assigned as {role_label} for Booking #{booking.id}.\n\n"
                            f"Details:\n"
                            f"- Devotee: {booking.devotee_name}\n"
                            f"- Date: {booking.booking_date} at {format_time_display(booking.start_time)}\n\n"
                            f"Please log in to your dashboard to confirm.\n\n"
                            f"Regards,\nKarya Siddhi Team",
                            settings.DEFAULT_FROM_EMAIL,
                            [new_priest_email],
                            fail_silently=True,
                        )
                except Exception as e:
                    log_debug(f"New priest email failed during reassignment of Booking #{booking.id}: {e}")

                # 3. To Admin
                try:
                    if admin_emails:
                        send_mail(
                            f'[Reassigned] Booking #{booking.id} – {role_label} Changed',
                            f"Admin Notice: Booking #{booking.id} has been reassigned.\n\n"
                            f"Previous {role_label}: {old_priest_name}\n"
                            f"New {role_label}: {new_priest.fullname}\n"
                            f"Service: {booking.service}\n"
                            f"Devotee: {booking.devotee_name}\n"
                            f"Date: {booking.booking_date}\n\n"
                            f"Action taken by Admin from the dashboard.\n\n"
                            f"Regards,\nKarya Siddhi System",
                            settings.DEFAULT_FROM_EMAIL,
                            admin_emails,
                            fail_silently=True,
                        )
                except Exception as e:
                    log_debug(f"Admin email failed during reassignment of Booking #{booking.id}: {e}")

                # 4. To Existing Partners - Notify all other active priests
                active_partners = []
                
                # Check primary priest (if not the one we just assigned)
                if booking.assigned_purohit and booking.assigned_purohit != new_priest and not (target_role == 'lead'):
                    active_partners.append(booking.assigned_purohit)
                
                # Check all other additional priests (through-model)
                for partner_priest in booking.get_active_additional_priests:
                    if partner_priest != new_priest:
                        active_partners.append(partner_priest)

                # Send individual notification to each active partner
                for partner in list(set(active_partners)):
                    try:
                        partner_email = getattr(partner.user, 'email', None) if partner.user else None
                        if partner_email:
                            send_mail(
                                f'Update for Booking #{booking.id} – New Partner Assigned',
                                f"Hello {partner.fullname},\n\n"
                                f"The slot for {role_label} in Booking #{booking.id} has been filled by {new_priest.fullname}.\n\n"
                                f"You will be working together for this Puja.\n\n"
                                f"Regards,\nKarya Siddhi Team",
                                settings.DEFAULT_FROM_EMAIL,
                                [partner_email],
                                fail_silently=True,
                            )
                    except Exception as e:
                        log_debug(f"Partner priest email failed during reassignment of Booking #{booking.id}: {e}")

            except Exception as e:
                log_debug(f"Error in notification block during reassignment of Booking #{booking.id}: {e}")

            messages.success(request, f"Successfully re-assigned {role_label} to {new_priest.fullname}.")
            return redirect('admin_bookings_manage')


    # Determine the display label for the role
    role_label = "Lead Purohit"
    if target_role == 'additional':
        role_label = "Additional Purohit (Legacy)"
    elif target_role == 'extra':
        role_label = "Additional Purohit"

    # For 'extra' role, find the specific cancelled relationship
    cancelled_rel = None
    if target_role == 'extra' and relation_id:
        try:
            cancelled_rel = BookingAdditionalPriest.objects.get(pk=relation_id)
        except BookingAdditionalPriest.DoesNotExist:
            pass

    context = {
        'booking': booking,
        'priests': available_priests,
        'target_role': target_role,
        'relation_id': relation_id,
        'role_label': role_label,
        'cancelled_rel': cancelled_rel,
        'old_priest_obj': cancelled_rel.priest if cancelled_rel else (booking.assigned_purohit if target_role == 'lead' else None)
    }
    return render(request, 'pages/admin_reassign_booking.html', context)

def blog_detail(request, blog_slug):
    """Render the detailed page for a specific blog."""
    blog = get_object_or_404(Blog, slug=blog_slug)
    recent_blogs = Blog.objects.exclude(id=blog.id).order_by('-date', '-created_at')[:3]
    
    context = {
        'blog': blog,
        'blog_slug': blog_slug,
        'recent_blogs': recent_blogs
    }
    return render(request, 'pages/blog_detail.html', context)


@login_required
def generate_booking_pdf(request, booking_id):
    """Generates a role-specific booking confirmation PDF."""
    booking = get_object_or_404(Booking, id=booking_id)
    
    # Security: Only allow Devotee or Priest of this booking to download
    is_devotee = (request.user == booking.devotee)
    # Check if priest profile exists and matches
    is_priest = False
    if hasattr(request.user, 'priest_profile') and booking.assigned_purohit == request.user.priest_profile:
        is_priest = True
        
    if not (is_devotee or is_priest):
        messages.error(request, "You do not have permission to download this document.")
        return redirect('home')
    
    # PDF is only for confirmed, in-progress or completed bookings
    if booking.status not in ['confirmed', 'completed']:
        messages.error(request, "Confirmation PDF is only available for confirmed services.")
        if is_priest:
            return redirect('priest_bookings')
        return redirect('my_bookings')

    # Get proper service name from DB
    service_name = get_service_title(booking.service)

    template_path = 'core/pdf_booking.html'
    context = {
        'booking': booking,
        'service_name': service_name,
        'is_priest_view': is_priest,
    }
    
    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="KaryaSiddhi_Booking_{booking.id}.pdf"'
    
    template = get_template(template_path)
    html = template.render(context)
    
    # Render PDF
    pisa_status = pisa.CreatePDF(html, dest=response)
    
    if pisa_status.err:
        return HttpResponse('Error generating PDF document', status=500)
        
    return response

def feedback_form(request, token):
    """Secure one-time feedback form for devotees."""
    feedback = get_object_or_404(BookingFeedback, token=token)
    booking = feedback.booking
    
    if request.method == 'POST' and not feedback.is_submitted:
        rating = request.POST.get('rating')
        comments = request.POST.get('comments')
        
        if rating:
            feedback.rating = int(rating)
            feedback.comments = comments
            feedback.is_submitted = True
            feedback.submitted_at = timezone.now()
            feedback.save()
            
            # Send Emails
            from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@karyasiddhi.com')
            admin_email = getattr(settings, 'ADMIN_EMAIL', 'admin@karyasiddhi.com')
            service_title = booking.service
            
            # Prepare priest names
            extra_names = ', '.join(ap.priest.fullname for ap in booking.get_active_additional_priests())
            priest_info = f"Lead Priest: {booking.assigned_purohit.fullname}"
            if extra_names:
                priest_info += f"\nAdditional Priest(s): {extra_names}"

            # 1. Devotee Confirmation
            try:
                send_mail(
                    'Feedback Received â€“ Karya Siddhi',
                    f"Namaste {booking.devotee_name},\n\n"
                    "Thank you for sharing your feedback with us. It helps us maintain the highest standards for our spiritual services.\n\n"
                    f"Ritual: {service_title}\n"
                    f"{priest_info}\n"
                    f"Rating: {feedback.rating}/5\n"
                    f"Comments: {feedback.comments or 'None'}\n\n"
                    "Regards,\nKarya Siddhi Team",
                    from_email,
                    [booking.devotee.email],
                    fail_silently=True
                )
            except: pass

            # 2. Admin Notification
            try:
                send_mail(
                    f'New Feedback Received - Booking #{booking.id}',
                    f"New survey submission for Booking #{booking.id}\n\n"
                    f"Devotee: {booking.devotee_name} ({booking.devotee.email})\n"
                    f"Ritual: {service_title}\n"
                    f"{priest_info}\n"
                    f"Rating: {feedback.rating}/5\n"
                    f"Comments: {feedback.comments or 'None'}\n\n"
                    f"Date: {booking.booking_date}\n",
                    from_email,
                    [admin_email],
                    fail_silently=True
                )
            except: pass

            messages.success(request, "Thank you for your feedback!")
            return redirect('feedback_form', token=token)

    return render(request, 'pages/feedback_form.html', {
        'feedback': feedback,
        'booking': booking,
        'is_read_only': feedback.is_submitted
    })
@login_required
def raise_enquiry(request):
    """Allows devotees to raise an enquiry for a completed booking within a 24h window."""
    if request.method == 'POST':
        booking_id = request.POST.get('booking_id')
        category_id = request.POST.get('category')
        message = request.POST.get('message')
        
        booking = get_object_or_404(Booking, id=booking_id, devotee=request.user)
        
        # Check if enquiry is allowed via model property (24h rule + status + flag)
        if not booking.can_raise_enquiry:
            if booking.status != 'completed':
                messages.error(request, "Enquiries can only be raised for completed bookings.")
            elif booking.enquiry_raised:
                messages.warning(request, "An enquiry has already been raised for this booking.")
            else:
                messages.error(request, "The 24-hour enquiry window for this ritual has expired.")
            return redirect('my_bookings')
            
        if message:
            category = None
            if category_id:
                category = EnquiryCategory.objects.filter(id=category_id, is_active=True).first()
            if not category:
                messages.error(request, "Please select a valid enquiry category.")
                return redirect('my_bookings')

            # Create the enquiry (use update_or_create to prevent IntegrityError if flag is out of sync)
            enquiry, created = BookingEnquiry.objects.update_or_create(
                booking=booking,
                defaults={'category': category, 'message': message}
            )
            
            if not booking.enquiry_raised:
                booking.enquiry_raised = True
                booking.save(update_fields=['enquiry_raised'], skip_validation=True)

            # --- Internal Notification for Devotee & Admins ---
            from .models import Notification
            
            # 1. To Devotee
            title_for_notif = get_service_title(booking.service)
            Notification.objects.create(
                user=request.user,
                title='Enquiry Submitted',
                message=f"Your enquiry regarding booking #{booking.id} ({title_for_notif}) has been submitted successfully.",
                notification_type='enquiry_new'
            )

            # 2. To Admins
            admin_users = User.objects.filter(is_superuser=True)
            for admin in admin_users:
                Notification.objects.create(
                    user=admin,
                    title='New Enquiry Raised',
                    message=f"A new enquiry has been raised for booking #{booking.id} by {booking.devotee_name}.",
                    notification_type='enquiry_new'
                )
            
            # --- Email Notifications (Centralized) ---
            from .utils.email_notifications import send_enquiry_emails
            send_enquiry_emails(booking, category.name, message)

            messages.success(request, "Your enquiry has been submitted. Our team will contact you soon.")
        else:
            messages.error(request, "Please provide a message for your enquiry.")
            
    return redirect('my_bookings')


@login_required
def get_notifications(request):
    """Fetch recent notifications for the user."""
    from .models import Notification
    notifications = Notification.objects.filter(user=request.user).order_by('-created_at')[:10]
    return render(request, 'includes/notifications_list.html', {'notifications': notifications})

@login_required
def mark_all_notifications_read(request):
    """Mark all unread notifications for the user as read."""
    if request.method != 'POST':
        return HttpResponse(status=405)
        
    from .models import Notification
    Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
    
    # Return component partial if using HTMX to update the bell area
    if request.headers.get('HX-Request'):
        return render(request, 'includes/notifications_component.html')

    return JsonResponse({'status': 'success'})
