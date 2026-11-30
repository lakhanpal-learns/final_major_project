"use client";

import { useCallback, useEffect, useState } from "react";

type Typology = "FAN_IN" | "FAN_OUT" | "STRUCTURING" | "LAYERING" | "CIRCULAR_TRANSFER";
type Summary = {
  rule_version: string; finding_count: number; typology_counts: Record<string, number>;
  severity_counts: Record<string, number>; aml_inbox_event_count: number;
  ledger_transaction_count: number; inbox_to_ledger_coverage: number;
  latest_finding_at_utc: string | null; interpretation: string;
};
type Finding = {
  finding_id: string; event_id: string; rule_version: string; typology: Typology; severity: string;
  subject_account: { account_id: string; account_number: string; account_type: string; customer_id: string; customer_name: string };
  related_account_ids: string[];
  transaction: { transaction_id: string; amount: string; currency: string; channel: string; transaction_type: string; status: string; timestamp_utc: string };
  evidence: Record<string, unknown>; created_at_utc: string;
};
type FindingPage = { total: number; limit: number; offset: number; rule_version: string; items: Finding[] };
type HistoryEntry = { history_id: string; action: string; status: string; assigned_to: string | null; note: string | null; created_at_utc: string };
type AMLCase = { investigation_id: string; finding_id: string; status: string; assigned_to: string | null; created_at_utc: string; updated_at_utc: string; closed_at_utc: string | null; finding: Finding; history: HistoryEntry[] };
type CasePage = { total: number; limit: number; offset: number; items: AMLCase[] };


const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");
const PAGE_SIZE = 15;
const TYPOLOGIES: Typology[] = ["FAN_IN", "FAN_OUT", "STRUCTURING", "LAYERING", "CIRCULAR_TRANSFER"];

async function sendJson<T>(path: string, method: "POST" | "PATCH", body: Record<string, unknown>): Promise<T> {
  const response = await fetch(API_BASE + path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), cache: "no-store" });
  if (!response.ok) { const payload = await response.json().catch(() => ({})); throw new Error(payload.detail || path + " returned HTTP " + response.status); }
  return response.json() as Promise<T>;
}
async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(API_BASE + path, { cache: "no-store" });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || path + " returned HTTP " + response.status);
  }
  return response.json() as Promise<T>;
}
function dateText(value: string | null | undefined) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}
function label(value: string) { return value.replaceAll("_", " "); }
function amount(value: string, currency: string) {
  const number = Number(value);
  return Number.isFinite(number) ? currency + " " + number.toLocaleString(undefined, { maximumFractionDigits: 2 }) : currency + " " + value;
}

export type AMLPage = "overview" | "monitoring" | "investigations";

export default function AMLWorkspace({ activePage, onOpenInvestigation, initialCaseId }: { activePage: AMLPage; onOpenInvestigation: (investigationId: string) => void; initialCaseId?: string | null }) {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [result, setResult] = useState<FindingPage | null>(null);
  const [selected, setSelected] = useState<Finding | null>(null);
  const [ruleVersion, setRuleVersion] = useState("aml_rules_v3");
  const [typology, setTypology] = useState("ALL");
  const [severity, setSeverity] = useState("ALL");
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [error, setError] = useState("");
  const [cases, setCases] = useState<CasePage | null>(null);
  const [allCases, setAllCases] = useState<AMLCase[]>([]);
  const [candidateFindings, setCandidateFindings] = useState<Finding[]>([]);
  const [openFindingId, setOpenFindingId] = useState("");
  const [openCaseAssignee, setOpenCaseAssignee] = useState("");
  const [openCaseNote, setOpenCaseNote] = useState("");
  const [caseStatusFilter, setCaseStatusFilter] = useState("ALL");
  const [activeCase, setActiveCase] = useState<AMLCase | null>(null);
  const [caseAssignee, setCaseAssignee] = useState("");
  const [caseNote, setCaseNote] = useState("");
  const [caseBusy, setCaseBusy] = useState(false);
  const [caseError, setCaseError] = useState("");


  const refresh = useCallback(async () => {
    setLoading(true); setError("");
    const params = new URLSearchParams({ rule_version: ruleVersion, limit: String(PAGE_SIZE), offset: String(page * PAGE_SIZE) });
    if (typology !== "ALL") params.set("typology", typology);
    if (severity !== "ALL") params.set("severity", severity);
    if (search) params.set("search", search);
    try {
      const [summaryData, findingsData] = await Promise.all([
        getJson<Summary>("/aml/summary?rule_version=" + encodeURIComponent(ruleVersion)),
        getJson<FindingPage>("/aml/findings?" + params.toString())
      ]);
      setSummary(summaryData); setResult(findingsData);
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setLoading(false); }
  }, [ruleVersion, typology, severity, search, page]);

  useEffect(() => { if (activePage === "investigations") return; void refresh(); }, [activePage, refresh]);

  const openDetail = async (finding: Finding) => {
    setSelected(finding); setDetailLoading(true); setError("");
    try {
      const detail = await getJson<Finding>("/aml/findings/" + encodeURIComponent(finding.finding_id));
      setSelected(detail);
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setDetailLoading(false); }
  };
  const refreshCases = useCallback(async () => {
    const query = new URLSearchParams({ limit: "50", offset: "0" });
    if (caseStatusFilter !== "ALL") query.set("status", caseStatusFilter);
    try {
      const [casePage, allCasePage, findingPage] = await Promise.all([
        getJson<CasePage>("/aml/investigations?" + query.toString()),
        getJson<CasePage>("/aml/investigations?limit=100&offset=0"),
        getJson<FindingPage>("/aml/findings?" + new URLSearchParams({ rule_version: ruleVersion, limit: "100", offset: "0" }).toString())
      ]);
      setCases(casePage); setAllCases(allCasePage.items); setCandidateFindings(findingPage.items);
      setOpenFindingId((current) => current || findingPage.items[0]?.finding_id || "");
    } catch (reason) { setCaseError(reason instanceof Error ? reason.message : String(reason)); }
  }, [caseStatusFilter, ruleVersion]);
  useEffect(() => { if (activePage === "monitoring") return; void refreshCases(); }, [activePage, refreshCases]);

  const openCase = async (findingId?: string, fromQueue = false) => {
    const targetFindingId = findingId || selected?.finding_id;
    if (!targetFindingId) return;
    setCaseBusy(true); setCaseError("");
    try {
      const created = await sendJson<AMLCase>("/aml/investigations", "POST", {
        finding_id: targetFindingId,
        assigned_to: (fromQueue ? openCaseAssignee : caseAssignee).trim() || null,
        note: (fromQueue ? openCaseNote : caseNote).trim() || null
      });
      setActiveCase(created); setCaseNote(""); setOpenCaseNote(""); setOpenCaseAssignee("");
      onOpenInvestigation(created.investigation_id);
    } catch (reason) { setCaseError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setCaseBusy(false); }
  };
  const updateCase = async (payload: Record<string, unknown>) => {
    if (!activeCase) return;
    setCaseBusy(true); setCaseError("");
    try {
      const updated = await sendJson<AMLCase>("/aml/investigations/" + encodeURIComponent(activeCase.investigation_id), "PATCH", payload);
      setActiveCase(updated); setCaseNote(""); setCaseAssignee(updated.assigned_to || ""); await refreshCases();
    } catch (reason) { setCaseError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setCaseBusy(false); }
  };
  const showCase = async (item: AMLCase) => {
    setActiveCase(item); setCaseAssignee(item.assigned_to || ""); setCaseNote(""); setCaseError("");
    try { setActiveCase(await getJson<AMLCase>("/aml/investigations/" + encodeURIComponent(item.investigation_id))); }
    catch (reason) { setCaseError(reason instanceof Error ? reason.message : String(reason)); }
  };
  useEffect(() => {
    if (activePage !== "investigations" || !initialCaseId) return;
    let cancelled = false;
    void getJson<AMLCase>("/aml/investigations/" + encodeURIComponent(initialCaseId)).then((item) => {
      if (!cancelled) { setActiveCase(item); setCaseAssignee(item.assigned_to || ""); }
    }).catch((reason) => { if (!cancelled) setCaseError(reason instanceof Error ? reason.message : String(reason)); });
    return () => { cancelled = true; };
  }, [activePage, initialCaseId]);

  const submitSearch = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault(); setPage(0); setSearch(searchInput.trim());
  };
  const pages = Math.max(1, Math.ceil((result?.total || 0) / PAGE_SIZE));
  const highCount = summary?.severity_counts?.HIGH || 0;
  const mediumCount = summary?.severity_counts?.MEDIUM || 0;
  const coverage = summary ? (summary.inbox_to_ledger_coverage * 100).toFixed(1) + "%" : "—";

  return <>
    {activePage !== "investigations" && <>
      <div className="page-heading">
        <div><div className="eyebrow">AML WORKSPACE</div><h1>{activePage === "overview" ? "AML overview" : "AML monitoring"}</h1><p>{activePage === "overview" ? "A consolidated view of stored AML rule findings and investigation workload." : "Review rule-generated findings, inspect evidence and identify accounts requiring analyst review."}</p></div>
        <div className="fraud-heading-actions"><span className="environment">DATABASE · LIVE API</span><button className="refresh-button" onClick={() => void refresh()} disabled={loading}>{loading ? "Refreshing…" : "↻ Refresh"}</button></div>
      </div>
      {error && <div className="error-banner"><strong>AML API request failed.</strong> {error}</div>}
    </>}
    {activePage === "overview" && <>
    <div className="fraud-stat-grid aml-overview-stats">
      <article className="fraud-stat-card"><span>Total findings</span><strong>{summary?.finding_count.toLocaleString() ?? "—"}</strong><small>Stored for selected rule version</small></article>
      <article className="fraud-stat-card"><span>High severity</span><strong className="fraud-number">{highCount.toLocaleString()}</strong><small>Priority review category</small></article>
      <article className="fraud-stat-card"><span>Medium severity</span><strong>{mediumCount.toLocaleString()}</strong><small>Rule-generated review category</small></article>
      <article className="fraud-stat-card"><span>Inbox / ledger coverage</span><strong>{coverage}</strong><small>{summary?.aml_inbox_event_count.toLocaleString() ?? "—"} inbox / {summary?.ledger_transaction_count.toLocaleString() ?? "—"} ledger</small></article>
      <article className="fraud-stat-card"><span>Investigation cases</span><strong>{cases?.total.toLocaleString() ?? "—"}</strong><small>All case statuses in the current view</small></article>
    </div>

    <section className="panel aml-overview-panel">
      <div className="panel-heading"><div><h2>Detection typologies</h2><p>Finding counts returned for {ruleVersion}</p></div><select aria-label="Select AML rule version" value={ruleVersion} onChange={(event) => { setPage(0); setSelected(null); setRuleVersion(event.target.value); }}><option value="aml_rules_v3">AML rules V3</option><option value="aml_rules_v2">AML rules V2</option><option value="aml_rules_v1">AML rules V1</option></select></div>
      <div className="aml-typology-grid">
        {TYPOLOGIES.map((name) => <div className="aml-typology-item" key={name}><span>{label(name)}</span><strong>{(summary?.typology_counts?.[name] || 0).toLocaleString()}</strong><i><b style={{ width: summary?.finding_count ? ((summary.typology_counts?.[name] || 0) / summary.finding_count * 100) + "%" : "0%" }} /></i></div>)}
      </div>
      <div className="fraud-meta-row"><span>Latest finding <strong>{dateText(summary?.latest_finding_at_utc)}</strong></span><span>Rule version <strong>{ruleVersion}</strong></span></div>
    </section>


    </>}
    {activePage === "monitoring" && <>
    <section className="panel aml-list-panel">
      <div className="panel-heading"><div><h2>AML findings</h2><p>{result ? result.total.toLocaleString() + " matching records" : "Loading findings"}</p></div><span className="panel-count">Newest first</span></div>
      <div className="fraud-toolbar">
        <form className="fraud-search" onSubmit={submitSearch}><input aria-label="Search AML findings" value={searchInput} onChange={(event) => setSearchInput(event.target.value)} placeholder="Search transaction, account or customer" /><button type="submit" className="refresh-button">Search</button></form>
        <div className="aml-filter-group">
          <select aria-label="Filter by typology" value={typology} onChange={(event) => { setPage(0); setTypology(event.target.value); }}><option value="ALL">All typologies</option>{TYPOLOGIES.map((item) => <option key={item} value={item}>{label(item)}</option>)}</select>
          <select aria-label="Filter by severity" value={severity} onChange={(event) => { setPage(0); setSeverity(event.target.value); }}><option value="ALL">All severities</option><option value="HIGH">High</option><option value="MEDIUM">Medium</option><option value="LOW">Low</option><option value="CRITICAL">Critical</option></select>
        </div>
      </div>
      <div className="table-wrap"><table className="aml-table"><thead><tr><th>Typology</th><th>Severity</th><th>Subject account</th><th>Transaction</th><th>Amount</th><th>Created</th></tr></thead><tbody>
        {(result?.items || []).map((item) => <tr key={item.finding_id} className={selected?.finding_id === item.finding_id ? "selected-row" : ""}>
          <td><button className="transaction-link" onClick={() => void openDetail(item)}>{label(item.typology)}</button><small>{item.rule_version}</small></td>
          <td><span className={"aml-severity severity-" + item.severity.toLowerCase()}>{item.severity}</span></td>
          <td><span className="party-name">{item.subject_account.customer_name}</span><small>{item.subject_account.account_id} · {item.subject_account.account_type}</small></td>
          <td><button className="transaction-link" onClick={() => void openDetail(item)}>{item.transaction.transaction_id}</button><small>{item.transaction.channel} · {item.transaction.status}</small></td>
          <td className="amount-cell">{amount(item.transaction.amount, item.transaction.currency)}</td>
          <td className="date-cell">{dateText(item.created_at_utc)}</td>
        </tr>)}
        {!result?.items.length && <tr><td colSpan={6} className="empty">{loading ? "Loading AML findings…" : "No findings match the selected filters"}</td></tr>}
      </tbody></table></div>
      <div className="pagination"><span>Showing {result?.total ? (result.offset + 1) + "–" + Math.min(result.offset + PAGE_SIZE, result.total) + " of " + result.total : "0 records"}</span><div><button className="refresh-button" disabled={page === 0 || loading} onClick={() => setPage((value) => Math.max(0, value - 1))}>Previous</button><span>Page {page + 1} of {pages}</span><button className="refresh-button" disabled={page + 1 >= pages || loading} onClick={() => setPage((value) => value + 1)}>Next</button></div></div>
    </section>

    {selected && <section className="panel aml-detail-panel">
      <div className="panel-heading"><div><h2>Finding detail</h2><p>{selected.finding_id}</p></div><button className="refresh-button" onClick={() => setSelected(null)}>Close</button></div>
      {detailLoading ? <div className="empty">Loading finding details…</div> : <>
        <div className="detail-summary"><div><span>Typology</span><strong>{label(selected.typology)}</strong></div><div><span>Severity</span><strong>{selected.severity}</strong></div><div><span>Rule version</span><strong>{selected.rule_version}</strong></div><div><span>Created</span><strong>{dateText(selected.created_at_utc)}</strong></div></div>
        <div className="detail-columns">
          <div><h3>Subject account</h3><p><span>Customer</span><strong>{selected.subject_account.customer_name}</strong></p><p><span>Customer ID</span><strong>{selected.subject_account.customer_id}</strong></p><p><span>Account number</span><strong>{selected.subject_account.account_number}</strong></p><p><span>Account ID</span><strong>{selected.subject_account.account_id}</strong></p><p><span>Account type</span><strong>{selected.subject_account.account_type}</strong></p></div>
          <div><h3>Transaction</h3><p><span>Transaction ID</span><strong>{selected.transaction.transaction_id}</strong></p><p><span>Amount</span><strong>{amount(selected.transaction.amount, selected.transaction.currency)}</strong></p><p><span>Type / channel</span><strong>{selected.transaction.transaction_type} / {selected.transaction.channel}</strong></p><p><span>Status</span><strong>{selected.transaction.status}</strong></p><p><span>Transaction time</span><strong>{dateText(selected.transaction.timestamp_utc)}</strong></p></div>
          <div><h3>Related accounts</h3>{selected.related_account_ids.length ? selected.related_account_ids.map((id) => <p key={id}><span>Account</span><strong>{id}</strong></p>) : <p><span>Related accounts</span><strong>None supplied</strong></p>}<p><span>Event ID</span><strong>{selected.event_id}</strong></p></div>
        </div>
        <div className="aml-evidence"><h3>Rule evidence</h3><pre>{JSON.stringify(selected.evidence, null, 2)}</pre></div>
        {caseError && <div className="error-banner"><strong>Investigation action failed.</strong> {caseError}</div>}<div className="aml-open-case"><label>Assign analyst (optional)<input value={caseAssignee} onChange={(event) => setCaseAssignee(event.target.value)} maxLength={120} placeholder="Analyst name or label" /></label><label>Opening note (optional)<textarea value={caseNote} onChange={(event) => setCaseNote(event.target.value)} maxLength={4000} rows={2} placeholder="Initial investigation context…" /></label><button className="refresh-button" disabled={caseBusy} onClick={() => void openCase(selected.finding_id)}>Open investigation case</button></div>

      </>}
    </section>}


    </>}
    {activePage === "investigations" && <>
    <div className="page-heading">
      <div><div className="eyebrow">CASE MANAGEMENT</div><h1>AML investigations</h1><p>Manage analyst review separately from automated AML rule findings.</p></div>
      <button className="refresh-button" onClick={() => void refreshCases()} disabled={caseBusy}>↻ Refresh</button>
    </div>
    <div className="fraud-stat-grid investigation-stats">
      <article className="fraud-stat-card"><span>All investigations</span><strong>{cases?.total.toLocaleString() ?? "—"}</strong><small>{caseStatusFilter === "ALL" ? "Current result count" : "Matching selected status"}</small></article>
      <article className="fraud-stat-card"><span>AML finding candidates</span><strong>{candidateFindings.length.toLocaleString()}</strong><small>First 100 findings for {ruleVersion}</small></article>
      <article className="fraud-stat-card"><span>Available to open</span><strong>{candidateFindings.filter((finding) => !allCases.some((item) => item.finding_id === finding.finding_id)).length.toLocaleString()}</strong><small>Loaded findings without a listed investigation</small></article>
      <article className="fraud-stat-card"><span>Selected case</span><strong>{activeCase ? label(activeCase.status) : "—"}</strong><small>{activeCase?.finding_id || "No case selected"}</small></article>
    </div>
    <section className="panel investigation-open-panel">
      <div className="panel-heading"><div><h2>Open an investigation</h2><p>Select an existing AML finding as the source for this case.</p></div><span className="tag tag-muted">FINDING ≠ CONFIRMED MONEY LAUNDERING</span></div>
      <div className="investigation-form">
        <label>AML finding<select value={openFindingId} onChange={(event) => setOpenFindingId(event.target.value)}><option value="">Select an AML finding</option>{candidateFindings.filter((finding) => !allCases.some((item) => item.finding_id === finding.finding_id)).map((finding) => <option key={finding.finding_id} value={finding.finding_id}>{finding.finding_id.slice(0, 12)}… · {label(finding.typology)} · {finding.severity} · {amount(finding.transaction.amount, finding.transaction.currency)}</option>)}</select></label>
        <label>Assign to (optional)<input value={openCaseAssignee} onChange={(event) => setOpenCaseAssignee(event.target.value)} maxLength={120} placeholder="Analyst name or label" /></label>
        <label>Opening note (optional)<input value={openCaseNote} onChange={(event) => setOpenCaseNote(event.target.value)} maxLength={4000} placeholder="Initial investigation context" /></label>
        <button className="primary-button" disabled={caseBusy || !openFindingId || candidateFindings.every((finding) => finding.finding_id !== openFindingId) || allCases.some((item) => item.finding_id === openFindingId)} onClick={() => void openCase(openFindingId, true)}>{caseBusy ? "Opening…" : "Open investigation"}</button>
      </div>
      {!candidateFindings.some((finding) => !allCases.some((item) => item.finding_id === finding.finding_id)) && <p className="form-hint">No unopened AML findings in the first 100 candidates. This selector is a convenience list, not a complete search.</p>}
    </section>
    <section className="panel aml-case-panel">
      <div className="panel-heading"><div><h2>Investigation cases</h2><p>{cases ? cases.total.toLocaleString() + " cases in this view" : "Loading case records"}</p></div><select aria-label="Filter investigation cases" value={caseStatusFilter} onChange={(event) => setCaseStatusFilter(event.target.value)}><option value="ALL">All statuses</option><option value="OPEN">Open</option><option value="UNDER_REVIEW">Under review</option><option value="CLOSED">Closed</option></select></div>
      {caseError && <div className="error-banner"><strong>Investigation action failed.</strong> {caseError}</div>}
      <div className="table-wrap"><table className="aml-table"><thead><tr><th>Finding</th><th>Typology</th><th>Severity</th><th>Assigned analyst</th><th>Status</th><th>Updated</th></tr></thead><tbody>
        {(cases?.items || []).map((item) => <tr key={item.investigation_id}><td><button className="transaction-link" onClick={() => void showCase(item)}>{item.finding_id.slice(0, 12)}…</button></td><td>{label(item.finding.typology)}</td><td>{item.finding.severity}</td><td>{item.assigned_to || "Unassigned"}</td><td><span className={"aml-severity severity-" + item.status.toLowerCase()}>{label(item.status)}</span></td><td className="date-cell">{dateText(item.updated_at_utc)}</td></tr>)}
        {!cases?.items.length && <tr><td colSpan={6} className="empty">No investigation cases for this filter</td></tr>}
      </tbody></table></div>
      {activeCase && <div className="aml-case-detail">
        <div className="panel-heading"><div><h2>Case workspace</h2><p>{activeCase.investigation_id}</p></div><button className="refresh-button" onClick={() => setActiveCase(null)}>Close</button></div>
        <div className="detail-summary"><div><span>Source finding</span><strong>{activeCase.finding_id.slice(0, 14)}…</strong></div><div><span>Status</span><strong>{label(activeCase.status)}</strong></div><div><span>Analyst</span><strong>{activeCase.assigned_to || "Unassigned"}</strong></div><div><span>Typology / severity</span><strong>{label(activeCase.finding.typology)} · {activeCase.finding.severity}</strong></div></div>
        <div className="aml-case-controls"><label>Assigned analyst<input value={caseAssignee} onChange={(event) => setCaseAssignee(event.target.value)} maxLength={120} placeholder="Analyst name or label" /></label><button className="refresh-button" disabled={caseBusy || activeCase.status === "CLOSED"} onClick={() => void updateCase({ assigned_to: caseAssignee.trim() || null })}>Save assignment</button>
          <label>Investigation note<textarea value={caseNote} onChange={(event) => setCaseNote(event.target.value)} maxLength={4000} rows={3} placeholder="Add an investigation note…" /></label><button className="refresh-button" disabled={caseBusy || !caseNote.trim()} onClick={() => void updateCase({ note: caseNote.trim() })}>Add note</button>
          <label>Case status<select value={activeCase.status} disabled={activeCase.status === "CLOSED"} onChange={(event) => void updateCase({ status: event.target.value })}><option value="OPEN">Open</option><option value="UNDER_REVIEW">Under review</option><option value="CLOSED">Closed</option></select></label>
        </div>
        <div className="aml-case-history"><h3>Audit history</h3>{activeCase.history.map((entry) => <article key={entry.history_id}><div><strong>{label(entry.action)}</strong><time>{dateText(entry.created_at_utc)}</time></div><p>Status: {label(entry.status)} · Analyst: {entry.assigned_to || "Unassigned"}</p>{entry.note && <blockquote>{entry.note}</blockquote>}</article>)}</div>
        <p className="notice">Closed cases cannot be reopened. Analyst names are free-text labels; this prototype does not authenticate users or enforce role-based access.</p>
      </div>}
    </section>


    </>}
    {activePage !== "investigations" && <p className="fraud-disclaimer">Important: these are synthetic, rule-based investigation leads. They are not confirmed money laundering, verified suspicious activity reports, or proof of criminal conduct. Inbox-to-ledger coverage measures event representation only; it is not detection recall or model accuracy.</p>}
    <footer>Sentinel · AML {activePage[0].toUpperCase() + activePage.slice(1)} <span>Local API · {API_BASE}</span></footer>
  </>;
}
