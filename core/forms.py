from django import forms
from django.core.exceptions import ValidationError
from django.contrib.auth.models import User
from .models import PriestProfile, DevoteeProfile, SEOMetadata, GlobalSetting
from .validators import validate_password_complexity
from django_recaptcha.fields import ReCaptchaField
from django_recaptcha.widgets import ReCaptchaV2Checkbox

class SEOMetadataForm(forms.ModelForm):
    class Meta:
        model = SEOMetadata
        fields = ['path', 'title_tag', 'meta_description', 'keywords']
        widgets = {
            'path': forms.TextInput(attrs={'placeholder': 'e.g., /services/', 'class': 'form-control'}),
            'title_tag': forms.TextInput(attrs={'placeholder': 'Meta Title Tag', 'class': 'form-control'}),
            'meta_description': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Meta Description', 'class': 'form-control'}),
            'keywords': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Keywords (comma separated)', 'class': 'form-control'}),
        }
from django.utils.safestring import mark_safe
from .models import Puja

class PujaForm(forms.ModelForm):
    class Meta:
        model = Puja
        fields = [
            'title', 'category', 'short_description', 'full_description', 'page_description',
            'benefits', 'inclusions', 'image', 'duration', 'price', 
            'pandits', 'location', 'deity', 'required_purohits', 
            'is_active', 'is_featured', 'display_order'
        ]
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control'}),
            'short_description': forms.Textarea(attrs={'rows': 2, 'class': 'form-control'}),
            'full_description': forms.Textarea(attrs={'rows': 5, 'class': 'form-control'}),
            'page_description': forms.Textarea(attrs={'rows': 2, 'class': 'form-control'}),
            'benefits': forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}),
            'inclusions': forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}),
            'duration': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g., 2 hours'}),
            'pandits': forms.TextInput(attrs={'class': 'form-control'}),
            'location': forms.TextInput(attrs={'class': 'form-control'}),
            'deity': forms.TextInput(attrs={'class': 'form-control'}),
            'price': forms.NumberInput(attrs={'class': 'form-control'}),
            'required_purohits': forms.NumberInput(attrs={'class': 'form-control'}),
            'display_order': forms.NumberInput(attrs={'class': 'form-control'}),
        }

class PriestRegistrationForm(forms.ModelForm):
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'placeholder': 'Create a strong password'}),
        validators=[validate_password_complexity],
        help_text="Minimum 8 chars, 1 uppercase, 1 lowercase, 1 number, and 1 special character."
    )
    email = forms.EmailField(required=True)
    photo = forms.ImageField(required=True)  # Required at registration
    language = forms.CharField(required=True, help_text="Enter languages separated by commas (e.g., Telugu, Hindi, English)")
    captcha = ReCaptchaField(widget=ReCaptchaV2Checkbox, label='')
    
    class Meta:
        model = PriestProfile
        fields = [
            'fullname', 'mobile', 'experience', 'language',
            'gothram', 'qualification', 'qualification_place',
            'formal_vedic_training', 'knows_smaardham', 'organize_scientifically',
            'can_perform_rituals', 'location', 'specialization',
            'photo', 'certificate', 'id_proof'
        ]
        widgets = {
            'gothram': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Enter your Gothram'}),
            'qualification': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Highest Educational Qualification'}),
            'qualification_place': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Gurukulam / Vedic Institution'}),
            'formal_vedic_training': forms.RadioSelect(choices=[(True, 'Yes'), (False, 'No')]),
            'knows_smaardham': forms.RadioSelect(choices=[(True, 'Yes'), (False, 'No')]),
            'organize_scientifically': forms.RadioSelect(choices=[(True, 'Yes'), (False, 'No')]),
            'can_perform_rituals': forms.RadioSelect(choices=[(True, 'Yes'), (False, 'No')]),
        }
        labels = {
            'qualification': 'Highest Educational Qualification',
            'qualification_place': 'Gurukulam / Vedic Institution',
            'formal_vedic_training': 'Have you formally undergone Vedic training?',
            'knows_smaardham': 'Have you know of the Veda called Smaardham?',
            'organize_scientifically': 'Can you organize the program scientifically?',
            'can_perform_rituals': 'Can perform as per scriptures?',
        }
    def clean_mobile(self):
        mobile = self.cleaned_data.get('mobile')
        if mobile:
            mobile = str(mobile).strip()
            if not mobile.isdigit():
                raise forms.ValidationError("Mobile number must contain only digits.")
            if len(mobile) != 10:
                raise forms.ValidationError("Mobile number must be exactly 10 digits.")
        return mobile

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("This email is already registered. Please use another email.")
        return email

    def clean_language(self):
        language = self.cleaned_data.get('language')
        if isinstance(language, str):
            # Split by comma if it's a string from CharField or test data
            return [s.strip() for s in language.split(',') if s.strip()]
        return [language] if language else []
    
    

class PriestEditForm(forms.ModelForm):
    language = forms.CharField(required=True, help_text="Enter languages separated by commas (e.g., Telugu, Hindi, English)")

    class Meta:
        model = PriestProfile
        fields = [
            'fullname', 'mobile', 'experience', 'language',
            'gothram', 'qualification', 'qualification_place',
            'formal_vedic_training', 'knows_smaardham', 'organize_scientifically',
            'can_perform_rituals', 'location', 'specialization',
            'photo', 'certificate', 'id_proof'
        ]
        widgets = {
            'gothram': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Enter your Gothram'}),
            'qualification': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Enter your Divine Qualifications'}),
            'qualification_place': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Enter place of qualification'}),
            'formal_vedic_training': forms.RadioSelect(choices=[(True, 'Yes'), (False, 'No')]),
            'knows_smaardham': forms.RadioSelect(choices=[(True, 'Yes'), (False, 'No')]),
            'organize_scientifically': forms.RadioSelect(choices=[(True, 'Yes'), (False, 'No')]),
            'can_perform_rituals': forms.RadioSelect(choices=[(True, 'Yes'), (False, 'No')]),
        }
        labels = {
            'qualification': 'Highest Educational Qualification',
            'qualification_place': 'Gurukulam / Vedic Institution',
            'formal_vedic_training': 'Have you formally undergone Vedic training?',
            'knows_smaardham': 'Have you know of the Veda called Smaardham?',
            'organize_scientifically': 'Can you organize the program scientifically?',
            'can_perform_rituals': 'Can perform as per scriptures?',
        }
    
    def clean_language(self):
        language = self.cleaned_data.get('language')
        if isinstance(language, str):
            return [s.strip() for s in language.split(',') if s.strip()]
        return [language] if language else []

    def clean_mobile(self):
        mobile = self.cleaned_data.get('mobile')
        if mobile:
            mobile = str(mobile).strip()
            if not mobile.isdigit():
                raise forms.ValidationError("Mobile number must contain only digits.")
            if len(mobile) != 10:
                raise forms.ValidationError("Mobile number must be exactly 10 digits.")
        return mobile

class DevoteeRegistrationForm(forms.ModelForm):
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'placeholder': 'Create a strong password'}),
        validators=[validate_password_complexity],
        help_text="Minimum 8 chars, 1 uppercase, 1 lowercase, 1 number, and 1 special character."
    )
    confirm_password = forms.CharField(widget=forms.PasswordInput(attrs={'placeholder': 'Confirm password'}))
    email = forms.EmailField(required=True)
    captcha = ReCaptchaField(widget=ReCaptchaV2Checkbox, label='')

    class Meta:
        model = DevoteeProfile
        fields = ['fullname', 'mobile', 'address']
        widgets = {
            'address': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Enter your address', 'required': True}),
        }

    def clean_mobile(self):
        mobile = self.cleaned_data.get('mobile')
        if mobile:
            mobile = str(mobile).strip()
            if not mobile.isdigit():
                raise forms.ValidationError("Mobile number must contain only digits.")
            if len(mobile) != 10:
                raise forms.ValidationError("Mobile number must be exactly 10 digits.")
        return mobile


    def clean_email(self):
        email = self.cleaned_data.get('email')
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("This email is already registered. Please use another email.")
        return email

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get("password")
        confirm_password = cleaned_data.get("confirm_password")

        if password and confirm_password and password != confirm_password:
            raise forms.ValidationError("Passwords do not match.")
        
        return cleaned_data

class PriestLoginForm(forms.Form):
    login_id = forms.CharField(label="Mobile Number or Email", help_text="Enter your 10-digit mobile number or registered email")
    password = forms.CharField(widget=forms.PasswordInput())

class PurohitResetPasswordForm(forms.Form):
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'placeholder': 'Create new strong password'}),
        label="New Password",
        validators=[validate_password_complexity],
        help_text="Minimum 8 chars, 1 uppercase, 1 lowercase, 1 number, and 1 special character."
    )
    confirm_password = forms.CharField(
        widget=forms.PasswordInput(attrs={'placeholder': 'Confirm new password'}),
        label="Confirm Password"
    )

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get("password")
        confirm_password = cleaned_data.get("confirm_password")

        if password and confirm_password and password != confirm_password:
            error_message = mark_safe('<span style="color: red; font-weight: bold;">Passwords do not match.</span>')
            raise forms.ValidationError(error_message)
        
        return cleaned_data
class AdminDevoteeEditForm(forms.ModelForm):
    class Meta:
        model = DevoteeProfile
        fields = ['fullname', 'mobile', 'address']
        css_class = 'sacred-input'
        widgets = {
            'fullname': forms.TextInput(attrs={'class': css_class}),
            'mobile': forms.TextInput(attrs={'class': css_class}),
            'address': forms.Textarea(attrs={'class': css_class, 'rows': 3}),
        }

class AdminPurohitEditForm(forms.ModelForm):
    class Meta:
        model = PriestProfile
        fields = [
            'fullname', 'mobile', 'location', 'experience', 'qualification', 'qualification_place',
            'gothram', 'specialization', 'language', 'formal_vedic_training', 'knows_smaardham',
            'organize_scientifically', 'can_perform_rituals', 'photo', 'certificate', 'id_proof',
            'status', 'services'
        ]
        css_class = 'sacred-input'
        widgets = {
            'fullname': forms.TextInput(attrs={'class': css_class}),
            'mobile': forms.TextInput(attrs={'class': css_class}),
            'location': forms.Textarea(attrs={'class': css_class, 'rows': 2}),
            'experience': forms.NumberInput(attrs={'class': css_class}),
            'qualification': forms.TextInput(attrs={'class': css_class}),
            'qualification_place': forms.TextInput(attrs={'class': css_class}),
            'gothram': forms.TextInput(attrs={'class': css_class}),
            'specialization': forms.TextInput(attrs={'class': css_class}),
            'status': forms.Select(attrs={'class': css_class}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Handle JSON fields and Bool fields if needed to ensure they look good in the form
        for field_name in ['formal_vedic_training', 'knows_smaardham', 'organize_scientifically', 'can_perform_rituals']:
            if field_name in self.fields:
                self.fields[field_name].widget.attrs.update({'class': 'form-check-input'})

        # Custom display for JSON services if possible, or just leave as is for now


class OTPVerificationForm(forms.Form):
    """
    A simple form to collect the 6-digit OTP code entered by the user.
    Used in Step 2 of the registration flow.
    """
    otp_code = forms.CharField(
        label='Enter OTP',
        max_length=6,
        min_length=6,
        widget=forms.TextInput(attrs={
            'placeholder': 'Enter 6-digit OTP',
            'class': 'form-control otp-input',
            'autocomplete': 'one-time-code',
            'inputmode': 'numeric',
            'pattern': '[0-9]{6}',
            'maxlength': '6',
        }),
        help_text='Enter the 6-digit OTP sent to your email.'
    )

    def clean_otp_code(self):
        otp = self.cleaned_data.get('otp_code', '').strip()
        if not otp.isdigit():
            raise forms.ValidationError("OTP must contain only digits.")
        if len(otp) != 6:
            raise forms.ValidationError("OTP must be exactly 6 digits.")
        return otp
class GlobalSettingForm(forms.ModelForm):
    class Meta:
        model = GlobalSetting
        fields = ['key', 'value', 'description']
        widgets = {
            'key': forms.TextInput(attrs={'class': 'form-control', 'readonly': 'readonly'}),
            'value': forms.TextInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'readonly': 'readonly'}),
        }
