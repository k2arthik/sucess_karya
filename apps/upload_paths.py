import uuid
import os

def get_upload_path(instance, filename, subfolder):
    """
    Generates a unique upload path following the structure:
    uploads/<subfolder>/<uuid_filename>
    """
    ext = filename.split('.')[-1]
    # Replace filename with uuid4().hex
    unique_filename = f"{uuid.uuid4().hex}.{ext}"
    return os.path.join("uploads", subfolder, unique_filename)

def priest_id_proof_path(instance, filename):
    return get_upload_path(instance, filename, "priests/priest_id_proofs")

def priest_photo_path(instance, filename):
    return get_upload_path(instance, filename, "priests/priest_photo")

def priest_certificate_path(instance, filename):
    return get_upload_path(instance, filename, "priests/priest_certificates")

def service_main_path(instance, filename):
    return get_upload_path(instance, filename, "services/main")

def service_gallery_path(instance, filename):
    return get_upload_path(instance, filename, "services/gallery")

def photo_upload_path(instance, filename):
    """Fallback for any other images/videos that must be in the strict structure"""
    return get_upload_path(instance, filename, "photos")

def video_upload_path(instance, filename):
    """Fallback for any other images/videos that must be in the strict structure"""
    return get_upload_path(instance, filename, "videos/video")
def thumbnail_upload_path(instance, filename):
    """Fallback for any other images/videos that must be in the strict structure"""
    return get_upload_path(instance, filename, "videos/thumbnails")
def blog_upload_path(instance, filename):
    """Fallback for any other images/videos that must be in the strict structure"""
    return get_upload_path(instance, filename, "blogs")

def user_profile_photo_path(instance, filename):
    return get_upload_path(instance, filename, "users/profile_photos")
def general_gallery_path(instance, filename):
    return get_upload_path(instance, filename, "general_gallery/photos")

def home_hero_bg_path(instance, filename):
    return get_upload_path(instance, filename, "herobanner")

def testimonial_upload_path(instance, filename):
    return get_upload_path(instance, filename, "testimonials")



