import random
from django.core.mail import send_mail
from django.conf import settings
from django.utils import timezone
from datetime import timedelta
from .models import OTPVerification

def generate_otp(length=6):
    """Generates a secure numeric OTP of given length."""
    return ''.join([str(random.randint(0, 9)) for _ in range(length)])

def create_and_send_otp(email=None, mobile=None, purpose='registration'):
    """
    Creates an OTP record and sends it via email or mobile.
    Returns the created OTPVerification object or None on failure.
    """
    if not email and not mobile:
        return None

    # Deactivate any previous pending OTPs for this user/purpose
    OTPVerification.objects.filter(
        email=email, mobile=mobile, purpose=purpose, is_verified=False
    ).update(is_verified=True) # Or delete them, but marking verified/used is safer for audit

    otp_code = generate_otp()
    expires_at = timezone.now() + timedelta(minutes=30)

    otp_record = OTPVerification.objects.create(
        email=email,
        mobile=mobile,
        otp_code=otp_code,
        purpose=purpose,
        expires_at=expires_at
    )

    if email:
        _send_email_otp(email, otp_code)
    
    if mobile:
        _send_mobile_otp(mobile, otp_code)

    return otp_record

def _send_email_otp(email, otp_code):
    """Sends OTP via email."""
    subject = 'Your Karya Siddhi Verification Code'
    message = f'Your One Time Password (OTP) is: {otp_code}\n\nThis code is valid for 15 minutes. Please do not share this code with anyone.'
    try:
        from .views import log_debug
        send_mail(
            subject,
            message,
            settings.DEFAULT_FROM_EMAIL,
            [email],
            fail_silently=False,
        )
        log_debug(f"Email OTP sent successfully to {email}")
        return True
    except Exception as e:
        from .views import log_debug
        log_debug(f"Error sending email OTP to {email}: {str(e)}")
        print(f"Error sending email OTP to {email}: {e}")
        return False

def _send_mobile_otp(mobile, otp_code):
    """
    Sends OTP via SMS. 
    Currently commented out/stubbed as per requirements.
    """
    # TODO: Implement SMS Gateway (e.g., Twilio, Fast2SMS)
    # import requests
    # url = "https://www.fast2sms.com/dev/bulkV2"
    # payload = f"variables_values={otp_code}&route=otp&numbers={mobile}"
    # headers = {
    #     'authorization': settings.FAST2SMS_API_KEY,
    #     'Content-Type': "application/x-www-form-urlencoded",
    #     'Cache-Control': "no-cache",
    # }
    # try:
    #     response = requests.request("POST", url, data=payload, headers=headers)
    #     return response.ok
    # except Exception as e:
    #     print(f"Error sending mobile OTP to {mobile}: {e}")
    #     return False
    
    # Development stub: Print to console
    print(f"[DEV] Simulated SMS to {mobile}: Your OTP is {otp_code}")
    return True

def verify_otp(email=None, mobile=None, otp_code=None, purpose='registration'):
    """
    Verifies the provided OTP code against the database.
    Marks as verified if successful.
    Returns True if valid, False otherwise.
    """
    if not otp_code or (not email and not mobile):
        return False

    try:
        # Find the most recent unverified OTP for this identifier and purpose
        otp_record = OTPVerification.objects.filter(
            email=email,
            mobile=mobile,
            purpose=purpose,
            is_verified=False
        ).latest('created_at')

        is_valid = otp_record.is_valid()
        code_matches = otp_record.otp_code == str(otp_code).strip()
        
        print(f"[OTP DEBUG] Verifying for {email}/{mobile}. Recent OTP: {otp_record.otp_code}. Provided: {otp_code}. Is Valid: {is_valid}. Code Matches: {code_matches}")

        if is_valid and code_matches:
            # Mark as used/verified
            otp_record.is_verified = True
            otp_record.save()
            return True
        else:
            print(f"[OTP DEBUG] Verification failed: valid={is_valid}, match={code_matches}")
            
    except OTPVerification.DoesNotExist:
        print(f"[OTP DEBUG] No pending OTP found for {email}/{mobile} and purpose {purpose}")
        pass
        
    return False
