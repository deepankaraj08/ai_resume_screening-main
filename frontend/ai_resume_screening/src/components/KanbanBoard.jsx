import { useEffect, useState } from "react";
import { Plus, ChevronLeft, ChevronRight, X } from "lucide-react";
import { createKanbanJiraIssue, transitionJiraIssue } from "../services/api";

const columns = ["Backlog", "To Do", "In Progress", "Done"];
const storageKey = "resume-screener-kanban";

function readCards() {
  try {
    return JSON.parse(localStorage.getItem(storageKey)) || [];
  } catch {
    return [];
  }
}

export default function KanbanBoard() {
  const [cards, setCards] = useState(readCards);
  const [formOpen, setFormOpen] = useState(false);
  const [busyId, setBusyId] = useState(null);
  const [messages, setMessages] = useState({});
  const [form, setForm] = useState({ story: "", epic: "", points: "", sprint: "Sprint 1" });

  useEffect(() => {
    localStorage.setItem(storageKey, JSON.stringify(cards));
  }, [cards]);

  const addCard = (event) => {
    event.preventDefault();
    if (!form.story.trim()) return;
    setCards((current) => [...current, {
      id: `${Date.now()}-${Math.random()}`,
      ...form,
      story: form.story.trim(),
      epic: form.epic.trim(),
      points: form.points ? Number(form.points) : "—",
      status: "Backlog",
    }]);
    setForm({ story: "", epic: "", points: "", sprint: "Sprint 1" });
    setFormOpen(false);
  };

  const setCardMessage = (id, message) => setMessages((current) => ({ ...current, [id]: message }));

  const addToJira = async (card) => {
    setBusyId(card.id);
    setCardMessage(card.id, "Creating Jira issue…");
    try {
      const issue = await createKanbanJiraIssue(card);
      setCards((current) => current.map((item) => item.id === card.id
        ? { ...item, jiraKey: issue.issue_key, jiraUrl: issue.issue_url, jiraToken: issue.kanban_token }
        : item));
      setCardMessage(card.id, `Linked to ${issue.issue_key}`);
    } catch (error) {
      setCardMessage(card.id, error?.response?.data?.detail || "Could not create Jira issue.");
    } finally {
      setBusyId(null);
    }
  };

  const moveCard = async (card, direction) => {
    const index = columns.indexOf(card.status);
    const next = Math.max(0, Math.min(columns.length - 1, index + direction));
    const nextStatus = columns[next];
    if (next === index || busyId) return;
    setBusyId(card.id);
    setCardMessage(card.id, "");
    try {
      if (card.jiraKey) await transitionJiraIssue(card.jiraKey, nextStatus, card.jiraToken);
      setCards((current) => current.map((item) => item.id === card.id ? { ...item, status: nextStatus } : item));
    } catch (error) {
      setCardMessage(card.id, error?.response?.data?.detail || "Could not update Jira status.");
    } finally {
      setBusyId(null);
    }
  };

  return (
    <section className="kanban-section" aria-label="Sprint Kanban board">
      <div className="kanban-heading">
        <div>
          <h2 className="kanban-title">Sprint Kanban</h2>
          <p className="kanban-description">Organize user stories by epic, story points, and sprint.</p>
        </div>
        <button className="btn-secondary" type="button" onClick={() => setFormOpen((open) => !open)}>
          {formOpen ? <X size={14} /> : <Plus size={14} />}
          {formOpen ? "Close" : "Add user story"}
        </button>
      </div>

      {formOpen && <form className="kanban-form" onSubmit={addCard}>
        <label className="kanban-field kanban-story-field">User story
          <input required maxLength={180} value={form.story} onChange={(event) => setForm({ ...form, story: event.target.value })} placeholder="As a user, I want…" />
        </label>
        <label className="kanban-field">Epic
          <input maxLength={80} value={form.epic} onChange={(event) => setForm({ ...form, epic: event.target.value })} placeholder="Epic name" />
        </label>
        <label className="kanban-field">User points
          <input type="number" min="0" max="100" value={form.points} onChange={(event) => setForm({ ...form, points: event.target.value })} placeholder="e.g. 3" />
        </label>
        <label className="kanban-field">Sprint
          <input maxLength={40} value={form.sprint} onChange={(event) => setForm({ ...form, sprint: event.target.value })} placeholder="Sprint 1" />
        </label>
        <button className="btn-primary kanban-submit" type="submit">Add to backlog</button>
      </form>}

      <div className="kanban-columns">
        {columns.map((column) => {
          const columnCards = cards.filter((card) => card.status === column);
          return <section className="kanban-column" key={column} aria-label={column}>
            <div className="kanban-column-heading"><h3>{column}</h3><span>{columnCards.length}</span></div>
            <div className="kanban-card-list">
              {columnCards.map((card) => {
                const index = columns.indexOf(card.status);
                return <article className="kanban-card" key={card.id}>
                  <p className="kanban-card-story">{card.story}</p>
                  <div className="kanban-card-epic">{card.epic || "No epic"}</div>
                  <div className="kanban-card-meta"><span>{card.points} pts</span><span>{card.sprint || "No sprint"}</span></div>
                  {card.jiraKey
                    ? <a className="kanban-jira-link" href={card.jiraUrl} target="_blank" rel="noreferrer">{card.jiraKey}</a>
                    : <button className="kanban-jira-button" type="button" disabled={Boolean(busyId)} onClick={() => addToJira(card)}>{busyId === card.id ? "Working…" : "Create Jira issue"}</button>}
                  {messages[card.id] && <p className="kanban-card-message" role="status">{messages[card.id]}</p>}
                  <div className="kanban-card-actions">
                    <button type="button" aria-label={`Move ${card.story} left`} disabled={index === 0 || busyId === card.id} onClick={() => moveCard(card, -1)}><ChevronLeft size={16} /></button>
                    <button type="button" aria-label={`Move ${card.story} right`} disabled={index === columns.length - 1 || busyId === card.id} onClick={() => moveCard(card, 1)}><ChevronRight size={16} /></button>
                    <button type="button" className="kanban-delete" aria-label={`Delete ${card.story}`} disabled={busyId === card.id} onClick={() => setCards((current) => current.filter((item) => item.id !== card.id))}><X size={14} /></button>
                  </div>
                </article>;
              })}
              {columnCards.length === 0 && <p className="kanban-empty">No user stories</p>}
            </div>
          </section>;
        })}
      </div>
    </section>
  );
}
