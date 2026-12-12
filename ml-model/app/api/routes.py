from fastapi import APIRouter, UploadFile, File, Form, Body, HTTPException, Header, Request, Query
from fastapi.responses import FileResponse
from typing import List, Optional
import joblib
import time
import os
import secrets
import logging

from app.services.file_parser import extract_text
from app.core.pipeline import process_resumes
from app.services.report import generate_excel_report
from app.services.jira import JiraClient, JiraConfigurationError

router = APIRouter()
jira_client = JiraClient()
logger = logging.getLogger(__name__)

# Load model once
model = joblib.load("models/model.pkl")
vectorizer = joblib.load("models/vectorizer.pkl")


# ==============================
# 📥 DOWNLOAD REPORT API
# ==============================
@router.post("/download-report")
async def download_report(results: List[dict] = Body(...)):
    """
    Generate and download Excel report from frontend results
    """

    # ✅ Generate unique filename
    filename = f"report_{int(time.time())}.xlsx"

    file_path = generate_excel_report(results, filename)

    return FileResponse(
        path=file_path,
        filename=filename,  # dynamic name
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


# ==============================
# 🚀 ANALYZE FILES API
# ==============================
@router.post("/analyze-files")
async def analyze_files(
    resumes: List[UploadFile] = File(...),
    job_description_text: Optional[str] = Form(None),
    job_description_file: Optional[UploadFile] = File(None)
):
    """
    Analyze resumes against job description
    """

    # 🔹 Get Job Description
    if job_description_file is not None:
        jd_content = await job_description_file.read()
        try:
            jd_text = jd_content.decode("utf-8")
        except UnicodeDecodeError:
            raise HTTPException(400, "Job description file must be UTF-8 plain text")

    elif job_description_text is not None:
        jd_text = job_description_text

    else:
        return {"error": "Provide either job_description_text or job_description_file"}

    # 🔹 Extract resume texts
    resume_texts = []

    for file in resumes:
        content = await file.read()
        if not content:
            raise HTTPException(400, f"{file.filename} is empty")
        try:
            text = extract_text(file.filename, content)
        except UnicodeDecodeError:  # subclass of ValueError, so must come first
            raise HTTPException(400, f"{file.filename} is not UTF-8 text")
        except ValueError:
            raise HTTPException(400, f"{file.filename}: unsupported format (use .pdf, .docx or .txt)")
        except Exception:
            # corrupt PDF/DOCX
            raise HTTPException(400, f"{file.filename} could not be read (file may be corrupt)")
        if not text.strip():
            raise HTTPException(400, f"{file.filename} contains no readable text")
        resume_texts.append(text)

    # 🔹 Process resumes
    results = process_resumes(resume_texts, jd_text, model, vectorizer)

    # 🔹 Return results
    return {
        "results": results
    }


@router.post("/jira/issues")
async def create_jira_issue(
    candidate: dict = Body(...),
    project_key: Optional[str] = Body(None),
):
    try:
        issue = await jira_client.create_issue(candidate, project_key)
    except JiraConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Jira issue creation failed")
        raise HTTPException(status_code=502, detail="Jira issue creation failed") from exc

    return {
        "issue_key": issue.get("key"),
        "issue_url": f"{jira_client.base_url}/browse/{issue.get('key')}",
    }


@router.post("/jira/kanban-issues")
async def create_jira_kanban_issue(story: dict = Body(...)):
    try:
        issue = await jira_client.create_story_issue(story)
    except JiraConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Jira Kanban issue creation failed")
        raise HTTPException(status_code=502, detail="Jira issue creation failed") from exc

    issue_key = issue.get("key")
    return {
        "issue_key": issue_key,
        "issue_url": f"{jira_client.base_url}/browse/{issue_key}",
        "kanban_token": jira_client.kanban_issue_token(issue_key),
    }


@router.post("/jira/issues/{issue_key}/transition")
async def transition_jira_issue(
    issue_key: str,
    status: str = Body(..., embed=True),
    kanban_token: str = Body(..., embed=True),
):
    if status not in {"Backlog", "To Do", "In Progress", "Done"}:
        raise HTTPException(status_code=400, detail="Unsupported Kanban status")
    try:
        if not jira_client.verify_kanban_issue_token(issue_key, kanban_token):
            raise HTTPException(status_code=401, detail="Invalid Kanban issue token")
    except JiraConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    try:
        await jira_client.transition_issue(issue_key, status)
    except JiraConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Jira issue transition failed")
        raise HTTPException(status_code=502, detail="Jira status update failed") from exc
    return {"issue_key": issue_key, "status": status}


@router.post("/jira/webhooks")
async def receive_jira_webhook(
    request: Request,
    x_jira_webhook_secret: Optional[str] = Header(None),
    secret: Optional[str] = Query(None),
):
    configured_secret = os.getenv("JIRA_WEBHOOK_SECRET", "")
    if not configured_secret:
        raise HTTPException(status_code=503, detail="JIRA_WEBHOOK_SECRET is not configured")
    supplied_secret = x_jira_webhook_secret or secret or ""
    if not secrets.compare_digest(supplied_secret, configured_secret):
        raise HTTPException(status_code=401, detail="Invalid Jira webhook secret")

    payload = await request.json()
    issue = payload.get("issue") or {}
    return {
        "received": True,
        "event": payload.get("webhookEvent"),
        "issue_key": issue.get("key"),
    }


@router.post("/jira/build-status")
async def report_build_status(
    issue_key: str = Body(..., embed=True),
    build_number: str = Body(..., embed=True),
    status: str = Body(..., embed=True),
    build_url: Optional[str] = Body(None, embed=True),
    commit: Optional[str] = Body(None, embed=True),
    x_jira_integration_secret: Optional[str] = Header(None),
):
    configured_secret = os.getenv("JIRA_INTEGRATION_SECRET", "")
    if not configured_secret:
        raise HTTPException(status_code=503, detail="JIRA_INTEGRATION_SECRET is not configured")
    if not secrets.compare_digest(x_jira_integration_secret or "", configured_secret):
        raise HTTPException(status_code=401, detail="Invalid Jira integration secret")

    if status.upper() not in {"SUCCESS", "FAILURE", "UNSTABLE", "ABORTED"}:
        raise HTTPException(status_code=400, detail="Unsupported build status")

    try:
        return await jira_client.add_build_comment(
            issue_key, build_number, status, build_url, commit
        )
    except JiraConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Jira build status update failed")
        raise HTTPException(status_code=502, detail="Jira build update failed") from exc
