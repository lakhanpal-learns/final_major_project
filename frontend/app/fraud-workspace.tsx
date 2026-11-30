"use client";

import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import InvestigationWorkspace from "./investigation-workspace";

type FraudSummary = {
  prediction_count: number;
  predicted_fraud_count: number;
  predicted_not_fraud_count: number;
  average_fraud_probability: number | null;
  last_prediction_at_utc: string | null;
  latest_model_version: string | null;
  latest_decision_threshold: number | null;
  interpretation: string;
};

type Prediction = {
  transaction_id: string;
  event_id: string;
  model_version: string;
  fraud_probability: number;
  decision_threshold: number;
  predicted_is_fraud: boolean;
  prediction_created_at_utc: string | null;
  transaction: {
    amount: string;
    currency: string;
    transaction_type: string;
    channel: string;
    status: string;
    timestamp_utc: string | null;
  };
  sender: { account_id: string; account_number: string; customer_name: string };
  receiver: { account_id: string; account_number: string; customer_name: string };
};

type PredictionPage = { total: number; limit: number; offset: number; items: Prediction[] };

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");
const PAGE_SIZE = 15;

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(API_BASE + path, { cache: "no-store" });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || path + " returned HTTP " + response.status);
  }
  return response.json() as Promise<T>;
}

function percent(value: number | null | undefined) {
  return value == null ? "—" : (value * 100).toFixed(1) + "%";
}

function dateLabel(value: string | null) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

export type FraudPage = "overview" | "monitoring" | "investigations";

export default function FraudWorkspace({ activePage, onReviewTransaction, reviewTransactionId }: { activePage: FraudPage; onReviewTransaction: (transactionId: string) => void; reviewTransactionId?: string | null }) {
  const [summary, setSummary] = useState<FraudSummary | null>(null);
  const [result, setResult] = useState<PredictionPage | null>(null);
  const [selected, setSelected] = useState<Prediction | null>(null);
  const [detail, setDetail] = useState<Prediction | null>(null);
  const [filter, setFilter] = useState("all");
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [detailLoading, setDetailLoading] = useState(false);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");
    const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(page * PAGE_SIZE) });
    if (filter === "fraud") params.set("predicted_is_fraud", "true");
    if (filter === "not-fraud") params.set("predicted_is_fraud", "false");
    if (search) params.set("search", search);
    try {
      const [summaryData, predictionData] = await Promise.all([
        getJson<FraudSummary>("/fraud/summary"),
        getJson<PredictionPage>("/fraud/predictions?" + params.toString())
      ]);
      setSummary(summaryData);
      setResult(predictionData);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setLoading(false);
    }
  }, [filter, page, search]);

  useEffect(() => {
    if (activePage === "investigations") return;
    void refresh();
  }, [activePage, refresh]);

  const openDetail = async (prediction: Prediction) => {
    setSelected(prediction);
    setDetail(null);
    setDetailLoading(true);
    try {
      const value = await getJson<Prediction>("/fraud/predictions/" + encodeURIComponent(prediction.transaction_id));
      setDetail(value);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setDetailLoading(false);
    }
  };

  const submitSearch = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setPage(0);
    setSearch(searchInput.trim());
  };

  const totalPages = Math.max(1, Math.ceil((result?.total || 0) / PAGE_SIZE));
  const hasPredictions = Boolean(summary?.prediction_count);
  const fraudRate = summary && summary.prediction_count
    ? summary.predicted_fraud_count / summary.prediction_count
    : 0;

  return (
    <>
      {activePage !== "investigations" && <>
      <div className="page-heading">
        <div><div className="eyebrow">FRAUD WORKSPACE</div><h1>{activePage === "overview" ? "Fraud overview" : "Fraud monitoring"}</h1><p>{activePage === "overview" ? "A consolidated view of persisted fraud-model decisions." : "Review individual model predictions and inspect canonical transaction context."}</p></div>
        <div className="fraud-heading-actions"><span className="environment">DATABASE · LIVE API</span><button className="refresh-button" onClick={() => void refresh()} disabled={loading}>{loading ? "Refreshing…" : "↻ Refresh"}</button></div>
      </div>

      {error && <div className="error-banner"><strong>Fraud API request failed.</strong> {error}</div>}
      </>}

      {activePage === "overview" && <>
      <div className="fraud-stat-grid">
        <article className="fraud-stat-card"><span>Total predictions</span><strong>{summary?.prediction_count.toLocaleString() ?? "—"}</strong><small>Persisted model outputs</small></article>
        <article className="fraud-stat-card"><span>Predicted fraud</span><strong className="fraud-number">{summary?.predicted_fraud_count.toLocaleString() ?? "—"}</strong><small>Above the model decision threshold</small></article>
        <article className="fraud-stat-card"><span>Predicted not fraud</span><strong>{summary?.predicted_not_fraud_count.toLocaleString() ?? "—"}</strong><small>Below the model decision threshold</small></article>
        <article className="fraud-stat-card"><span>Average fraud probability</span><strong>{percent(summary?.average_fraud_probability)}</strong><small>Across all stored predictions</small></article>
      </div>

      <section className="panel fraud-overview-panel">
        <div className="panel-heading"><div><h2>Prediction overview</h2><p>Distribution of model decisions, not confirmed fraud outcomes</p></div><span className="tag tag-muted">{summary?.latest_model_version || "MODEL UNKNOWN"}</span></div>
        <div className="distribution-track" aria-label="Predicted fraud and predicted not fraud distribution">
          <div className="distribution-fraud" style={{ width: hasPredictions ? percent(fraudRate) : "0%" }} />
          <div className="distribution-clear" style={{ width: hasPredictions ? percent(1 - fraudRate) : "0%" }} />
        </div>
        <div className="distribution-legend"><span><i className="legend-fraud" /> Predicted fraud <strong>{percent(fraudRate)}</strong></span><span><i className="legend-clear" /> Predicted not fraud <strong>{percent(summary && summary.prediction_count ? 1 - fraudRate : null)}</strong></span><span>Decision threshold <strong>{percent(summary?.latest_decision_threshold)}</strong></span></div>
        <div className="fraud-meta-row"><span>Last prediction <strong>{dateLabel(summary?.last_prediction_at_utc || null)}</strong></span><span>Latest model <strong>{summary?.latest_model_version || "—"}</strong></span></div>
      </section>
      </>}

      {activePage === "monitoring" && <>
      <section className="panel fraud-list-panel">
        <div className="panel-heading"><div><h2>Fraud predictions</h2><p>{result ? result.total.toLocaleString() + " matching records" : "Loading prediction records"}</p></div><span className="panel-count">Newest first</span></div>
        <div className="fraud-toolbar">
          <form className="fraud-search" onSubmit={submitSearch}>
            <input aria-label="Search predictions" value={searchInput} onChange={(event) => setSearchInput(event.target.value)} placeholder="Search transaction, account or customer" />
            <button type="submit" className="refresh-button">Search</button>
          </form>
          <select aria-label="Filter prediction decision" value={filter} onChange={(event) => { setPage(0); setFilter(event.target.value); }}>
            <option value="all">All predictions</option><option value="fraud">Predicted fraud</option><option value="not-fraud">Predicted not fraud</option>
          </select>
        </div>
        <div className="table-wrap"><table className="fraud-table"><thead><tr><th>Transaction</th><th>Amount</th><th>Sender → Receiver</th><th>Probability</th><th>Decision</th><th>Created</th></tr></thead>
          <tbody>
            {(result?.items || []).map((item) => <tr key={item.transaction_id} className={selected?.transaction_id === item.transaction_id ? "selected-row" : ""}>
              <td><button className="transaction-link" onClick={() => void openDetail(item)}>{item.transaction_id}</button><small>{item.transaction.channel} · {item.transaction.transaction_type}</small></td>
              <td className="amount-cell">{item.transaction.currency} {Number(item.transaction.amount).toLocaleString(undefined, { maximumFractionDigits: 2 })}</td>
              <td><span className="party-name">{item.sender.customer_name}</span><small>to {item.receiver.customer_name}</small></td>
              <td><div className="probability-cell"><strong>{percent(item.fraud_probability)}</strong><span><i style={{ width: percent(item.fraud_probability) }} /></span></div></td>
              <td><span className={item.predicted_is_fraud ? "decision-tag decision-fraud" : "decision-tag decision-clear"}>{item.predicted_is_fraud ? "PREDICTED FRAUD" : "NOT FLAGGED"}</span></td>
              <td className="date-cell">{dateLabel(item.prediction_created_at_utc)}</td>
            </tr>)}
            {!result?.items.length && <tr><td colSpan={6} className="empty">{loading ? "Loading predictions…" : "No predictions match this filter"}</td></tr>}
          </tbody>
        </table></div>
        <div className="pagination"><span>Showing {result?.total ? (result.offset + 1) + "–" + Math.min(result.offset + PAGE_SIZE, result.total) + " of " + result.total : "0 records"}</span><div><button className="refresh-button" disabled={page === 0 || loading} onClick={() => setPage((value) => Math.max(0, value - 1))}>Previous</button><span>Page {page + 1} of {totalPages}</span><button className="refresh-button" disabled={page + 1 >= totalPages || loading} onClick={() => setPage((value) => value + 1)}>Next</button></div></div>
      </section>

      {selected && <section className="panel prediction-detail-panel">
        <div className="panel-heading"><div><h2>Prediction detail</h2><p>{selected.transaction_id}</p></div><button className="refresh-button" onClick={() => { setSelected(null); setDetail(null); }}>Close</button></div>
        {detailLoading && <div className="empty">Loading canonical transaction details…</div>}
        {detail && <>
          <div className="detail-summary"><div><span>Fraud probability</span><strong>{percent(detail.fraud_probability)}</strong></div><div><span>Decision threshold</span><strong>{percent(detail.decision_threshold)}</strong></div><div><span>Model version</span><strong>{detail.model_version}</strong></div><div><span>Decision</span><strong>{detail.predicted_is_fraud ? "Predicted fraud" : "Not flagged"}</strong></div></div>
          <div className="detail-columns">
            <div><h3>Transaction</h3><p><span>Amount</span><strong>{detail.transaction.currency} {Number(detail.transaction.amount).toLocaleString(undefined, { maximumFractionDigits: 2 })}</strong></p><p><span>Type / channel</span><strong>{detail.transaction.transaction_type} / {detail.transaction.channel}</strong></p><p><span>Status</span><strong>{detail.transaction.status}</strong></p><p><span>Transaction time</span><strong>{dateLabel(detail.transaction.timestamp_utc)}</strong></p></div>
            <div><h3>Sender</h3><p><span>Customer</span><strong>{detail.sender.customer_name}</strong></p><p><span>Account</span><strong>{detail.sender.account_number}</strong></p><p><span>Account ID</span><strong>{detail.sender.account_id}</strong></p></div>
            <div><h3>Receiver</h3><p><span>Customer</span><strong>{detail.receiver.customer_name}</strong></p><p><span>Account</span><strong>{detail.receiver.account_number}</strong></p><p><span>Account ID</span><strong>{detail.receiver.account_id}</strong></p></div>
          </div>
          {detail.predicted_is_fraud && <div className="investigation-actions"><span className="notice">A model flag is a review lead, not confirmation of fraud.</span><button className="primary-button" onClick={() => onReviewTransaction(detail.transaction_id)}>Review / Open investigation</button></div>}
        </>}
      </section>}

      </>}
      {activePage === "investigations" && <InvestigationWorkspace initialTransactionId={reviewTransactionId} />}
      {activePage !== "investigations" && <p className="fraud-disclaimer">Important: these are model predictions on synthetic banking data, not confirmed fraud cases or investigator decisions. Probability is a model score, not a calibrated real-world likelihood.</p>}
      {activePage !== "investigations" && <footer>Sentinel · Fraud {activePage === "overview" ? "Overview" : "Monitoring"} <span>Local API · {API_BASE}</span></footer>}
    </>
  );
}
