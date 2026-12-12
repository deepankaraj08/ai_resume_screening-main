# AI Resume Screening Project Guide

This guide explains how to start the project and how to describe it in a presentation. Run commands from the project root, the folder containing `docker-compose.yml` and `run.ps1`.

## 1. Run the project

### Option A: Docker Compose (recommended if Docker Desktop is already running)

Prerequisites: Docker Desktop with the Docker Engine running, and network access to download the images and packages on the first build.

1. Open PowerShell in the project root.
2. Build the images and start both services:

   ```powershell
   docker compose up --build
   ```

3. Wait until both containers have started. The first build can take several minutes while Docker downloads the Python, Node.js, and Nginx base images and installs dependencies.
4. Open the frontend at [http://localhost:8080](http://localhost:8080).
5. The backend API documentation is at [http://localhost:8000/docs](http://localhost:8000/docs).
6. Stop the services with `Ctrl+C`, then run:

   ```powershell
   docker compose down
   ```

Docker Compose builds a backend image from `ml-model/` and a frontend image from `frontend/ai_resume_screening/`. Nginx in the frontend container serves the built React app and forwards `/api/` requests to the backend container.

### Option B: Run directly on Windows

Prerequisites: Python 3.11 and Node.js/npm installed and available in `PATH`.

1. Open PowerShell in the project root.
2. Windows may block the unsigned `run.ps1` script. Allow it only in the current PowerShell process, then run the script:

   ```powershell
   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
   .\run.ps1
   ```

   This process-scoped setting ends when that PowerShell window closes; it does not change the machine-wide execution policy.
3. On its first run, the script creates `ml-model/venv`, installs the backend dependencies, and runs `npm install` for the frontend. This can take a while.
4. It opens separate PowerShell windows for the backend and frontend. Keep both windows open while using the app.
5. Open the frontend at [http://localhost:5173](http://localhost:5173). The backend API documentation is at [http://localhost:8000/docs](http://localhost:8000/docs).

The local frontend uses Vite's development server and proxies `/api` requests to `http://127.0.0.1:8000`. The launcher installs packages each time it runs; package managers will reuse cached packages where possible.

### Use the application

1. Enter a job description, or choose one of the sample role presets.
2. Upload one or more PDF, DOCX, or TXT resumes.
3. Select **Analyze & Rank Resumes**.
4. Review the ranked candidate results, including the scores, suggested role, extracted experience, matching/missing skills, and bias-word flags.
5. Select **Download Excel Report** to export the results.

If startup fails, check that Docker Desktop is running for Option A, that Python and Node.js are on `PATH` for Option B, and that ports `5173`, `8000`, and `8080` are not occupied by another process. Keep the service windows open and inspect their error output.

## 2. How the project works

### Request-to-results flow

1. The React frontend collects the job description and resume files. Axios sends them to the backend as a multipart HTTP request.
2. FastAPI receives the request at `POST /analyze-files` and validates the input.
3. The file parser extracts text from PDF, DOCX, or TXT resumes. The backend cleans the text and removes duplicate resume text.
4. The TF-IDF vectorizer converts each resume/job-description pair into numeric text features. The saved XGBoost classifier produces a model score.
5. A keyword-overlap score and a skill-gap check provide additional matching signals. The pipeline combines the scores, assigns a status, calculates a suggested role and experience estimate, and checks for configured bias-related words.
6. The API returns results as JSON. React displays the dashboard and ranked results.
7. When requested, `POST /download-report` creates an Excel `.xlsx` report from the results and returns it to the browser.

### Scoring in the current implementation

The current pipeline combines the XGBoost probability and keyword-overlap score as follows:

```text
combined = 0.30 * model_score + 0.70 * keyword_score
final_score = min(combined * 1.30, 97)
```

If the skill-gap check finds no matching skills, the final score is multiplied by `0.40` and the candidate is marked Rejected. Otherwise, scores of 75 or more are Selected, scores from 50 to below 75 are Consider, and lower scores are Rejected. Results are then sorted by final score.

These are the rules currently coded in this project, not a validated hiring standard. The suggested role is based on simple keyword rules. The bias feature only flags a small configured list of words; it does not remove bias or prove that a decision is fair. Treat results as decision support and have a human review them.

## 3. Technologies and what they do

| Technology | Use in this project |
| --- | --- |
| React | Builds the browser interface and result views. |
| Vite | Runs the frontend development server and builds production frontend assets. |
| Axios | Sends requests from the frontend to the API. |
| React Dropzone | Provides resume drag-and-drop and file selection. |
| FastAPI | Implements the Python HTTP API and interactive API docs. |
| Uvicorn | Runs the FastAPI application server. |
| Python | Implements file extraction, text processing, scoring, and reporting. |
| scikit-learn TF-IDF | Converts resume and job-description text into numerical features using the saved vectorizer. |
| XGBoost | Predicts a model probability from those text features. `train.py` trains it from `ml-model/src/resume_screening_dataset.csv`. |
| PyPDF2 / python-docx | Extract text from PDF and DOCX resumes. |
| pandas / openpyxl | Assemble and write downloadable Excel reports. |
| Docker | Packages the backend and production frontend into container images. |
| Docker Compose | Builds and runs the frontend and backend containers together for local use. |
| Nginx | Serves the built frontend in its container and proxies API requests to the backend. |
| Jenkins | A CI pipeline is defined in `Jenkinsfile`: backend tests, frontend lint/build, Docker image builds, and pushes to Docker Hub. It requires a configured Jenkins agent, Docker, and a Jenkins credential named `dockerhub-creds`. |
| Kubernetes | Deployment and Service manifests are present in `k8s/` for running the containers in a Kubernetes cluster. |
| Helm | A chart in `resume-screening-chart/` packages Kubernetes resources and configuration. |
| kind | `kind-config.yaml` configures a local Kubernetes cluster for development/testing. |
| Prometheus | The backend exposes metrics at `/metrics`; monitoring manifests include a ServiceMonitor for Prometheus Operator discovery. |
| Render | `render.yaml` describes a backend web service deployment on Render. |

### Docker, Jenkins, Jira, and deployment

- **Docker is used.** The Dockerfiles create separate backend and frontend images; Compose runs them together on one machine.
- **Jenkins is configured, but it does not run just because the app starts.** The `Jenkinsfile` describes an automated test/build/publish pipeline. To use it, a Jenkins server/agent and Docker Hub credentials must be configured.
- **Jira integration is configured.** The backend can create issues from candidate results, receive Jira webhooks, and add Jenkins build status to an issue.
- **Kubernetes and Helm deployment files are included.** They are an optional deployment route and are not needed for the two local run options above.
- **Prometheus metrics integration is prepared.** It is for monitoring the backend, not for resume scoring.
- **Render configuration is included** as another possible backend hosting route.

## 4. Configure Jira

1. Copy `.env.example` to `.env` and set the Jira Cloud URL, account email, API token, and project key. The project key must allow the configured issue types (`Task` and `Story` by default).
2. Generate two long random secrets for `JIRA_WEBHOOK_SECRET` and `JIRA_INTEGRATION_SECRET`.
3. Start the app with Docker Compose, or use `run.ps1` for local development. Both load Jira settings from `.env`; credentials stay in the backend environment and are not sent to the browser.
4. In Jira, create a webhook that sends issue events to `https://your-backend.example/jira/webhooks?secret=YOUR_WEBHOOK_SECRET`. Jira Cloud webhook configuration does not support custom headers, so the URL secret is used.
5. In Jenkins, create these credentials:
   - `jira-api-url`: the public backend URL, such as `https://your-backend.example`
   - `jira-integration-secret`: the value of `JIRA_INTEGRATION_SECRET`
   - `jira-issue-key`: the Jira issue that should receive build notifications
6. Run the Jenkins pipeline. Its final stage posts build status and commit details to the configured Jira issue.

The candidate detail panel and Kanban cards each have an explicit **Create Jira Issue** action. Kanban issue descriptions include the user story, epic, story points, sprint, and board status. Once linked, moving a Kanban card requests the matching Jira workflow status transition; the card stays in its current column and shows an error if Jira cannot make that transition. Jira transition names and available issue types depend on the Jira project workflow. Use a least-privilege Jira API token and never commit `.env`.

## 5. Presentation outline

### Suggested 6-slide structure

1. **Problem and goal**: Explain the time-consuming process of comparing many resumes with a job description. Present the app as a tool to assist initial screening, not to make final hiring decisions.
2. **User workflow**: Show the UI: enter/preset a role description, upload resumes, analyze, review ranking, export Excel.
3. **Architecture**: Draw the browser (React/Vite) -> FastAPI API -> parser and scoring pipeline -> JSON results -> React dashboard. Show the separate frontend/backend Docker containers around the app for the containerized deployment.
4. **ML and scoring**: Explain that TF-IDF represents text as numeric features and XGBoost outputs a probability. Then describe the additional keyword and skill-gap rules and the current score weighting.
5. **Technology and delivery**: Group the stack as frontend, backend/ML, containers, and deployment/automation. Explain Docker Compose for local containers; Jenkins, Kubernetes/Helm, Prometheus, and Render as configured deployment/operations options.
6. **Demo, limitations, and next steps**: Demonstrate one job description and sample resumes. Discuss the heuristic role and bias checks, dataset/model evaluation, human review, privacy, and future improvements.

### Short presentation script

"This is an AI-assisted resume screening application. A recruiter provides a job description and uploads resumes. The React frontend sends those files to a FastAPI backend. The backend extracts text, cleans it, represents the text using a saved TF-IDF vectorizer, and uses an XGBoost model to estimate a match probability. The application also calculates keyword overlap and checks matching and missing skills, then combines these signals to rank candidates. The results are shown in a dashboard and can be exported to Excel. Docker and Docker Compose package and run the frontend and backend together. Jenkins, Kubernetes, Helm, and Prometheus are included for CI/CD, deployment, and monitoring workflows, but they are not required for the local demo. The scores are decision-support signals only; human review is necessary, and the current bias-word check is a basic flag rather than a fairness guarantee."

### Demo checklist

- Start the app before the presentation and verify that the UI loads.
- Prepare a short job description and a few non-sensitive sample resumes in PDF, DOCX, or TXT format.
- Demonstrate analysis, ranked results, and Excel export.
- Explain which parts are implemented now and which infrastructure files describe optional deployment workflows.
- Do not use real candidate personal data in a public demo.
