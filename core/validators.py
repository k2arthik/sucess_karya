import re
from django.core.exceptions import ValidationError

def validate_password_complexity(value):
    """
    Validator to ensure password meets complexity requirements:
    - Minimum 8 characters
    - At least one uppercase letter
    - At least one lowercase letter
    - At least one number
    - At least one special character
    """
    if len(value) < 8 :
        raise ValidationError("Password must be at least 8 characters long.")
    
    if not re.search(r'[A-Z]', value):
        raise ValidationError("Password must include at least one uppercase letter (A-Z).")
        
    if not re.search(r'[a-z]', value):
        raise ValidationError("Password must include at least one lowercase letter (a-z).")
        
    if not re.search(r'[0-9]', value):
        raise ValidationError("Password must include at least one number (0-9).")
        
    if not re.search(r'[!@#$%^&*(),.?":{}|<>]', value):
        raise ValidationError("Password must include at least one special character (e.g., !@#$%^&*).")
