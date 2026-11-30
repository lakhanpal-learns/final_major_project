"use client";

import { useCallback, useEffect, useState } from "react";
import FraudWorkspace, { type FraudPage } from "./fraud-workspace";
import AMLWorkspace, { type AMLPage } from "./aml-workspace";
import AnalystWorkspace, { type AnalystPage } from "./analyst-workspace";

type Layer = {
  exists?: boolean;
  files?: number;
  rows?: number;
  bytes?: number;
  latest_file_modified_at_utc?: string | null;
};

type Partition = {
  topic: string;
  partition: number;
  bronze?: { rows?: number; min_offset?: number | null; max_offset?: number | null };
  silver?: { rows?: number; min_offset?: number | null; max_offset?: number | null };
  quarantine?: { rows?: number; min_offset?: number | null; max_offset?: number | null };
};

type Check = { name: string; passed: boolean; details?: Record<string, unknown> };

type StatusPayload = {
  status?: string;
  generated_at_utc?: string;
  layers?: Record<string, Layer>;
  partition_progress?: Partition[];
  gold_outputs_present?: string[];
  kafka?: { broker_connectivity?: string; consumer_group_lag?: string; note?: string };
  checks?: Check[];
};

type QualityPayload = {
  status?: string;
  generated_at_utc?: string;
  summary?: Record<string, unknown>;
  checks?: Check[];
};

type PolicyPayload = {
  execution_via_api?: boolean;
  recovery_command?: string;
  policy?: Record<string, unknown>;
  note?: string;
};

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");
const layerNames = ["bronze", "silver", "quarantine", "gold"];

function prettyBytes(value = 0) {
  if (value < 1024) return value + " B";
  if (value < 1024 * 1024) return (value / 1024).toFixed(1) + " KB";
  return (value / (1024 * 1024)).toFixed(2) + " MB";
}

function prettyLabel(value: string) {
  return value.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function timeLabel(value?: string | null) {
  if (!value) return "No file timestamp";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(API_BASE + path, { cache: "no-store" });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || path + " returned HTTP " + response.status);
  }
  return response.json() as Promise<T>;
}

export default function DashboardPage() {
  const [status, setStatus] = useState<StatusPayload | null>(null);
  const [quality, setQuality] = useState<QualityPayload | null>(null);
  const [policy, setPolicy] = useState<PolicyPayload | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [lastUpdated, setLastUpdated] = useState("");
  const [workspace, setWorkspace] = useState<"data-lake" | "fraud" | "aml" | "analyst">("data-lake");
  const [analystPage, setAnalystPage] = useState<AnalystPage>("overview");
  const [fraudPage, setFraudPage] = useState<FraudPage>("overview");
  const [fraudReviewTransaction, setFraudReviewTransaction] = useState<string | null>(null);
  const [amlPage, setAmlPage] = useState<AMLPage>("overview");
  const [amlReviewCaseId, setAmlReviewCaseId] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");
    const results = await Promise.allSettled([
      getJson<StatusPayload>("/data-lake/status"),
      getJson<QualityPayload>("/data-lake/quality"),
      getJson<PolicyPayload>("/data-lake/recovery-policy")
    ]);
    const failures: string[] = [];
    if (results[0].status === "fulfilled") setStatus(results[0].value);
    else failures.push("Status: " + String(results[0].reason));
    if (results[1].status === "fulfilled") setQuality(results[1].value);
    else failures.push("Quality: " + String(results[1].reason));
    if (results[2].status === "fulfilled") setPolicy(results[2].value);
    else failures.push("Recovery policy: " + String(results[2].reason));
    if (failures.length) setError(failures.join(" • "));
    setLastUpdated(new Date().toISOString());
    setLoading(false);
  }, []);

  useEffect(() => {
    if (workspace !== "data-lake") return;
    void refresh();
    const timer = window.setInterval(() => void refresh(), 60000);
    return () => window.clearInterval(timer);
  }, [refresh, workspace]);

  const layers = status?.layers || {};
  const checks = quality?.checks || status?.checks || [];
  const passedChecks = checks.filter((check) => check.passed).length;
  const totalChecks = checks.length;
  const totalRows = layerNames.reduce((sum, name) => sum + (layers[name]?.rows || 0), 0);

  return (
    <main className="shell">
      <aside className="sidebar">
        <div className="brand"><span className="brand-mark">S</span><span>sentinel<span className="brand-dot">.</span></span></div>
        <div className="side-label">WORKSPACES</div>
        <button className={"nav-item nav-button " + (workspace === "analyst" ? "active" : "muted")} onClick={() => setWorkspace("analyst")}><span className="nav-icon">⌕</span> Analyst workspace</button>
        {workspace === "analyst" && <div className="nav-children" aria-label="Analyst workspace pages">
          {([{id:"overview",label:"Overview",icon:"▦"},{id:"customers",label:"Customers",icon:"♙"},{id:"accounts",label:"Accounts",icon:"▤"},{id:"transactions",label:"Transactions",icon:"⇄"}] as {id:AnalystPage;label:string;icon:string}[]).map((item) => <button key={item.id} className={"nav-child " + (analystPage === item.id ? "active" : "")} onClick={() => { setWorkspace("analyst"); setAnalystPage(item.id); }}><span>{item.icon}</span>{item.label}</button>)}
        </div>}
        <button className={"nav-item nav-button " + (workspace === "fraud" ? "active" : "muted")} onClick={() => setWorkspace("fraud")}><span className="nav-icon">⌁</span> Fraud workspace</button>
        {workspace === "fraud" && <div className="nav-children" aria-label="Fraud workspace pages">
          {([{id:"overview",label:"Overview",icon:"▦"},{id:"monitoring",label:"Monitoring",icon:"⌁"},{id:"investigations",label:"Investigations",icon:"◎"}] as {id:FraudPage;label:string;icon:string}[]).map((item) => <button key={item.id} className={"nav-child " + (fraudPage === item.id ? "active" : "")} onClick={() => { setWorkspace("fraud"); setFraudPage(item.id); }}><span>{item.icon}</span>{item.label}</button>)}
        </div>}
        <button className={"nav-item nav-button " + (workspace === "aml" ? "active" : "muted")} onClick={() => setWorkspace("aml")}><span className="nav-icon">⌘</span> AML workspace</button>
        {workspace === "aml" && <div className="nav-children" aria-label="AML workspace pages">
          {([{id:"overview",label:"Overview",icon:"▦"},{id:"monitoring",label:"Monitoring",icon:"⌁"},{id:"investigations",label:"Investigations",icon:"◎"}] as {id:AMLPage;label:string;icon:string}[]).map((item) => <button key={item.id} className={"nav-child " + (amlPage === item.id ? "active" : "")} onClick={() => { setWorkspace("aml"); setAmlPage(item.id); }}><span>{item.icon}</span>{item.label}</button>)}
        </div>}
        <div className="side-label">MONITORING</div>
        <button className={"nav-item nav-button " + (workspace === "data-lake" ? "active" : "muted")} onClick={() => setWorkspace("data-lake")}><span className="nav-icon">▦</span> Data lake</button>
<div className="side-bottom">
          <span className="live-dot" /> Local environment
          <small>Banking intelligence platform</small>
        </div>
      </aside>

      <section className="main-area">
        <header className="topbar">
          <div className="breadcrumb">Sentinel <span>/</span> {workspace === "analyst" || workspace === "fraud" || workspace === "aml" ? "Workspaces" : "Monitoring"} <span>/</span> <strong>{workspace === "analyst" ? "Analyst / " + analystPage[0].toUpperCase() + analystPage.slice(1) : workspace === "fraud" ? "Fraud / " + fraudPage[0].toUpperCase() + fraudPage.slice(1) : workspace === "data-lake" ? "Data lake" : "AML / " + amlPage[0].toUpperCase() + amlPage.slice(1)}</strong></div>
          <div className="top-actions"><span className="environment">LOCAL · SYNTHETIC DATA</span>{workspace === "data-lake" && <button className="refresh-button" onClick={() => void refresh()} disabled={loading}>{loading ? "Refreshing…" : "↻ Refresh"}</button>}</div>
        </header>

        <div className="content">
          {workspace === "analyst" ? <AnalystWorkspace key={analystPage} activePage={analystPage} /> : workspace === "fraud" ? <FraudWorkspace key={fraudPage} activePage={fraudPage} reviewTransactionId={fraudReviewTransaction} onReviewTransaction={(transactionId) => { setFraudReviewTransaction(transactionId); setFraudPage("investigations"); }} /> : workspace === "aml" ? <AMLWorkspace key={amlPage} activePage={amlPage} initialCaseId={amlReviewCaseId} onOpenInvestigation={(investigationId) => { setAmlReviewCaseId(investigationId); setAmlPage("investigations"); }} /> : <>
          <div className="page-heading">
            <div><div className="eyebrow">PLATFORM OPERATIONS</div><h1>Data lake overview</h1><p>Monitor storage layers, source coverage and data quality reconciliation.</p></div>
            <div className="updated">Last checked <strong>{lastUpdated ? new Date(lastUpdated).toLocaleTimeString() : "—"}</strong></div>
          </div>

          {error && <div className="error-banner"><strong>Some API requests failed.</strong> {error}</div>}

          <div className="status-strip">
            <div className="status-main"><span className={status?.status === "HEALTHY" ? "status-dot good" : "status-dot warn"} /> <div><strong>{status?.status || (loading ? "Checking status" : "Unavailable")}</strong><small>Data lake filesystem status</small></div></div>
            <div className="status-meta"><span>Quality result</span><strong>{quality?.status || "—"}</strong></div>
            <div className="status-meta"><span>Quality checks</span><strong>{totalChecks ? passedChecks + " / " + totalChecks + " passed" : "—"}</strong></div>
          </div>

          <div className="section-title"><div><h2>Storage layers</h2><p>Parquet files currently visible to the API</p></div><span className="subtle-total">{totalRows.toLocaleString()} layer rows (not deduplicated)</span></div>
          <div className="layer-grid">
            {layerNames.map((name) => {
              const layer = layers[name] || {};
              return <article className="layer-card" key={name}>
                <div className="card-top"><span className={"layer-symbol " + name}>{name === "bronze" ? "B" : name === "silver" ? "S" : name === "gold" ? "G" : "Q"}</span><span className={layer.exists ? "tag tag-good" : "tag tag-muted"}>{layer.exists ? "AVAILABLE" : "MISSING"}</span></div>
                <h3>{prettyLabel(name)}</h3>
                <div className="layer-number">{(layer.rows || 0).toLocaleString()}<span> rows</span></div>
                <div className="layer-stats"><span>{layer.files ?? 0} files</span><span>{prettyBytes(layer.bytes)}</span></div>
                <div className="layer-time">Updated {timeLabel(layer.latest_file_modified_at_utc)}</div>
              </article>;
            })}
          </div>

          <div className="two-column">
            <section className="panel">
              <div className="panel-heading"><div><h2>Partition progress</h2><p>Kafka source offsets represented across layers</p></div><span className="panel-count">{status?.partition_progress?.length || 0} partitions</span></div>
              <div className="table-wrap"><table><thead><tr><th>Partition</th><th>Bronze</th><th>Silver</th><th>Quarantine</th><th>Offset range</th></tr></thead>
                <tbody>{(status?.partition_progress || []).map((item) => <tr key={item.topic + item.partition}><td><strong>{item.partition}</strong><small>{item.topic}</small></td><td>{item.bronze?.rows ?? 0}</td><td>{item.silver?.rows ?? 0}</td><td>{item.quarantine?.rows ?? 0}</td><td className="offset">{item.bronze?.min_offset ?? "—"} – {item.bronze?.max_offset ?? "—"}</td></tr>)}
                {!status?.partition_progress?.length && <tr><td colSpan={5} className="empty">{loading ? "Loading partition data…" : "No partition data available"}</td></tr>}</tbody>
              </table></div>
            </section>

            <section className="panel">
              <div className="panel-heading"><div><h2>Data quality</h2><p>Latest cross-layer reconciliation</p></div><span className={quality?.status === "PASS" ? "tag tag-good" : "tag tag-muted"}>{quality?.status || "UNKNOWN"}</span></div>
              <div className="check-list">
                {checks.map((check) => <div className="check-row" key={check.name}><span className={check.passed ? "check-icon pass" : "check-icon fail"}>{check.passed ? "✓" : "!"}</span><span>{prettyLabel(check.name)}</span><strong>{check.passed ? "PASS" : "FAIL"}</strong></div>)}
                {!checks.length && <div className="empty">{loading ? "Loading quality checks…" : "No quality checks returned"}</div>}
              </div>
              <div className="gold-outputs"><strong>Gold outputs</strong>{(status?.gold_outputs_present || []).map((file) => <span key={file}>✓ {file}</span>)}</div>
            </section>
          </div>

          <section className="panel infra-panel">
            <div className="panel-heading"><div><h2>Streaming infrastructure</h2><p>Values reported by the current data-lake status API</p></div><span className="tag tag-muted">PARTIAL VISIBILITY</span></div>
            <div className="infra-grid">
              <div><span>Kafka broker connectivity</span><strong>{status?.kafka?.broker_connectivity || "—"}</strong></div>
              <div><span>Consumer group lag</span><strong>{status?.kafka?.consumer_group_lag || "—"}</strong></div>
              <div><span>Recovery via API</span><strong>{policy?.execution_via_api === false ? "DISABLED" : "—"}</strong></div>
            </div>
            <p className="notice">Kafka connectivity and consumer lag are not measured by this endpoint. “NOT_CHECKED” and “NOT_MEASURED” are intentional, not evidence of a healthy Kafka broker or zero lag.</p>
            {policy?.recovery_command && <p className="recovery-note">Operator recovery command: <code>{policy.recovery_command}</code>. Recovery is intentionally not exposed as an API action.</p>}
          </section>

          <footer>Sentinel · Data Lake Monitoring <span>Auto-refresh every 60 seconds · API: {API_BASE}</span></footer>
          </>}
        </div>
      </section>
    </main>
  );
}
