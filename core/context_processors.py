from .models import SEOMetadata

def seo_metadata(request):
    """
    Fetch SEO metadata for the current path and inject into context.
    Default values are provided if no metadata is found in DB.
    """
    path = request.path
    try:
        seo = SEOMetadata.objects.get(path=path)
        return {
            'seo_title': seo.title_tag,
            'seo_description': seo.meta_description,
            'seo_keywords': seo.keywords,
            'seo_og_image': seo.og_image.url if seo.og_image else None,
        }
    except SEOMetadata.DoesNotExist:
        return {
            'seo_title': 'Karya Siddhi - Authentic Vedic Services',
            'seo_description': 'Experience divine blessings through personalized Vedic rituals, Pujas, and Homas.',
            'seo_keywords': 'Pooja, Vedic Rituals, Homa, Hindu Priest',
            'seo_og_image': None,
        }

def cart_count(request):
    """
    Inject the current devotee's cart count into every template.
    """
    if request.user.is_authenticated and not hasattr(request.user, 'priest_profile'):
        from .models import Booking
        count = Booking.objects.filter(devotee=request.user, status='in_cart').count()
        return {'cart_count': count}
    return {'cart_count': 0}

def notification_count(request):
    """
    Inject the count of unread notifications into every template.
    """
    if request.user.is_authenticated:
        from .models import Notification
        count = Notification.objects.filter(user=request.user, is_read=False).count()
        return {'unread_notifications_count': count}
    return {'unread_notifications_count': 0}
