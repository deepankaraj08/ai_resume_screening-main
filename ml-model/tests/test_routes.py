from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_home_endpoint_returns_running_message():
    response = client.get("/")
    assert response.status_code == 200
    assert response.json() == {"message": "ML service running"}


def test_docs_endpoint_is_reachable():
    response = client.get("/docs")
    assert response.status_code == 200


def test_metrics_endpoint_is_reachable():
    response = client.get("/metrics")
    assert response.status_code == 200
    # Prometheus metrics are plain text, not JSON
    assert "http_requests_total" in response.text or "python_info" in response.text


def test_analyze_files_returns_error_when_no_job_description_given():
    # Send a resume file but deliberately omit BOTH job_description_text and job_description_file
    files = {"resumes": ("resume.txt", b"Some resume content", "text/plain")}
    response = client.post("/analyze-files", files=files)
    assert response.status_code == 200
    body = response.json()
    assert "error" in body


JD = {"job_description_text": "Python developer"}


def _analyze(filename, content):
    return client.post("/analyze-files", files={"resumes": (filename, content)}, data=JD)


def test_empty_resume_file_returns_400():
    response = _analyze("resume.pdf", b"")
    assert response.status_code == 400
    assert "empty" in response.json()["detail"]


def test_unsupported_resume_format_returns_400():
    response = _analyze("photo.png", b"\x89PNG fake image bytes")
    assert response.status_code == 400
    assert "unsupported format" in response.json()["detail"]


def test_corrupt_pdf_returns_400():
    response = _analyze("resume.pdf", b"this is not really a pdf")
    assert response.status_code == 400
    assert "could not be read" in response.json()["detail"]


def test_non_utf8_txt_returns_400():
    response = _analyze("resume.txt", b"\xff\xfe\xfa bad bytes")
    assert response.status_code == 400
    assert "not UTF-8" in response.json()["detail"]


def test_whitespace_only_resume_returns_400():
    response = _analyze("resume.txt", b"   \n\t  ")
    assert response.status_code == 400
    assert "no readable text" in response.json()["detail"]


def test_valid_txt_resume_is_scored():
    response = _analyze("resume.txt", b"Python developer with 3 years of experience in SQL")
    assert response.status_code == 200
    assert response.json()["results"][0]["final_score"] > 0


def test_create_jira_issue_returns_issue_url(monkeypatch):
    async def fake_create_issue(candidate, project_key=None):
        assert candidate["status"] == "Selected"
        assert project_key is None
        return {"key": "RES-42"}

    monkeypatch.setattr("app.api.routes.jira_client.create_issue", fake_create_issue)
    monkeypatch.setattr(
        "app.api.routes.jira_client.base_url", "https://example.atlassian.net"
    )

    response = client.post(
        "/jira/issues",
        json={"candidate": {"status": "Selected"}},
    )

    assert response.status_code == 200
    assert response.json() == {
        "issue_key": "RES-42",
        "issue_url": "https://example.atlassian.net/browse/RES-42",
    }


def test_jira_webhook_requires_configured_secret(monkeypatch):
    monkeypatch.setenv("JIRA_WEBHOOK_SECRET", "webhook-secret")

    response = client.post(
        "/jira/webhooks",
        headers={"X-Jira-Webhook-Secret": "wrong"},
        json={"webhookEvent": "jira:issue_updated", "issue": {"key": "RES-42"}},
    )

    assert response.status_code == 401


def test_jira_webhook_returns_event_summary(monkeypatch):
    monkeypatch.setenv("JIRA_WEBHOOK_SECRET", "webhook-secret")

    response = client.post(
        "/jira/webhooks",
        headers={"X-Jira-Webhook-Secret": "webhook-secret"},
        json={"webhookEvent": "jira:issue_updated", "issue": {"key": "RES-42"}},
    )

    assert response.status_code == 200
    assert response.json() == {
        "received": True,
        "event": "jira:issue_updated",
        "issue_key": "RES-42",
    }


def test_jira_webhook_accepts_url_secret(monkeypatch):
    monkeypatch.setenv("JIRA_WEBHOOK_SECRET", "webhook-secret")

    response = client.post(
        "/jira/webhooks?secret=webhook-secret",
        json={"webhookEvent": "jira:issue_updated", "issue": {"key": "RES-42"}},
    )

    assert response.status_code == 200


def test_build_status_updates_jira(monkeypatch):
    async def fake_add_build_comment(issue_key, build_number, status, build_url, commit):
        assert issue_key == "RES-42"
        assert build_number == "15"
        assert status == "SUCCESS"
        assert build_url == "https://jenkins.example/job/15"
        assert commit == "abc123"
        return {"issue_key": issue_key, "status": status, "transition": "Done"}

    monkeypatch.setenv("JIRA_INTEGRATION_SECRET", "integration-secret")
    monkeypatch.setattr(
        "app.api.routes.jira_client.add_build_comment", fake_add_build_comment
    )

    response = client.post(
        "/jira/build-status",
        headers={"X-Jira-Integration-Secret": "integration-secret"},
        json={
            "issue_key": "RES-42",
            "build_number": "15",
            "status": "SUCCESS",
            "build_url": "https://jenkins.example/job/15",
            "commit": "abc123",
        },
    )

    assert response.status_code == 200
    assert response.json()["transition"] == "Done"
