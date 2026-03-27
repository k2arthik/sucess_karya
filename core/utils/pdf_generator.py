"""
Generates a PDF summary of a Purohit's registration details
including their uploaded documents (photo, certificate, ID proof).
"""
import io
import os

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    HRFlowable, Image as RLImage
)
from reportlab.lib.enums import TA_CENTER, TA_LEFT


def _safe_field(value, default="N/A"):
    """Return a string-safe representation of a field."""
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, list):
        return ", ".join(str(v) for v in value) if value else default
    return str(value)


def generate_purohit_registration_pdf(profile) -> bytes:
    """
    Generate a PDF for a PriestProfile registration.
    Returns PDF content as bytes.
    """
    buffer = io.BytesIO()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=20 * mm,
        leftMargin=20 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
    )

    styles = getSampleStyleSheet()
    story = []

    # ── Title ────────────────────────────────────────────────────────────────
    title_style = ParagraphStyle(
        'Title',
        parent=styles['Title'],
        fontSize=18,
        textColor=colors.HexColor('#8B4513'),
        alignment=TA_CENTER,
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        'Subtitle',
        parent=styles['Normal'],
        fontSize=10,
        textColor=colors.grey,
        alignment=TA_CENTER,
        spaceAfter=2,
    )
    section_style = ParagraphStyle(
        'Section',
        parent=styles['Normal'],
        fontSize=11,
        textColor=colors.HexColor('#5a2d0c'),
        fontName='Helvetica-Bold',
        spaceBefore=10,
        spaceAfter=4,
    )

    story.append(Paragraph("Karya Siddhi — Purohit Registration", title_style))
    story.append(Paragraph(f"Application Reference: #{profile.id}", subtitle_style))
    story.append(Paragraph(
        f"Registered on: {profile.created_at.strftime('%d %B %Y, %I:%M %p') if profile.created_at else 'N/A'}",
        subtitle_style
    ))
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor('#8B4513'), spaceAfter=8))

    # ── Personal Details ──────────────────────────────────────────────────────
    story.append(Paragraph("Personal Information", section_style))

    email_val = "N/A"
    if profile.user and profile.user.email:
        email_val = profile.user.email

    personal_data = [
        ["Full Name", _safe_field(profile.fullname)],
        ["Email", email_val],
        ["Mobile", _safe_field(profile.mobile)],
        ["Location", _safe_field(profile.location)],
        ["Experience", f"{_safe_field(profile.experience)} years"],
        ["Languages", _safe_field(profile.language)],
        ["Gothram", _safe_field(profile.gothram)],
        ["Specialization", _safe_field(profile.specialization)],
        ["Application Status", _safe_field(profile.status)],
    ]

    table = Table(personal_data, colWidths=[55 * mm, 115 * mm])
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#FFF5E6')),
        ('TEXTCOLOR', (0, 0), (0, -1), colors.HexColor('#5a2d0c')),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#dbc9b0')),
        ('ROWBACKGROUNDS', (0, 0), (-1, -1), [colors.white, colors.HexColor('#FDFAF6')]),
        ('PADDING', (0, 0), (-1, -1), 5),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    story.append(table)
    story.append(Spacer(1, 6))

    # ── Qualifications ────────────────────────────────────────────────────────
    story.append(Paragraph("Qualifications & Training", section_style))

    qual_data = [
        ["Qualification", _safe_field(profile.qualification)],
        ["Vedic Institution", _safe_field(profile.qualification_place)],
        ["Formal Vedic Training", _safe_field(profile.formal_vedic_training)],
        ["Knows Smaardham", _safe_field(profile.knows_smaardham)],
        ["Organizes Scientifically", _safe_field(profile.organize_scientifically)],
        ["Can Perform Rituals", _safe_field(profile.can_perform_rituals)],
    ]
    services_val = _safe_field(profile.services) if hasattr(profile, 'services') else "N/A"
    qual_data.append(["Services Offered", services_val])

    table2 = Table(qual_data, colWidths=[55 * mm, 115 * mm])
    table2.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#FFF5E6')),
        ('TEXTCOLOR', (0, 0), (0, -1), colors.HexColor('#5a2d0c')),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#dbc9b0')),
        ('ROWBACKGROUNDS', (0, 0), (-1, -1), [colors.white, colors.HexColor('#FDFAF6')]),
        ('PADDING', (0, 0), (-1, -1), 5),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    story.append(table2)
    story.append(Spacer(1, 8))

    # ── Documents Section ─────────────────────────────────────────────────────
    story.append(Paragraph("Uploaded Documents", section_style))
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor('#dbc9b0'), spaceAfter=6))

    docs = [
        ("Profile Photo", profile.photo),
        ("Certificate", profile.certificate),
        ("ID Proof", profile.id_proof),
    ]

    for label, field in docs:
        if not field or not field.name:
            story.append(Paragraph(f"<b>{label}:</b> Not uploaded", styles['Normal']))
            story.append(Spacer(1, 3))
            continue

        file_path = field.path if hasattr(field, 'path') else None
        if not file_path or not os.path.exists(file_path):
            story.append(Paragraph(f"<b>{label}:</b> File not found on disk", styles['Normal']))
            story.append(Spacer(1, 3))
            continue

        ext = os.path.splitext(file_path)[1].lower()
        story.append(Paragraph(f"<b>{label}:</b>", styles['Normal']))
        story.append(Spacer(1, 2))

        if ext in ('.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp'):
            try:
                img = RLImage(file_path, width=80 * mm, height=60 * mm, kind='proportional')
                story.append(img)
            except Exception:
                story.append(Paragraph(f"  [Image could not be embedded — {os.path.basename(file_path)}]", styles['Normal']))
        else:
            # Non-image (PDF, doc, etc.) — just note the filename
            story.append(Paragraph(f"  Attachment: {os.path.basename(file_path)} (see email attachment)", styles['Normal']))

        story.append(Spacer(1, 6))

    # ── Footer ────────────────────────────────────────────────────────────────
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor('#8B4513'), spaceBefore=10, spaceAfter=4))
    footer_style = ParagraphStyle('Footer', parent=styles['Normal'], fontSize=8, textColor=colors.grey, alignment=TA_CENTER)
    story.append(Paragraph("This document is auto-generated by Karya Siddhi. Please review and take action via the approval links in the email.", footer_style))

    doc.build(story)
    buffer.seek(0)
<<<<<<< HEAD
    return buffer.read()
=======
    return buffer.read()
>>>>>>> 8685380187d52ff19db18657235b7bf3e4101380
