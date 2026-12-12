"""
app.py
------
Main Flask application for the AI Resume Analyser web app.
Serves the frontend static files, handles PDF resume uploads securely,
connects the PDF parser with the Gemini AI analyser, and exports PDF reports.
"""

import io
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import List

from flask import Flask, jsonify, request, send_file, send_from_directory
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from werkzeug.utils import secure_filename

from ai_analyser import (
    AIAnalysisError,
    analyse_resume,
    is_api_key_configured,
    validate_analysis_result,
)
from resume_parser import MAX_FILE_SIZE_BYTES, PDFValidationError, extract_text_from_pdf

# Resolve key project directories
BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
UPLOAD_DIR = PROJECT_ROOT / "uploads"

# Ensure the temporary uploads directory exists
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__, static_folder=str(FRONTEND_DIR), static_url_path="")
app.config["MAX_CONTENT_LENGTH"] = MAX_FILE_SIZE_BYTES


def _is_pdf_filename(filename: str) -> bool:
    """Verify the uploaded filename ends with .pdf."""
    return "." in filename and filename.rsplit(".", 1)[1].lower() == "pdf"


def _escape_html(text: str) -> str:
    """Escape XML/HTML special characters for safe ReportLab Paragraph rendering."""
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _build_pdf_report(analysis: dict, source_filename: str) -> io.BytesIO:
    """
    Generate a clean, formatted PDF report from the validated analysis JSON
    in memory so no sensitive resume data is persisted on disk.
    """
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=0.65 * inch,
        leftMargin=0.65 * inch,
        topMargin=0.65 * inch,
        bottomMargin=0.65 * inch,
        title="AI Resume Analysis Report",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Heading1"],
        fontSize=20,
        textColor=colors.HexColor("#4C1D95"),
        spaceAfter=6,
    )
    subtitle_style = ParagraphStyle(
        "ReportSubtitle",
        parent=styles["Normal"],
        fontSize=9.5,
        textColor=colors.HexColor("#6B7280"),
        spaceAfter=14,
    )
    section_style = ParagraphStyle(
        "SectionHeader",
        parent=styles["Heading2"],
        fontSize=12.5,
        textColor=colors.HexColor("#4F46E5"),
        spaceBefore=12,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "BodyText",
        parent=styles["Normal"],
        fontSize=10,
        leading=14,
        textColor=colors.HexColor("#1F2937"),
        spaceAfter=6,
    )
    disclaimer_style = ParagraphStyle(
        "Disclaimer",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#5B21B6"),
        backColor=colors.HexColor("#F5F3FF"),
        borderPadding=8,
        spaceAfter=12,
    )

    story: List = []
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    story.append(Paragraph("ResumeAI — Analysis Report", title_style))
    story.append(
        Paragraph(
            f"Generated: {_escape_html(generated_at)} | File: {_escape_html(source_filename)}",
            subtitle_style,
        )
    )
    story.append(
        Paragraph(
            "<b>Note:</b> The ATS and Job Match scores below are AI-estimated compatibility "
            "metrics for guidance only. They do not represent an actual employer's ATS decision.",
            disclaimer_style,
        )
    )

    # Personal Info & Scores Summary Table
    info_data = [
        ["Candidate Name", _escape_html(analysis["candidate_name"])],
        ["Email", _escape_html(analysis["email"])],
        ["Phone", _escape_html(analysis["phone"])],
        ["Estimated ATS Score", f"{analysis['ats_score']} / 100"],
        ["Estimated Job Match", f"{analysis['job_match_percentage']}%"],
    ]
    info_table = Table(info_data, colWidths=[2.1 * inch, 4.9 * inch])
    info_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F3EFFF")),
                ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#4C1D95")),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#DDD6FE")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(info_table)
    story.append(Spacer(1, 10))

    def add_paragraph_section(heading: str, content: str) -> None:
        story.append(Paragraph(_escape_html(heading), section_style))
        story.append(Paragraph(_escape_html(content or "Not available."), body_style))

    def add_list_section(heading: str, items: List[str]) -> None:
        story.append(Paragraph(_escape_html(heading), section_style))
        if not items:
            story.append(Paragraph("None identified.", body_style))
            return
        for item in items:
            story.append(Paragraph(f"&bull; {_escape_html(item)}", body_style))

    def add_inline_list_section(heading: str, items: List[str]) -> None:
        story.append(Paragraph(_escape_html(heading), section_style))
        text = ", ".join(_escape_html(item) for item in items) if items else "None identified."
        story.append(Paragraph(text, body_style))

    add_paragraph_section("ATS Compatibility Evaluation", analysis["ats_evaluation"])
    add_paragraph_section("Professional Summary", analysis["summary"])
    add_paragraph_section("Relevant Experience", analysis["relevant_experience"])

    add_inline_list_section("Technical Skills", analysis["technical_skills"])
    add_inline_list_section("Soft Skills", analysis["soft_skills"])
    add_inline_list_section("Matching Skills", analysis["matching_skills"])
    add_inline_list_section("Missing Skills", analysis["missing_skills"])
    add_inline_list_section("Matching Keywords", analysis["matching_keywords"])
    add_inline_list_section("Missing Keywords", analysis["missing_keywords"])

    add_list_section("Strengths", analysis["strengths"])
    add_list_section("Weaknesses", analysis["weaknesses"])
    add_list_section("AI Recommendations", analysis["recommendations"])

    doc.build(story)
    buffer.seek(0)
    return buffer


@app.route("/")
def serve_index():
    """Serve the single-page frontend application."""
    return send_from_directory(str(FRONTEND_DIR), "index.html")


@app.route("/api/health", methods=["GET"])
def health_check():
    """Health check endpoint so the frontend can verify server and API key status."""
    return jsonify(
        {
            "status": "ok",
            "api_key_configured": is_api_key_configured(),
        }
    )


@app.route("/api/analyse", methods=["POST"])
def analyse_uploaded_resume():
    """
    Accept a PDF resume file and a job description, extract the PDF text,
    run the Gemini AI analysis, delete the temporary file, and return JSON.
    """
    if "resume" not in request.files:
        return jsonify({"success": False, "error": "Please upload a PDF resume file."}), 400

    uploaded_file = request.files["resume"]
    job_description = request.form.get("job_description", "").strip()

    if not uploaded_file or not uploaded_file.filename:
        return jsonify({"success": False, "error": "No PDF file was selected."}), 400

    safe_original_name = secure_filename(uploaded_file.filename) or "resume.pdf"
    if not _is_pdf_filename(safe_original_name):
        return jsonify(
            {"success": False, "error": "Only PDF (.pdf) files are accepted."}
        ), 400

    if len(job_description) < 20:
        return jsonify(
            {
                "success": False,
                "error": "Please enter a job description (at least 20 characters) for accurate matching.",
            }
        ), 400

    # Save temporarily using a random UUID filename to prevent path collisions
    temp_filename = f"{uuid.uuid4().hex}.pdf"
    temp_path = UPLOAD_DIR / temp_filename

    try:
        uploaded_file.save(str(temp_path))

        # 1. Extract and validate resume text from the PDF
        resume_text = extract_text_from_pdf(str(temp_path))

        # 2. Run Gemini AI analysis and validate structured JSON output
        analysis_result = analyse_resume(resume_text, job_description)

        return jsonify(
            {
                "success": True,
                "filename": safe_original_name,
                "analysis": analysis_result,
            }
        )

    except PDFValidationError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400

    except AIAnalysisError as exc:
        return jsonify({"success": False, "error": str(exc)}), 502

    except Exception:
        return jsonify(
            {
                "success": False,
                "error": "An unexpected server error occurred while analysing your resume.",
            }
        ), 500

    finally:
        # Security requirement: always delete temporary uploaded files after processing
        try:
            if temp_path.exists():
                os.remove(temp_path)
        except OSError:
            pass


@app.route("/api/download-report", methods=["POST"])
def download_pdf_report():
    """Generate and return a downloadable PDF report from the displayed analysis."""
    payload = request.get_json(silent=True) or {}
    raw_analysis = payload.get("analysis")
    source_filename = str(payload.get("filename", "resume.pdf"))[:120]

    if not raw_analysis:
        return jsonify({"success": False, "error": "No analysis data provided."}), 400

    try:
        validated = validate_analysis_result(raw_analysis)
        pdf_buffer = _build_pdf_report(validated, source_filename)
        return send_file(
            pdf_buffer,
            mimetype="application/pdf",
            as_attachment=True,
            download_name="AI_Resume_Analysis_Report.pdf",
        )
    except AIAnalysisError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400
    except Exception:
        return jsonify(
            {"success": False, "error": "Could not generate the PDF report."}
        ), 500


@app.errorhandler(413)
def handle_file_too_large(_error):
    """Return a clean JSON response when an uploaded file exceeds MAX_CONTENT_LENGTH."""
    max_mb = MAX_FILE_SIZE_BYTES // (1024 * 1024)
    return jsonify(
        {
            "success": False,
            "error": f"File is too large. Maximum allowed size is {max_mb} MB.",
        }
    ), 413


if __name__ == "__main__":
    # Bind to localhost port 5000 for local development
    debug_mode = os.getenv("FLASK_DEBUG", "false").lower() == "true"
    app.run(host="127.0.0.1", port=5000, debug=debug_mode)
from dotenv import load_dotenv
import os

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")