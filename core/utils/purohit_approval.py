"""
Admin notification utilities for Purohit (Priest) registration and approval.

send_purohit_registration_admin_notification:
    Sends ONE rich HTML email to all superusers with:
    - Full registration details
    - One-click Approve / Reject links (signed, expire in 7 days)
    - PDF attachment of registration data + uploaded documents

notify_purohit_status_update:
    Notifies the Purohit when their status changes (APPROVED / REJECTED).
"""
import io
from django.conf import settings
from django.contrib.auth.models import User
from django.core.mail import EmailMultiAlternatives
from django.core.signing import TimestampSigner


def _get_site_url():
    return getattr(settings, 'SITE_URL', 'http://127.0.0.1:8000')


def _get_admin_emails():
    """Return all superuser email addresses, falling back to DEFAULT_FROM_EMAIL."""
    emails = list(
        User.objects.filter(is_superuser=True)
        .exclude(email='')
        .values_list('email', flat=True)
    )
    return emails or [settings.DEFAULT_FROM_EMAIL]


def _build_approval_links(profile):
    """Generate secure, signed approve/reject links valid for 7 days."""
    signer = TimestampSigner()
    token = signer.sign(str(profile.id))
    # URL-safe token (replace ':' which TimestampSigner produces)
    import urllib.parse
    safe_token = urllib.parse.quote(token, safe='')
    base = _get_site_url()
    approve_url = f"{base}/admin-portal/purohits/approve/{profile.id}/{safe_token}/"
    reject_url  = f"{base}/admin-portal/purohits/reject/{profile.id}/{safe_token}/"
    dashboard_url = f"{base}/admin-portal/purohits/"
    return approve_url, reject_url, dashboard_url


def _bool_to_text(val):
    return "Yes" if val else "No"


def _safe(val, default="N/A"):
    if val is None or val == "" or val == []:
        return default
    if isinstance(val, list):
        return ", ".join(str(v) for v in val)
    return str(val)


def send_purohit_registration_admin_notification(profile):
    """
    Send ONE admin email when a new Purohit registers.
    Includes approval/rejection links and a PDF attachment.
    """
    try:
        admin_emails = _get_admin_emails()
        approve_url, reject_url, dashboard_url = _build_approval_links(profile)
        email_val = profile.user.email if profile.user and profile.user.email else "N/A"

        # ── services list ────────────────────────────────────────────────────
        services_val = _safe(profile.services)

        # ── Plain-text fallback ──────────────────────────────────────────────
        plain_text = f"""
New Purohit Registration — Action Required
==========================================
Name        : {_safe(profile.fullname)}
Email       : {email_val}
Mobile      : {_safe(profile.mobile)}
Location    : {_safe(profile.location)}
Experience  : {_safe(profile.experience)} years
Languages   : {_safe(profile.language)}
Gothram     : {_safe(profile.gothram)}
Qualification       : {_safe(profile.qualification)}
Vedic Institution   : {_safe(profile.qualification_place)}
Formal Vedic Training  : {_bool_to_text(profile.formal_vedic_training)}
Knows Smaardham        : {_bool_to_text(profile.knows_smaardham)}
Organizes Scientifically: {_bool_to_text(profile.organize_scientifically)}
Can Perform Rituals    : {_bool_to_text(profile.can_perform_rituals)}
Services               : {services_val}

APPROVE: {approve_url}
REJECT : {reject_url}
Dashboard: {dashboard_url}

These links expire in 7 days.
""".strip()

        # ── HTML body ─────────────────────────────────────────────────────────
        def row(label, value):
            return f"""
            <tr>
              <td style="padding:7px 12px;background:#FFF5E6;font-weight:bold;
                         color:#5a2d0c;width:38%;border:1px solid #dbc9b0;font-size:13px;">
                {label}
              </td>
              <td style="padding:7px 12px;border:1px solid #dbc9b0;
                         font-size:13px;color:#333;background:#FDFAF6;">
                {value}
              </td>
            </tr>"""

        html_body = f"""
<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="margin:0;padding:0;background:#f4f0eb;font-family:Arial,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" bgcolor="#f4f0eb">
    <tr><td align="center" style="padding:30px 10px;">

      <table width="620" cellpadding="0" cellspacing="0"
             style="background:#fff;border-radius:10px;
                    box-shadow:0 4px 20px rgba(0,0,0,0.08);overflow:hidden;">

        <!-- Header -->
        <tr>
          <td align="center"
              style="background:linear-gradient(135deg,#8B4513,#c8722a);
                     padding:28px 20px;">
            <h1 style="margin:0;color:#fff;font-size:22px;letter-spacing:1px;">
              &#127806; Karya Siddhi
            </h1>
            <p style="margin:6px 0 0;color:#ffe5cc;font-size:13px;">
              New Purohit Registration — Admin Action Required
            </p>
          </td>
        </tr>

        <!-- Body -->
        <tr>
          <td style="padding:28px 30px;">

            <p style="margin:0 0 18px;color:#444;font-size:14px;line-height:1.6;">
              A new Purohit has completed registration and is
              <strong style="color:#8B4513;">awaiting your approval</strong>.
              Please review the details below and click Approve or Reject.
            </p>

            <!-- Personal -->
            <h3 style="margin:0 0 8px;color:#8B4513;font-size:14px;
                        text-transform:uppercase;letter-spacing:1px;
                        border-bottom:2px solid #8B4513;padding-bottom:4px;">
              Personal Information
            </h3>
            <table width="100%" cellpadding="0" cellspacing="0"
                   style="border-collapse:collapse;margin-bottom:16px;">
              {row("Full Name", _safe(profile.fullname))}
              {row("Email", email_val)}
              {row("Mobile", _safe(profile.mobile))}
              {row("Location", _safe(profile.location))}
              {row("Experience", f"{_safe(profile.experience)} years")}
              {row("Languages", _safe(profile.language))}
              {row("Gothram", _safe(profile.gothram))}
              {row("Specialization", _safe(profile.specialization))}
              {row("Services Offered", services_val)}
            </table>

            <!-- Qualifications -->
            <h3 style="margin:0 0 8px;color:#8B4513;font-size:14px;
                        text-transform:uppercase;letter-spacing:1px;
                        border-bottom:2px solid #8B4513;padding-bottom:4px;">
              Qualifications &amp; Training
            </h3>
            <table width="100%" cellpadding="0" cellspacing="0"
                   style="border-collapse:collapse;margin-bottom:24px;">
              {row("Qualification", _safe(profile.qualification))}
              {row("Vedic Institution", _safe(profile.qualification_place))}
              {row("Formal Vedic Training", _bool_to_text(profile.formal_vedic_training))}
              {row("Knows Smaardham", _bool_to_text(profile.knows_smaardham))}
              {row("Organizes Scientifically", _bool_to_text(profile.organize_scientifically))}
              {row("Can Perform Rituals", _bool_to_text(profile.can_perform_rituals))}
            </table>

            <!-- Documents note -->
            <p style="margin:0 0 20px;font-size:13px;color:#666;
                       background:#fffbf5;border-left:3px solid #c8722a;
                       padding:10px 14px;border-radius:4px;">
              &#128206; <strong>Documents attached as PDF</strong> — the purohit's
              photo, certificate, and ID proof are included in the PDF attachment
              of this email.
            </p>

            <!-- Approve / Reject buttons -->
            <table width="100%" cellpadding="0" cellspacing="0">
              <tr>
                <td align="center" style="padding-bottom:14px;">
                  <a href="{approve_url}"
                     style="display:inline-block;padding:14px 42px;
                            background:linear-gradient(135deg,#2e7d32,#43a047);
                            color:#fff;text-decoration:none;border-radius:6px;
                            font-size:15px;font-weight:bold;letter-spacing:0.5px;
                            margin-right:12px;">
                    &#10003;&nbsp; APPROVE
                  </a>
                  <a href="{reject_url}"
                     style="display:inline-block;padding:14px 42px;
                            background:linear-gradient(135deg,#c62828,#e53935);
                            color:#fff;text-decoration:none;border-radius:6px;
                            font-size:15px;font-weight:bold;letter-spacing:0.5px;">
                    &#10007;&nbsp; REJECT
                  </a>
                </td>
              </tr>
            </table>

            <p style="margin:0;font-size:11px;color:#aaa;text-align:center;">
              These links expire in <strong>7 days</strong>. You can also manage
              applications from the
              <a href="{dashboard_url}" style="color:#8B4513;">Admin Dashboard</a>.
            </p>

          </td>
        </tr>

        <!-- Footer -->
        <tr>
          <td align="center"
              style="background:#f9f3ec;padding:14px;
                     border-top:1px solid #e8ddd0;
                     font-size:11px;color:#aaa;">
            Karya Siddhi &bull; Automated Notification &bull; Do not reply to this email
          </td>
        </tr>

      </table>
    </td></tr>
  </table>
</body>
</html>
"""

        # ── Compose email ─────────────────────────────────────────────────────
        subject = f"[Action Required] New Purohit Registration: {_safe(profile.fullname)}"
        msg = EmailMultiAlternatives(
            subject=subject,
            body=plain_text,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=admin_emails,
        )
        msg.attach_alternative(html_body, "text/html")

        # ── Attach PDF ────────────────────────────────────────────────────────
        try:
            from .pdf_generator import generate_purohit_registration_pdf
            pdf_bytes = generate_purohit_registration_pdf(profile)
            safe_name = _safe(profile.fullname).replace(' ', '_').lower()
            msg.attach(
                filename=f"purohit_{safe_name}_registration.pdf",
                content=pdf_bytes,
                mimetype="application/pdf",
            )
        except Exception as pdf_err:
            # Non-fatal: send email without PDF if generation fails
            import logging
            logging.getLogger(__name__).warning(f"PDF generation failed for purohit #{profile.id}: {pdf_err}")

        msg.send(fail_silently=True)

    except Exception:
        # Keep registration flow stable even if email fails.
        import logging
        logging.getLogger(__name__).exception(f"Failed to send admin notification for purohit #{profile.id}")


def notify_purohit_status_update(profile):
    """Notify the Purohit when their status changes (approved/rejected)."""
    try:
        recipient_email = profile.user.email if profile.user and profile.user.email else None
        if not recipient_email:
            return

        status = profile.status.upper()
        subject = f"Your Purohit Application has been {status} — Karya Siddhi"

        if status == 'APPROVED':
            plain = (
                f"Dear {profile.fullname},\n\n"
                "Congratulations! Your Purohit registration has been APPROVED.\n"
                "You can now log in and start receiving bookings.\n\n"
                "Regards,\nKarya Siddhi Team"
            )
            html = f"""
<body style="font-family:Arial,sans-serif;background:#f4f0eb;padding:30px;">
  <div style="max-width:520px;margin:auto;background:#fff;border-radius:10px;
               box-shadow:0 4px 16px rgba(0,0,0,.08);overflow:hidden;">
    <div style="background:linear-gradient(135deg,#2e7d32,#43a047);
                padding:24px;text-align:center;color:#fff;">
      <h2 style="margin:0;">&#10003; Application Approved!</h2>
    </div>
    <div style="padding:28px;">
      <p>Dear <strong>{profile.fullname}</strong>,</p>
      <p>Congratulations! Your Purohit registration on
         <strong>Karya Siddhi</strong> has been <strong
         style="color:#2e7d32;">APPROVED</strong>.</p>
      <p>You can now log in and start receiving booking requests from devotees.</p>
      <div style="text-align:center;margin:24px 0;">
        <a href="{_get_site_url()}/purohit/login/"
           style="background:#8B4513;color:#fff;padding:12px 32px;
                  border-radius:6px;text-decoration:none;font-weight:bold;">
          Log In to Dashboard
        </a>
      </div>
      <p style="color:#888;font-size:12px;">Regards,<br>Karya Siddhi Team</p>
    </div>
  </div>
</body>"""
        elif status == 'REJECTED':
            plain = (
                f"Dear {profile.fullname},\n\n"
                "We are sorry to inform you that your Purohit registration has been REJECTED.\n"
                "Please contact support for further details.\n\n"
                "Regards,\nKarya Siddhi Team"
            )
            html = f"""
<body style="font-family:Arial,sans-serif;background:#f4f0eb;padding:30px;">
  <div style="max-width:520px;margin:auto;background:#fff;border-radius:10px;
               box-shadow:0 4px 16px rgba(0,0,0,.08);overflow:hidden;">
    <div style="background:linear-gradient(135deg,#c62828,#e53935);
                padding:24px;text-align:center;color:#fff;">
      <h2 style="margin:0;">Application Status Update</h2>
    </div>
    <div style="padding:28px;">
      <p>Dear <strong>{profile.fullname}</strong>,</p>
      <p>We regret to inform you that your Purohit registration has been
         <strong style="color:#c62828;">REJECTED</strong>.</p>
      <p>If you believe this is an error or would like further clarification,
         please contact our support team.</p>
      <p style="color:#888;font-size:12px;">Regards,<br>Karya Siddhi Team</p>
    </div>
  </div>
</body>"""
        else:
            plain = (
                f"Dear {profile.fullname},\n\n"
                f"Your Purohit status has been updated to {status}.\n\n"
                "Regards,\nKarya Siddhi Team"
            )
            html = plain

        msg = EmailMultiAlternatives(
            subject=subject,
            body=plain,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[recipient_email],
        )
        if html != plain:
            msg.attach_alternative(html, "text/html")
        msg.send(fail_silently=True)

    except Exception:
        import logging
<<<<<<< HEAD
        logging.getLogger(__name__).exception(f"Failed to send status notification for purohit #{profile.id}")
=======
        logging.getLogger(__name__).exception(f"Failed to send status notification for purohit #{profile.id}")
>>>>>>> 8685380187d52ff19db18657235b7bf3e4101380
