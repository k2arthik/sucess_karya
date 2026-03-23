from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import user_passes_test
from django.contrib import messages
from django.contrib.auth.models import User
from django.db.models import Sum
from django.utils import timezone
from .models import (
    Puja, DevoteeProfile, PriestProfile, Booking, 
    SEOMetadata, BookingEnquiry, PriestPerformance, GlobalSetting
)
from .forms import (
    PujaForm, AdminDevoteeEditForm, AdminPurohitEditForm, 
    SEOMetadataForm, GlobalSettingForm
)

def is_admin(user):
    return user.is_authenticated and user.is_superuser

# ─── Admin Dashboard Overview ──────────────────────────────────────────────
@user_passes_test(is_admin, login_url='admin_login')
def admin_dashboard_overview(request):
    # Only show/count bookings with successful payment
    success_bookings = Booking.objects.filter(payment_status='SUCCESS')
    
    total_bookings = success_bookings.count()
    total_devotees = DevoteeProfile.objects.count()
    total_purohits = PriestProfile.objects.count()
    pending_purohits = PriestProfile.objects.filter(status='PENDING').count()
    total_revenue = success_bookings.filter(status='completed').aggregate(Sum('amount'))['amount__sum'] or 0
    pending_enquiries = BookingEnquiry.objects.filter(booking__payment_status='SUCCESS').count()
    
    recent_bookings = success_bookings.order_by('-created_at')[:10]
    top_priests = PriestPerformance.objects.all().order_by('-rating', '-completed_successful')[:5]
    
    # Map booking.service (slug) to readable title for the template
    for booking in recent_bookings:
        puja = Puja.objects.filter(slug=booking.service).first()
        booking.service_name = puja.title if puja else booking.service

    context = {
        'total_bookings': total_bookings,
        'total_devotees': total_devotees,
        'total_purohits': total_purohits,
        'pending_purohits_count': pending_purohits,
        'total_revenue': total_revenue,
        'pending_enquiries': pending_enquiries,
        'recent_bookings': recent_bookings,
        'top_priests': top_priests,
    }
    return render(request, 'dashboard/admin_overview.html', context)

from django.core.signing import TimestampSigner, BadSignature, SignatureExpired
from .utils.purohit_approval import notify_purohit_status_update

@user_passes_test(is_admin, login_url='admin_login')
def admin_approve_purohit(request, profile_id, token):
    signer = TimestampSigner()
    try:
        # Validate token (valid for 7 days)
        unsigned_id = signer.unsign(token, max_age=60*60*24*7)
        if str(unsigned_id) != str(profile_id):
            messages.error(request, "Invalid approval token.")
            return redirect('admin_purohit_list')
    except (SignatureExpired, BadSignature):
        messages.error(request, "Approval link has expired or is invalid.")
        return redirect('admin_purohit_list')

    profile = get_object_or_404(PriestProfile, id=profile_id)
    if profile.status == 'APPROVED':
        messages.info(request, "This Purohit is already approved.")
    else:
        profile.status = 'APPROVED'
        profile.save()
        notify_purohit_status_update(profile)
        messages.success(request, f"Purohit {profile.fullname} has been approved successfully.")
    
    return redirect('admin_purohit_list')

@user_passes_test(is_admin, login_url='admin_login')
def admin_reject_purohit(request, profile_id, token):
    signer = TimestampSigner()
    try:
        unsigned_id = signer.unsign(token, max_age=60*60*24*7)
        if str(unsigned_id) != str(profile_id):
            messages.error(request, "Invalid rejection token.")
            return redirect('admin_purohit_list')
    except (SignatureExpired, BadSignature):
        messages.error(request, "Rejection link has expired or is invalid.")
        return redirect('admin_purohit_list')

    profile = get_object_or_404(PriestProfile, id=profile_id)
    if profile.status == 'REJECTED':
        messages.info(request, "This Purohit is already rejected.")
    else:
        profile.status = 'REJECTED'
        profile.save()
        notify_purohit_status_update(profile)
        messages.warning(request, f"Purohit {profile.fullname} has been rejected.")

    return redirect('admin_purohit_list')

@user_passes_test(is_admin, login_url='admin_login')
def admin_approve_purohit_direct(request, profile_id):
    profile = get_object_or_404(PriestProfile, id=profile_id)
    profile.status = 'APPROVED'
    profile.save()
    notify_purohit_status_update(profile)
    messages.success(request, f"Purohit {profile.fullname} has been approved.")
    return redirect('admin_purohit_list')

@user_passes_test(is_admin, login_url='admin_login')
def admin_reject_purohit_direct(request, profile_id):
    profile = get_object_or_404(PriestProfile, id=profile_id)
    profile.status = 'REJECTED'
    profile.save()
    notify_purohit_status_update(profile)
    messages.warning(request, f"Purohit {profile.fullname} has been rejected.")
    return redirect('admin_purohit_list')

# ─── Puja Management ────────────────────────────────────────────────────────
@user_passes_test(is_admin, login_url='admin_login')
def admin_puja_list(request):
    pujas = Puja.objects.all().order_by('display_order', 'title')
    return render(request, 'dashboard/puja_list.html', {'pujas': pujas})

@user_passes_test(is_admin, login_url='admin_login')
def admin_puja_edit(request, slug=None):
    instance = get_object_or_404(Puja, slug=slug) if slug else None
    if request.method == 'POST':
        form = PujaForm(request.POST, request.FILES, instance=instance)
        if form.is_valid():
            form.save()
            messages.success(request, f"Puja service {'updated' if instance else 'created'} successfully.")
            return redirect('admin_puja_list')
    else:
        form = PujaForm(instance=instance)
    
    return render(request, 'dashboard/puja_form.html', {'form': form, 'instance': instance})

@user_passes_test(is_admin, login_url='admin_login')
def admin_puja_delete(request, slug):
    puja = get_object_or_404(Puja, slug=slug)
    puja.delete()
    messages.success(request, "Puja service deleted successfully.")
    return redirect('admin_puja_list')

# ─── Devotee Management ──────────────────────────────────────────────────────
@user_passes_test(is_admin, login_url='admin_login')
def admin_devotee_list(request):
    devotees = DevoteeProfile.objects.all().order_by('-created_at')
    return render(request, 'dashboard/devotee_list.html', {'devotees': devotees})

@user_passes_test(is_admin, login_url='admin_login')
def admin_devotee_edit(request, user_id):
    profile = get_object_or_404(DevoteeProfile, user_id=user_id)
    if request.method == 'POST':
        form = AdminDevoteeEditForm(request.POST, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, "Devotee profile updated successfully.")
            return redirect('admin_devotee_list')
    else:
        form = AdminDevoteeEditForm(instance=profile)
    
    return render(request, 'dashboard/user_form.html', {
        'form': form, 
        'user_obj': profile, 
        'user_type': 'Devotee'
    })

@user_passes_test(is_admin, login_url='admin_login')
def admin_devotee_delete(request, user_id):
    user = get_object_or_404(User, id=user_id)
    user.delete()
    messages.success(request, "Devotee account deleted successfully.")
    return redirect('admin_devotee_list')

# ─── Purohit Management ──────────────────────────────────────────────────────
@user_passes_test(is_admin, login_url='admin_login')
def admin_purohit_list(request):
    query = request.GET.get('q', '')
    purohits = PriestProfile.objects.all().order_by('-created_at')
    
    if query:
        from django.db.models import Q
        purohits = purohits.filter(
            Q(fullname__icontains=query) |
            Q(specialization__icontains=query) |
            Q(mobile__icontains=query) |
            Q(location__icontains=query)
        )
    
    # Check if HTMX request
    if request.headers.get('HX-Request') == 'true':
        return render(request, 'dashboard/partials/purohit_table_rows.html', {'purohits': purohits})
        
    return render(request, 'dashboard/purohit_list.html', {'purohits': purohits, 'query': query})

@user_passes_test(is_admin, login_url='admin_login')
def admin_purohit_edit(request, user_id):
    profile = get_object_or_404(PriestProfile, user_id=user_id)
    if request.method == 'POST':
        form = AdminPurohitEditForm(request.POST, request.FILES, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, "Purohit profile updated successfully.")
            return redirect('admin_purohit_list')
    else:
        form = AdminPurohitEditForm(instance=profile)
    
    return render(request, 'dashboard/user_form.html', {
        'form': form, 
        'user_obj': profile, 
        'user_type': 'Purohit'
    })

@user_passes_test(is_admin, login_url='admin_login')
def admin_purohit_delete(request, user_id):
    user = get_object_or_404(User, id=user_id)
    user.delete()
    messages.success(request, "Purohit account deleted successfully.")
    return redirect('admin_purohit_list')

# ─── SEO Management ──────────────────────────────────────────────────────────
@user_passes_test(is_admin, login_url='admin_login')
def admin_seo_list(request):
    seo_records = SEOMetadata.objects.all().order_by('path')
    return render(request, 'dashboard/seo_list.html', {'seo_records': seo_records})

@user_passes_test(is_admin, login_url='admin_login')
def admin_seo_edit(request, seo_id=None):
    instance = get_object_or_404(SEOMetadata, id=seo_id) if seo_id else None
    if request.method == 'POST':
        form = SEOMetadataForm(request.POST, instance=instance)
        if form.is_valid():
            form.save()
            messages.success(request, f"SEO record {'updated' if instance else 'created'} successfully.")
            return redirect('admin_seo_list')
    else:
        form = SEOMetadataForm(instance=instance)
    
    return render(request, 'dashboard/seo_form.html', {'form': form, 'instance': instance})

@user_passes_test(is_admin, login_url='admin_login')
def admin_seo_delete(request, seo_id):
    seo = get_object_or_404(SEOMetadata, id=seo_id)
    seo.delete()
    messages.success(request, "SEO record deleted successfully.")
    return redirect('admin_seo_list')

# ─── Inquiry Management ──────────────────────────────────────────────────────
@user_passes_test(is_admin, login_url='admin_login')
def admin_inquiry_list(request):
    inquiries = BookingEnquiry.objects.all().order_by('-created_at')
    return render(request, 'dashboard/inquiry_list.html', {'inquiries': inquiries})
# ─── Settings Management ──────────────────────────────────────────────────────
@user_passes_test(is_admin, login_url='admin_login')
def admin_settings_list(request):
    settings = GlobalSetting.objects.all().order_by('key')
    return render(request, 'dashboard/admin_settings.html', {'settings': settings})

@user_passes_test(is_admin, login_url='admin_login')
def admin_setting_edit(request, key):
    instance = get_object_or_404(GlobalSetting, key=key)
    if request.method == 'POST':
        form = GlobalSettingForm(request.POST, instance=instance)
        if form.is_valid():
            form.save()
            messages.success(request, f"Setting '{key}' updated successfully.")
            return redirect('admin_settings_list')
    else:
        form = GlobalSettingForm(instance=instance)
    
    return render(request, 'dashboard/admin_setting_form.html', {'form': form, 'instance': instance})
