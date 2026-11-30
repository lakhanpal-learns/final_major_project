"use client";

import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";

type Prediction = {
  transaction_id: string;
  fraud_probability: number;
  decision_threshold: number;
  predicted_is_fraud: boolean;
  model_version: string;
  transaction: { amount: string; currency: string; channel: string; transaction_type: string };
  sender: { customer_name: string };
  receiver: { customer_name: string };
};
type PredictionPage = { total: number; items: Prediction[] };
type HistoryItem = { history_id: string; action: string; status: string; assigned_to: string | null; note: string | null; created_at_utc: string };
type Investigation = {
  investigation_id: string; transaction_id: string; status: "OPEN" | "UNDER_REVIEW" | "CLOSED";
  assigned_to: string | null; created_at_utc: string; updated_at_utc: string; closed_at_utc: string | null;
  prediction: { model_version: string; fraud_probability: number; decision_threshold: number; predicted_is_fraud: boolean } | null;
  history: HistoryItem[];
};
type InvestigationPage = { total: number; items: Investigation[] };

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");
const PAGE_SIZE = 20;

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(API_BASE + path, { cache: "no-store", ...init, headers: { "Content-Type": "application/json", ...(init?.headers || {}) } });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || path + " returned HTTP " + response.status);
  }
  return response.json() as Promise<T>;
}
function pct(value: number | null | undefined) { return value == null ? "—" : (value * 100).toFixed(1) + "%"; }
function dateText(value: string | null | undefined) { if (!value) return "—"; const date = new Date(value); return Number.isNaN(date.getTime()) ? value : date.toLocaleString(); }

export default function InvestigationWorkspace({ initialTransactionId }: { initialTransactionId?: string | null }) {
  const [items, setItems] = useState<Investigation[]>([]);
  const [total, setTotal] = useState(0);
  const [filter, setFilter] = useState("ALL");
  const [page, setPage] = useState(0);
  const [flagged, setFlagged] = useState<Prediction[]>([]);
  const [selected, setSelected] = useState<Investigation | null>(null);
  const [predictionDetail, setPredictionDetail] = useState<Prediction | null>(null);
  const [assignee, setAssignee] = useState("");
  const [note, setNote] = useState("");
  const [openTransaction, setOpenTransaction] = useState("");
  const [openAssignee, setOpenAssignee] = useState("");
  const [openNote, setOpenNote] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(page * PAGE_SIZE) });
      if (filter !== "ALL") params.set("status", filter);
      const [casePage, predictions] = await Promise.all([
        requestJson<InvestigationPage>("/fraud/investigations?" + params.toString()),
        requestJson<PredictionPage>("/fraud/predictions?predicted_is_fraud=true&limit=100")
      ]);
      setItems(casePage.items); setTotal(casePage.total); setFlagged(predictions.items);
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setLoading(false); }
  }, [filter, page]);

  useEffect(() => { void refresh(); }, [refresh]);

  const selectCase = async (item: Investigation) => {
    setSelected(item); setAssignee(item.assigned_to || ""); setNote(""); setPredictionDetail(null); setError("");
    try {
      const detail = await requestJson<Investigation>("/fraud/investigations/" + encodeURIComponent(item.investigation_id));
      setSelected(detail);
      const prediction = await requestJson<Prediction>("/fraud/predictions/" + encodeURIComponent(item.transaction_id));
      setPredictionDetail(prediction);
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
  };

  useEffect(() => {
    if (!initialTransactionId || loading) return;
    let cancelled = false;
    const resolveReviewedTransaction = async () => {
      try {
        const allCases = await requestJson<InvestigationPage>("/fraud/investigations?limit=100&offset=0");
        if (cancelled) return;
        const existing = allCases.items.find((item) => item.transaction_id === initialTransactionId);
        if (existing) void selectCase(existing);
        else if (flagged.some((item) => item.transaction_id === initialTransactionId)) setOpenTransaction(initialTransactionId);
      } catch (reason) {
        if (!cancelled) setError(reason instanceof Error ? reason.message : String(reason));
      }
    };
    void resolveReviewedTransaction();
    return () => { cancelled = true; };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialTransactionId, loading, flagged]);

  const openCase = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault(); if (!openTransaction) return;
    setSaving(true); setError(""); setMessage("");
    try {
      const created = await requestJson<Investigation>("/fraud/investigations", { method: "POST", body: JSON.stringify({ transaction_id: openTransaction, assigned_to: openAssignee.trim() || null, note: openNote.trim() || null }) });
      setMessage("Investigation opened for " + created.transaction_id + ".");
      setOpenTransaction(""); setOpenAssignee(""); setOpenNote(""); setFilter("ALL"); setPage(0);
      await refresh(); await selectCase(created);
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setSaving(false); }
  };

  const updateCase = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault(); if (!selected) return;
    setSaving(true); setError(""); setMessage("");
    try {
      const updated = await requestJson<Investigation>("/fraud/investigations/" + encodeURIComponent(selected.investigation_id), { method: "PATCH", body: JSON.stringify({ assigned_to: assignee.trim() || null, note: note.trim() || null }) });
      setSelected(updated); setNote(""); setMessage("Investigation updated."); await refresh();
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setSaving(false); }
  };

  const changeStatus = async (status: Investigation["status"]) => {
    if (!selected) return;
    setSaving(true); setError(""); setMessage("");
    try {
      const updated = await requestJson<Investigation>("/fraud/investigations/" + encodeURIComponent(selected.investigation_id), { method: "PATCH", body: JSON.stringify({ status }) });
      setSelected(updated); setMessage("Status changed to " + status + "."); await refresh();
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setSaving(false); }
  };

  const availableToOpen = flagged.filter((prediction) => !items.some((item) => item.transaction_id === prediction.transaction_id));
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return <>
    <div className="page-heading">
      <div><div className="eyebrow">CASE MANAGEMENT</div><h1>Fraud investigations</h1><p>Manage investigator workflow separately from automated model decisions.</p></div>
      <button className="refresh-button" onClick={() => void refresh()} disabled={loading}>{loading ? "Refreshing…" : "↻ Refresh"}</button>
    </div>
    {error && <div className="error-banner"><strong>Request failed.</strong> {error}</div>}
    {message && <div className="success-banner">{message}</div>}
    <div className="fraud-stat-grid investigation-stats">
      <article className="fraud-stat-card"><span>All investigations</span><strong>{total.toLocaleString()}</strong><small>{filter === "ALL" ? "Current result count" : "Matching selected status"}</small></article>
      <article className="fraud-stat-card"><span>Predicted-fraud candidates</span><strong>{flagged.length.toLocaleString()}</strong><small>First 100 flagged predictions loaded</small></article>
      <article className="fraud-stat-card"><span>Available to open</span><strong>{availableToOpen.length.toLocaleString()}</strong><small>Loaded candidates without an investigation</small></article>
      <article className="fraud-stat-card"><span>Selected case</span><strong>{selected ? selected.status.replace("_", " ") : "—"}</strong><small>{selected?.transaction_id || "No case selected"}</small></article>
    </div>

    <section className="panel investigation-open-panel">
      <div className="panel-heading"><div><h2>Open an investigation</h2><p>Only model-flagged transactions are eligible through the backend API.</p></div><span className="tag tag-muted">MODEL FLAG ≠ CONFIRMED FRAUD</span></div>
      <form className="investigation-form" onSubmit={openCase}>
        <label>Flagged transaction<select required value={openTransaction} onChange={(event) => setOpenTransaction(event.target.value)}><option value="">Select a predicted-fraud transaction</option>{availableToOpen.map((item) => <option key={item.transaction_id} value={item.transaction_id}>{item.transaction_id} · {item.transaction.currency} {Number(item.transaction.amount).toLocaleString()} · {pct(item.fraud_probability)}</option>)}</select></label>
        <label>Assign to (optional)<input value={openAssignee} onChange={(event) => setOpenAssignee(event.target.value)} maxLength={120} placeholder="Investigator label" /></label>
        <label>Opening note (optional)<input value={openNote} onChange={(event) => setOpenNote(event.target.value)} maxLength={4000} placeholder="Reason for review" /></label>
        <button className="primary-button" type="submit" disabled={saving || !openTransaction}>{saving ? "Opening…" : "Open investigation"}</button>
      </form>
      {!availableToOpen.length && <p className="form-hint">No unopened flagged transactions in the first 100 prediction records. This selector is a convenience list, not a complete search.</p>}
    </section>

    <section className="panel investigation-list-panel">
      <div className="panel-heading"><div><h2>Investigation queue</h2><p>{total.toLocaleString()} matching investigations</p></div><select aria-label="Filter investigations by status" value={filter} onChange={(event) => { setPage(0); setFilter(event.target.value); }}><option value="ALL">All statuses</option><option value="OPEN">Open</option><option value="UNDER_REVIEW">Under review</option><option value="CLOSED">Closed</option></select></div>
      <div className="table-wrap"><table className="investigation-table"><thead><tr><th>Transaction</th><th>Model score</th><th>Status</th><th>Assigned to</th><th>Updated</th><th /></tr></thead><tbody>
        {items.map((item) => <tr key={item.investigation_id} className={selected?.investigation_id === item.investigation_id ? "selected-row" : ""}><td><strong>{item.transaction_id}</strong><small>{item.investigation_id}</small></td><td>{pct(item.prediction?.fraud_probability)}</td><td><span className={"status-tag status-" + item.status.toLowerCase()}>{item.status.replace("_", " ")}</span></td><td>{item.assigned_to || "Unassigned"}</td><td className="date-cell">{dateText(item.updated_at_utc)}</td><td><button className="refresh-button" onClick={() => void selectCase(item)}>Review</button></td></tr>)}
        {!items.length && <tr><td colSpan={6} className="empty">{loading ? "Loading investigations…" : "No investigations found for this filter"}</td></tr>}
      </tbody></table></div>
      <div className="pagination"><span>Page {page + 1} of {pages}</span><div><button className="refresh-button" disabled={page === 0 || loading} onClick={() => setPage((value) => Math.max(0, value - 1))}>Previous</button><button className="refresh-button" disabled={(page + 1) * PAGE_SIZE >= total || loading} onClick={() => setPage((value) => value + 1)}>Next</button></div></div>
    </section>

    {selected && <section className="panel investigation-detail-panel">
      <div className="panel-heading"><div><h2>Investigation detail</h2><p>{selected.investigation_id} · Transaction {selected.transaction_id}</p></div><button className="refresh-button" onClick={() => { setSelected(null); setPredictionDetail(null); }}>Close</button></div>
      <div className="investigation-detail-grid">
        <div><span>Investigation status</span><strong>{selected.status.replace("_", " ")}</strong></div>
        <div><span>Model decision</span><strong>{selected.prediction?.predicted_is_fraud ? "PREDICTED FRAUD" : "—"}</strong></div>
        <div><span>Fraud probability</span><strong>{pct(selected.prediction?.fraud_probability)}</strong></div>
        <div><span>Decision threshold</span><strong>{pct(selected.prediction?.decision_threshold)}</strong></div>
        <div><span>Opened</span><strong>{dateText(selected.created_at_utc)}</strong></div>
        <div><span>Closed</span><strong>{dateText(selected.closed_at_utc)}</strong></div>
      </div>
      {predictionDetail && <div className="detail-columns investigation-transaction"><div><h3>Transaction</h3><p><span>Amount</span><strong>{predictionDetail.transaction.currency} {Number(predictionDetail.transaction.amount).toLocaleString()}</strong></p><p><span>Type / channel</span><strong>{predictionDetail.transaction.transaction_type} / {predictionDetail.transaction.channel}</strong></p></div><div><h3>Parties</h3><p><span>Sender</span><strong>{predictionDetail.sender.customer_name}</strong></p><p><span>Receiver</span><strong>{predictionDetail.receiver.customer_name}</strong></p></div><div><h3>Model</h3><p><span>Version</span><strong>{predictionDetail.model_version}</strong></p><p><span>Decision</span><strong>Prediction remains unchanged</strong></p></div></div>}
      <div className="investigation-actions">
        <button className="refresh-button" disabled={saving || selected.status === "UNDER_REVIEW" || selected.status === "CLOSED"} onClick={() => void changeStatus("UNDER_REVIEW")}>Mark under review</button>
        <button className="primary-button" disabled={saving || selected.status === "CLOSED"} onClick={() => void changeStatus("CLOSED")}>Close investigation</button>
      </div>
      <form className="investigation-update-form" onSubmit={updateCase}>
        <label>Assigned investigator<input value={assignee} onChange={(event) => setAssignee(event.target.value)} maxLength={120} placeholder="Investigator label" /></label>
        <label>Add note<textarea value={note} onChange={(event) => setNote(event.target.value)} maxLength={4000} rows={3} placeholder="Record evidence reviewed, actions taken, or rationale" /></label>
        <button className="primary-button" type="submit" disabled={saving || (!note.trim() && assignee === (selected.assigned_to || ""))}>{saving ? "Saving…" : "Save assignment / note"}</button>
      </form>
      <div className="investigation-history"><h3>Investigation history</h3>{selected.history.map((entry) => <article key={entry.history_id}><div><strong>{entry.action.replaceAll("_", " ").replaceAll("+", " · ")}</strong><time>{dateText(entry.created_at_utc)}</time></div><p>Status: {entry.status} · Assigned: {entry.assigned_to || "Unassigned"}</p>{entry.note && <blockquote>{entry.note}</blockquote>}</article>)}{!selected.history.length && <p className="empty">No history entries.</p>}</div>
    </section>}
    <p className="fraud-disclaimer">Investigation status and notes are workflow records, not proof of criminal activity. The model&apos;s predicted-fraud decision and probability are displayed separately and are not modified by investigator actions.</p>
    <footer>Sentinel · Fraud Investigation <span>Local API · {API_BASE}</span></footer>
  </>;
}
