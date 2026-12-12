// CI pipeline: test -> build images -> push versioned images to Docker Hub.
// Needs the Jenkins credentials: dockerhub-creds, jira-api-url,
// jira-integration-secret, and jira-issue-key.
// This pipeline uses Windows batch and PowerShell steps.
pipeline {
    agent any

    environment {
        DOCKERHUB = credentials('dockerhub-creds')
        TAG = "v${env.BUILD_NUMBER}"
        JIRA_API_URL = credentials('jira-api-url')
        JIRA_INTEGRATION_SECRET = credentials('jira-integration-secret')
        JIRA_ISSUE_KEY = credentials('jira-issue-key')
    }

    stages {
        stage('Backend Tests') {
            steps {
                bat 'python -m venv .ci-venv'
                bat '.ci-venv\\Scripts\\python -m pip install -q -r ml-model\\requirements.txt'
                dir('ml-model') {
                    bat '..\\.ci-venv\\Scripts\\python train.py'
                    bat '..\\.ci-venv\\Scripts\\python -m pytest -v --junitxml=..\\test-results.xml'
                }
            }
            post {
                always {
                    junit allowEmptyResults: true, testResults: 'test-results.xml'
                }
            }
        }

        stage('Frontend Lint & Build') {
            steps {
                dir('frontend/ai_resume_screening') {
                    bat 'npm ci'
                    bat 'npm run lint'
                    bat 'npm run build'
                }
            }
        }

        stage('Build Docker Images') {
            steps {
                bat 'docker build -t %DOCKERHUB_USR%/resume-backend:%TAG% -t %DOCKERHUB_USR%/resume-backend:latest ml-model'
                bat 'docker build -t %DOCKERHUB_USR%/resume-frontend:%TAG% -t %DOCKERHUB_USR%/resume-frontend:latest frontend/ai_resume_screening'
            }
        }

        stage('Push to Docker Hub') {
            steps {
                bat 'echo %DOCKERHUB_PSW%| docker login -u %DOCKERHUB_USR% --password-stdin'
                bat 'docker push %DOCKERHUB_USR%/resume-backend:%TAG%'
                bat 'docker push %DOCKERHUB_USR%/resume-backend:latest'
                bat 'docker push %DOCKERHUB_USR%/resume-frontend:%TAG%'
                bat 'docker push %DOCKERHUB_USR%/resume-frontend:latest'
            }
            post { always { bat 'docker logout' } }
        }
    }

    post {
        always {
            script {
                env.BUILD_RESULT = currentBuild.currentResult ?: 'UNKNOWN'
            }
            powershell '''
                $body = @{
                    issue_key = $env:JIRA_ISSUE_KEY
                    build_number = $env:BUILD_NUMBER
                    status = $env:BUILD_RESULT
                    build_url = $env:BUILD_URL
                    commit = $env:GIT_COMMIT
                } | ConvertTo-Json

                Invoke-RestMethod `
                    -Uri "$($env:JIRA_API_URL)/jira/build-status" `
                    -Method Post `
                    -Headers @{ "X-Jira-Integration-Secret" = $env:JIRA_INTEGRATION_SECRET } `
                    -ContentType "application/json" `
                    -Body $body
            '''
        }
    }
}
