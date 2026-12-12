import os
import hashlib
import hmac
from typing import Any

import httpx


class JiraConfigurationError(RuntimeError):
    pass


class JiraClient:
    def __init__(self) -> None:
        self.base_url = os.getenv("JIRA_BASE_URL", "").rstrip("/")
        self.email = os.getenv("JIRA_EMAIL", "")
        self.api_token = os.getenv("JIRA_API_TOKEN", "")
        self.project_key = os.getenv("JIRA_PROJECT_KEY", "")
        self.issue_type = os.getenv("JIRA_ISSUE_TYPE", "Task")
        self.success_transition = os.getenv("JIRA_SUCCESS_TRANSITION", "Done")
        self.failure_transition = os.getenv("JIRA_FAILURE_TRANSITION", "In Progress")

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url and self.email and self.api_token)

    def _client(self) -> httpx.AsyncClient:
        if not self.is_configured:
            raise JiraConfigurationError(
                "Configure JIRA_BASE_URL, JIRA_EMAIL, and JIRA_API_TOKEN."
            )

        return httpx.AsyncClient(
            base_url=self.base_url,
            auth=(self.email, self.api_token),
            headers={"Accept": "application/json", "Content-Type": "application/json"},
            timeout=15,
        )

    def kanban_issue_token(self, issue_key: str) -> str:
        if not self.api_token:
            raise JiraConfigurationError("Configure JIRA_API_TOKEN.")
        return hmac.new(
            self.api_token.encode("utf-8"),
            f"kanban:{issue_key}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def verify_kanban_issue_token(self, issue_key: str, token: str) -> bool:
        if not token:
            return False
        return hmac.compare_digest(self.kanban_issue_token(issue_key), token)

    async def create_issue(
        self, candidate: dict[str, Any], project_key: str | None = None
    ) -> dict[str, Any]:
        target_project = project_key or self.project_key
        if not target_project:
            raise JiraConfigurationError("Configure JIRA_PROJECT_KEY or provide project_key.")

        score = candidate.get("final_score", 0)
        status = candidate.get("status", "Unknown")
        role = candidate.get("suggested_role", "Candidate")
        matching_skills = candidate.get("matching_skills") or []
        missing_skills = candidate.get("missing_skills") or []
        bias_flags = (candidate.get("bias") or {}).get("flags") or []

        payload = {
            "fields": {
                "project": {"key": target_project},
                "summary": f"Resume screening: {role} - {status}",
                "description": {
                    "type": "doc",
                    "version": 1,
                    "content": [
                        {
                            "type": "paragraph",
                            "content": [
                                {
                                    "type": "text",
                                    "text": f"AI resume screening score: {score:.1f}% ({status})",
                                }
                            ],
                        },
                        {
                            "type": "paragraph",
                            "content": [
                                {
                                    "type": "text",
                                    "text": f"Matched skills: {', '.join(matching_skills) or 'None'}",
                                }
                            ],
                        },
                        {
                            "type": "paragraph",
                            "content": [
                                {
                                    "type": "text",
                                    "text": f"Missing skills: {', '.join(missing_skills) or 'None'}",
                                }
                            ],
                        },
                        {
                            "type": "paragraph",
                            "content": [
                                {
                                    "type": "text",
                                    "text": f"Bias flags: {', '.join(bias_flags) or 'None'}",
                                }
                            ],
                        },
                    ],
                },
                "issuetype": {"name": self.issue_type},
            }
        }

        async with self._client() as client:
            response = await client.post("/rest/api/3/issue", json=payload)
            response.raise_for_status()
            return response.json()

    async def create_story_issue(self, story: dict[str, Any]) -> dict[str, Any]:
        if not self.project_key:
            raise JiraConfigurationError("Configure JIRA_PROJECT_KEY.")

        title = str(story.get("story", "")).strip()
        if not title:
            raise ValueError("A user story is required.")
        details = [
            f"User story: {title}",
            f"Epic: {str(story.get('epic') or 'None').strip()}",
            f"Story points: {story.get('points') if story.get('points') is not None else 'None'}",
            f"Sprint: {str(story.get('sprint') or 'None').strip()}",
            f"Kanban status: {str(story.get('status') or 'Backlog').strip()}",
        ]
        payload = {
            "fields": {
                "project": {"key": self.project_key},
                "summary": title[:250],
                "description": {
                    "type": "doc",
                    "version": 1,
                    "content": [
                        {
                            "type": "paragraph",
                            "content": [{"type": "text", "text": line}],
                        }
                        for line in details
                    ],
                },
                "issuetype": {"name": os.getenv("JIRA_STORY_ISSUE_TYPE", "Story")},
            }
        }

        async with self._client() as client:
            response = await client.post("/rest/api/3/issue", json=payload)
            response.raise_for_status()
            return response.json()

    async def transition_issue(self, issue_key: str, target_status: str) -> None:
        async with self._client() as client:
            response = await client.get(f"/rest/api/3/issue/{issue_key}/transitions")
            response.raise_for_status()
            transitions = response.json().get("transitions", [])
            target = target_status.strip().lower()
            match = next(
                (
                    transition
                    for transition in transitions
                    if (transition.get("to") or {}).get("name", "").lower() == target
                ),
                None,
            )
            if not match:
                raise ValueError(f"No Jira workflow transition leads to {target_status}.")
            response = await client.post(
                f"/rest/api/3/issue/{issue_key}/transitions",
                json={"transition": {"id": match["id"]}},
            )
            response.raise_for_status()

    async def add_build_comment(
        self,
        issue_key: str,
        build_number: str,
        status: str,
        build_url: str | None = None,
        commit: str | None = None,
    ) -> dict[str, Any]:
        details = [
            f"Jenkins build #{build_number}: {status}",
            f"Commit: {commit}" if commit else None,
            f"Build: {build_url}" if build_url else None,
        ]
        comment = "\n".join(item for item in details if item)

        async with self._client() as client:
            response = await client.post(
                f"/rest/api/3/issue/{issue_key}/comment",
                json={
                    "body": {
                        "type": "doc",
                        "version": 1,
                        "content": [
                            {
                                "type": "paragraph",
                                "content": [{"type": "text", "text": comment}],
                            }
                        ],
                    }
                },
            )
            response.raise_for_status()

            transition = None
            if status.upper() in {"SUCCESS", "FAILURE"}:
                transition = (
                    self.success_transition
                    if status.upper() == "SUCCESS"
                    else self.failure_transition
                )
                transitions = await client.get(
                    f"/rest/api/3/issue/{issue_key}/transitions"
                )
                transitions.raise_for_status()
                matching_transition = next(
                    (
                        item
                        for item in transitions.json().get("transitions", [])
                        if item.get("name", "").lower() == transition.lower()
                    ),
                    None,
                )
                if matching_transition:
                    transition_response = await client.post(
                        f"/rest/api/3/issue/{issue_key}/transitions",
                        json={"transition": {"id": matching_transition["id"]}},
                    )
                    transition_response.raise_for_status()

            return {"issue_key": issue_key, "status": status, "transition": transition}
