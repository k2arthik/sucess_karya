from django.conf import settings
from django.core.cache import cache

def get_config(key, default=None):
    """
    Get a configuration value from GlobalSetting model (DB), 
    then fallback to project settings, then to a manual default.
    """
    # 1. Check Database (GlobalSetting model) via Cache
    cache_key = f"global_setting_{key}"
    cached_val = cache.get(cache_key)
    if cached_val is not None:
        return cached_val

    try:
        from core.models import GlobalSetting
        db_setting = GlobalSetting.objects.filter(key=key).first()
        if db_setting:
            val = db_setting.value
            # Basic type conversion for numeric strings
            if val.isdigit():
                 val = int(val)
            
            cache.set(cache_key, val, timeout=3600) # cache for 1 hour
            return val
    except:
        # Avoid issues during migrations or startup
        pass

    # 2. Check project settings (e.g., KARYA_CONFIG = {...})
    config_dict = getattr(settings, 'KARYA_CONFIG', {})
    if key in config_dict:
        return config_dict[key]
    
    # Check if the key exists as a direct setting (e.g., MIN_BOOKING_LEAD_TIME = 48)
    if hasattr(settings, key):
        return getattr(settings, key)
    
    return default
