import axios from "axios";

export const API_BASE = import.meta.env.VITE_API_URL
  ? import.meta.env.VITE_API_URL.replace(/\/$/, "")
  : "/api";

export const analyzeFiles = async (formData) => {
  const res = await axios.post(`${API_BASE}/analyze-files`, formData, {
    headers: {
      "Content-Type": "multipart/form-data",
    },
  });
  return res.data;
};

export const downloadReport = async (results) => {
  const res = await axios.post(`${API_BASE}/download-report`, results, {
    headers: {
      "Content-Type": "application/json",
    },
    responseType: "blob",
  });
  return res.data;
};

export const createJiraIssue = async (candidate) => {
  const res = await axios.post(`${API_BASE}/jira/issues`, {
    candidate,
  });
  return res.data;
};

export const createKanbanJiraIssue = async (story) => {
  const res = await axios.post(`${API_BASE}/jira/kanban-issues`, story);
  return res.data;
};

export const transitionJiraIssue = async (issueKey, status, kanbanToken) => {
  const res = await axios.post(`${API_BASE}/jira/issues/${encodeURIComponent(issueKey)}/transition`, { status, kanban_token: kanbanToken });
  return res.data;
};
