"use client";

import { useCallback, useEffect, useState } from "react";

export type MonitoringPage = "overview" | "pipeline" | "infrastructure" | "data-model";

type Health = { status?: string; service?: string; version?: string };
type Simulation = { state?: string; transactions_per_second?: number; generated_transactions?: number; last_error?: string | null };
type Layer = { exists?: boolean; files?: number; rows?: number; bytes?: number; latest_file_modified_at_utc?: string | null };
type Partition = { topic: string; partition: number; bronze?: { rows?: number; min_offset?: number | null; max_offset?: number | null }; silver?: { rows?: number; min_offset?: number | null; max_offset?: number | null }; quarantine?: { rows?: number; min_offset?: number | null; max_offset?: number | null } };
type Check = { name: string; passed: boolean; details?: Record<string, unknown> };
type LakeStatus = { status?: string; generated_at_utc?: string; layers?: Record<string, Layer>; partition_progress?: Partition[]; gold_outputs_present?: string[]; kafka?: { broker_connectivity?: string; consumer_group_lag?: string; note?: string }; checks?: Check[] };
type Quality = { status?: string; generated_at_utc?: string; summary?: Record<string, unknown>; checks?: Check[] };
type Policy = { execution_via_api?: boolean; recovery_command?: string; policy?: Record<string, unknown>; note?: string };
type AnalystOverview = { customer_count?: number; account_count?: number; transaction_count?: number };
type FraudSummary = { prediction_count?: number; predicted_fraud_count?: number; predicted_not_fraud_count?: number; average_fraud_probability?: number | null; last_prediction_at_utc?: string | null; latest_model_version?: string | null; latest_decision_threshold?: number | null };
type AMLSummary = { rule_version?: string; finding_count?: number; typology_counts?: Record<string, number>; severity_counts?: Record<string, number>; aml_inbox_event_count?: number; ledger_transaction_count?: number; inbox_to_ledger_coverage?: number; latest_finding_at_utc?: string | null };

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");
const layerNames = ["bronze", "silver", "quarantine", "gold"];

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(API_BASE + path, { cache: "no-store" });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || path + " returned HTTP " + response.status);
  }
  return response.json() as Promise<T>;
}

function label(value: string) {
  return value.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}
function bytes(value = 0) {
  if (value < 1024) return value + " B";
  if (value < 1024 * 1024) return (value / 1024).toFixed(1) + " KB";
  return (value / (1024 * 1024)).toFixed(2) + " MB";
}
function dateLabel(value?: string | null) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}
function percent(value?: number | null) {
  return value == null ? "—" : (value * 100).toFixed(1) + "%";
}
function Metric({ title, value, detail, state }: { title: string; value: string; detail: string; state?: "good" | "warn" | "bad" | "neutral" }) {
  return <article className="monitor-metric"><span>{title}</span><strong className={state ? "metric-" + state : ""}>{value}</strong><small>{detail}</small></article>;
}
function StateTag({ value, good }: { value: string; good?: boolean }) {
  return <span className={"tag " + (good ? "tag-good" : "tag-muted")}>{value}</span>;
}
function Unavailable({ children = "Not measured by the current API" }: { children?: string }) {
  return <span className="monitor-unavailable">{children}</span>;
}

export default function MonitoringWorkspace({ activePage }: { activePage: MonitoringPage }) {
  const [health, setHealth] = useState<Health | null>(null);
  const [simulation, setSimulation] = useState<Simulation | null>(null);
  const [lake, setLake] = useState<LakeStatus | null>(null);
  const [quality, setQuality] = useState<Quality | null>(null);
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [analyst, setAnalyst] = useState<AnalystOverview | null>(null);
  const [fraud, setFraud] = useState<FraudSummary | null>(null);
  const [aml, setAml] = useState<AMLSummary | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    const jobs: { name: string; request: () => Promise<unknown>; save: (value: unknown) => void }[] = [];
    if (activePage === "overview") {
      jobs.push(
        { name: "API health", request: () => getJson<Health>("/health"), save: (value) => setHealth(value as Health) },
        { name: "Simulation worker", request: () => getJson<Simulation>("/simulation/status"), save: (value) => setSimulation(value as Simulation) },
        { name: "Data lake status", request: () => getJson<LakeStatus>("/data-lake/status"), save: (value) => setLake(value as LakeStatus) },
        { name: "Data quality", request: () => getJson<Quality>("/data-lake/quality"), save: (value) => setQuality(value as Quality) },
        { name: "PostgreSQL read path", request: () => getJson<AnalystOverview>("/analyst/overview"), save: (value) => setAnalyst(value as AnalystOverview) },
        { name: "Fraud summary", request: () => getJson<FraudSummary>("/fraud/summary"), save: (value) => setFraud(value as FraudSummary) },
        { name: "AML summary", request: () => getJson<AMLSummary>("/aml/summary?rule_version=aml_rules_v3"), save: (value) => setAml(value as AMLSummary) }
      );
    } else if (activePage === "pipeline") {
      jobs.push(
        { name: "Simulation worker", request: () => getJson<Simulation>("/simulation/status"), save: (value) => setSimulation(value as Simulation) },
        { name: "Data lake status", request: () => getJson<LakeStatus>("/data-lake/status"), save: (value) => setLake(value as LakeStatus) },
        { name: "PostgreSQL read path", request: () => getJson<AnalystOverview>("/analyst/overview"), save: (value) => setAnalyst(value as AnalystOverview) },
        { name: "Fraud summary", request: () => getJson<FraudSummary>("/fraud/summary"), save: (value) => setFraud(value as FraudSummary) },
        { name: "AML summary", request: () => getJson<AMLSummary>("/aml/summary?rule_version=aml_rules_v3"), save: (value) => setAml(value as AMLSummary) }
      );
    } else if (activePage === "infrastructure") {
      jobs.push(
        { name: "API health", request: () => getJson<Health>("/health"), save: (value) => setHealth(value as Health) },
        { name: "Simulation worker", request: () => getJson<Simulation>("/simulation/status"), save: (value) => setSimulation(value as Simulation) },
        { name: "Data lake status", request: () => getJson<LakeStatus>("/data-lake/status"), save: (value) => setLake(value as LakeStatus) },
        { name: "PostgreSQL read path", request: () => getJson<AnalystOverview>("/analyst/overview"), save: (value) => setAnalyst(value as AnalystOverview) }
      );
    } else {
      jobs.push(
        { name: "Data lake status", request: () => getJson<LakeStatus>("/data-lake/status"), save: (value) => setLake(value as LakeStatus) },
        { name: "Data quality", request: () => getJson<Quality>("/data-lake/quality"), save: (value) => setQuality(value as Quality) },
        { name: "Recovery policy", request: () => getJson<Policy>("/data-lake/recovery-policy"), save: (value) => setPolicy(value as Policy) },
        { name: "Fraud summary", request: () => getJson<FraudSummary>("/fraud/summary"), save: (value) => setFraud(value as FraudSummary) },
        { name: "AML summary", request: () => getJson<AMLSummary>("/aml/summary?rule_version=aml_rules_v3"), save: (value) => setAml(value as AMLSummary) }
      );
    }
    const results = await Promise.allSettled(jobs.map((job) => job.request()));
    const nextErrors: Record<string, string> = {};
    results.forEach((result, index) => {
      if (result.status === "fulfilled") {
        jobs[index].save(result.value);
      } else {
        nextErrors[jobs[index].name] = result.reason instanceof Error ? result.reason.message : String(result.reason);
      }
    });
    setErrors(nextErrors);
    setUpdatedAt(new Date().toISOString());
    setLoading(false);
  }, [activePage]);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), 60000);
    return () => window.clearInterval(timer);
  }, [refresh, activePage]);

  const layers = lake?.layers || {};
  const checks = quality?.checks || lake?.checks || [];
  const passedChecks = checks.filter((item) => item.passed).length;
  const totalRows = layerNames.reduce((sum, name) => sum + (layers[name]?.rows || 0), 0);
  const apiAvailable = health?.status === "ok";
  const databaseAvailable = analyst !== null;
  const generatorState = simulation?.state || "UNAVAILABLE";
  const pageTitle: Record<MonitoringPage, string> = {
    overview: "System overview",
    pipeline: "Pipeline monitoring",
    infrastructure: "Infrastructure monitoring",
    "data-model": "Data & model monitoring"
  };
  const pageDescription: Record<MonitoringPage, string> = {
    overview: "A compact operational view across Sentinel services and processing domains.",
    pipeline: "Follow the transaction path and distinguish verified checkpoints from uninstrumented stages.",
    infrastructure: "Inspect API, database read-path, Kafka visibility and the local generator process.",
    "data-model": "Monitor data lake layers, reconciliation, persisted fraud predictions and AML rule findings."
  };

  return <>
    <div className="page-heading">
      <div><div className="eyebrow">MONITORING WORKSPACE</div><h1>{pageTitle[activePage]}</h1><p>{pageDescription[activePage]}</p></div>
      <div className="monitor-heading-actions"><span className="updated">Last checked <strong>{dateLabel(updatedAt)}</strong></span><button className="refresh-button" onClick={() => void refresh()} disabled={loading}>{loading ? "Refreshing…" : "↻ Refresh"}</button></div>
    </div>

    {Object.keys(errors).length > 0 && <div className="error-banner"><strong>Some monitoring sources are unavailable.</strong> {Object.keys(errors).join(" · ")}. Individual sections below retain their unavailable state.</div>}

    {activePage === "overview" && <>
      <div className="monitor-status-strip">
        <div><span className={"status-dot " + (apiAvailable ? "" : "warn")} /><strong>{apiAvailable ? "API responding" : "API status unavailable"}</strong><small>/health process check</small></div>
        <div><span className={"status-dot " + (databaseAvailable ? "" : "warn")} /><strong>{databaseAvailable ? "Database read succeeded" : "Database read unavailable"}</strong><small>Analyst overview query</small></div>
        <div><span className={"status-dot " + (lake?.status === "HEALTHY" ? "" : "warn")} /><strong>{lake?.status || "Data lake unknown"}</strong><small>Filesystem inspection result</small></div>
      </div>
      <div className="section-title"><div><h2>Operational checkpoints</h2><p>Only values returned by current APIs are displayed as measured</p></div></div>
      <div className="monitor-metric-grid">
        <Metric title="API service" value={health?.status?.toUpperCase() || "UNAVAILABLE"} detail={health ? health.service + " · v" + health.version : "Health endpoint not responding"} state={apiAvailable ? "good" : "bad"} />
        <Metric title="PostgreSQL read path" value={databaseAvailable ? "REACHABLE" : "UNAVAILABLE"} detail={analyst ? (analyst.transaction_count ?? 0).toLocaleString() + " ledger transactions" : "Database-backed overview query"} state={databaseAvailable ? "good" : "bad"} />
        <Metric title="Synthetic generator" value={generatorState.toUpperCase()} detail={simulation ? (simulation.transactions_per_second ?? "—") + " configured tx/s · " + (simulation.generated_transactions ?? 0) + " generated in this process" : "Worker status unavailable"} state={generatorState === "running" ? "good" : "neutral"} />
        <Metric title="Kafka broker" value={lake?.kafka?.broker_connectivity || "NOT MEASURED"} detail="Broker connectivity is not actively probed by this API" state="neutral" />
        <Metric title="Consumer lag" value={lake?.kafka?.consumer_group_lag || "NOT MEASURED"} detail="No live consumer-lag measurement is exposed" state="neutral" />
        <Metric title="Data lake" value={lake?.status || "UNAVAILABLE"} detail={totalRows.toLocaleString() + " rows across reported layers"} state={lake?.status === "HEALTHY" ? "good" : "neutral"} />
        <Metric title="Data quality" value={quality?.status || "UNAVAILABLE"} detail={checks.length ? passedChecks + " / " + checks.length + " checks passed" : "Cross-layer reconciliation status"} state={quality?.status === "PASS" ? "good" : "neutral"} />
        <Metric title="Fraud predictions" value={fraud ? (fraud.prediction_count ?? 0).toLocaleString() : "UNAVAILABLE"} detail={fraud?.latest_model_version || "Persisted model output summary"} />
        <Metric title="AML V3 findings" value={aml ? (aml.finding_count ?? 0).toLocaleString() : "UNAVAILABLE"} detail="Synthetic rule-based review leads; not confirmed laundering" />
      </div>
      <section className="panel monitor-panel">
        <div className="panel-heading"><div><h2>Attention points</h2><p>Visibility gaps are shown explicitly, not marked healthy</p></div><StateTag value="OBSERVABILITY LIMITS" /></div>
        <div className="monitor-list">
          <div><strong>Kafka and consumer processing</strong><span>Broker reachability and consumer lag are not measured by the current status API.</span></div>
          <div><strong>Outbox publisher</strong><span>Publisher throughput, retry count and oldest pending event age are not exposed.</span></div>
          <div><strong>End-to-end latency</strong><span>No correlated timestamps currently measure generator-to-consumer processing latency.</span></div>
        </div>
      </section>
    </>}

    {activePage === "pipeline" && <>
      <section className="panel monitor-panel">
        <div className="panel-heading"><div><h2>Transaction processing path</h2><p>Current evidence at each stage; unmeasured stages remain unverified</p></div><StateTag value="PARTIAL VISIBILITY" /></div>
        <div className="pipeline-grid">
          <div><span className="pipeline-step">01</span><strong>Synthetic generator</strong><b>{simulation?.state?.toUpperCase() || "UNAVAILABLE"}</b><small>{simulation ? (simulation.generated_transactions ?? 0).toLocaleString() + " generated in this API process" : "Worker state unavailable"}</small></div>
          <div><span className="pipeline-step">02</span><strong>PostgreSQL ledger</strong><b>{analyst ? "QUERY SUCCESS" : "UNAVAILABLE"}</b><small>{analyst ? (analyst.transaction_count ?? 0).toLocaleString() + " persisted transactions" : "Database-backed query did not succeed"}</small></div>
          <div><span className="pipeline-step">03</span><strong>Transactional outbox</strong><b>NOT MEASURED</b><small>Pending count, publish rate and retry metrics are not exposed</small></div>
          <div><span className="pipeline-step">04</span><strong>Kafka broker / topic</strong><b>{lake?.kafka?.broker_connectivity || "NOT MEASURED"}</b><small>Current status payload does not perform a live broker probe</small></div>
          <div><span className="pipeline-step">05</span><strong>Fraud inference</strong><b>{fraud ? "PERSISTED OUTPUTS" : "UNAVAILABLE"}</b><small>{fraud ? (fraud.prediction_count ?? 0).toLocaleString() + " predictions stored" : "Fraud summary unavailable"}</small></div>
          <div><span className="pipeline-step">06</span><strong>AML processing</strong><b>{aml ? "PERSISTED FINDINGS" : "UNAVAILABLE"}</b><small>{aml ? (aml.finding_count ?? 0).toLocaleString() + " AML V3 findings stored" : "AML summary unavailable"}</small></div>
          <div><span className="pipeline-step">07</span><strong>Data lake ingestion</strong><b>{lake ? lake.status || "STATUS UNKNOWN" : "UNAVAILABLE"}</b><small>{totalRows.toLocaleString()} rows reported across Bronze, Silver, quarantine and Gold</small></div>
        </div>
      </section>
      <section className="panel monitor-panel">
        <div className="panel-heading"><div><h2>Event-to-lake evidence</h2><p>Partition offsets and persisted rows returned by the data lake inspector</p></div><span className="panel-count">{lake?.partition_progress?.length || 0} partitions reported</span></div>
        <div className="table-wrap"><table><thead><tr><th>Topic / partition</th><th>Bronze rows</th><th>Silver rows</th><th>Quarantine rows</th><th>Bronze offset range</th></tr></thead><tbody>
          {(lake?.partition_progress || []).map((item) => <tr key={item.topic + item.partition}><td><strong>{item.topic}</strong><small>Partition {item.partition}</small></td><td>{item.bronze?.rows ?? "—"}</td><td>{item.silver?.rows ?? "—"}</td><td>{item.quarantine?.rows ?? "—"}</td><td>{item.bronze?.min_offset ?? "—"} – {item.bronze?.max_offset ?? "—"}</td></tr>)}
          {!lake?.partition_progress?.length && <tr><td colSpan={5} className="empty">{loading ? "Loading partition evidence…" : "No partition evidence returned"}</td></tr>}
        </tbody></table></div>
      </section>
      <p className="notice">A persisted prediction or finding count proves that outputs exist; it does not prove current consumer health, complete event delivery or zero processing lag.</p>
    </>}

    {activePage === "infrastructure" && <>
      <div className="monitor-metric-grid">
        <Metric title="FastAPI process" value={apiAvailable ? "RESPONDING" : "UNAVAILABLE"} detail={health ? health.service + " · version " + health.version : "GET /health"} state={apiAvailable ? "good" : "bad"} />
        <Metric title="PostgreSQL" value={databaseAvailable ? "READ QUERY SUCCESS" : "NOT VERIFIED"} detail="Based on the analyst overview database query" state={databaseAvailable ? "good" : "neutral"} />
        <Metric title="Kafka broker" value={lake?.kafka?.broker_connectivity || "NOT MEASURED"} detail="No active broker health probe exposed" />
        <Metric title="Kafka consumer lag" value={lake?.kafka?.consumer_group_lag || "NOT MEASURED"} detail="No live lag metric exposed" />
        <Metric title="Generator worker" value={generatorState.toUpperCase()} detail={simulation?.last_error ? "Last error: " + simulation.last_error : "Process-local worker state"} state={generatorState === "running" ? "good" : "neutral"} />
        <Metric title="Data lake filesystem" value={lake?.status || "UNAVAILABLE"} detail="Filesystem-backed layer inspection" state={lake?.status === "HEALTHY" ? "good" : "neutral"} />
      </div>
      <section className="panel monitor-panel">
        <div className="panel-heading"><div><h2>Infrastructure measurement boundaries</h2><p>What the current implementation can and cannot prove</p></div><StateTag value="NO FABRICATED HEALTH" /></div>
        <div className="monitor-list">
          <div><strong>API</strong><span>GET /health confirms the FastAPI process responds; it does not test every dependency.</span></div>
          <div><strong>PostgreSQL</strong><span>A successful analyst overview query confirms that this database-backed read path worked at check time. It is not a continuous database uptime monitor.</span></div>
          <div><strong>Kafka</strong><span>Broker connectivity and consumer lag are not currently instrumented in the monitoring API.</span></div>
          <div><strong>Host resources</strong><span>CPU, memory, disk pressure, container restarts and network health are not collected.</span></div>
        </div>
      </section>
    </>}

    {activePage === "data-model" && <>
      <div className="section-title"><div><h2>Data lake storage layers</h2><p>Parquet files currently visible to the filesystem inspection API</p></div><span className="subtle-total">{totalRows.toLocaleString()} layer rows (not deduplicated)</span></div>
      <div className="layer-grid">
        {layerNames.map((name) => {
          const layer = layers[name] || {};
          return <article className="layer-card" key={name}>
            <div className="card-top"><span className={"layer-symbol " + name}>{name === "bronze" ? "B" : name === "silver" ? "S" : name === "gold" ? "G" : "Q"}</span><StateTag value={layer.exists ? "AVAILABLE" : "MISSING"} good={Boolean(layer.exists)} /></div>
            <h3>{label(name)}</h3><div className="layer-number">{(layer.rows || 0).toLocaleString()}<span> rows</span></div>
            <div className="layer-stats"><span>{layer.files ?? 0} files</span><span>{bytes(layer.bytes)}</span></div>
            <div className="layer-time">Updated {dateLabel(layer.latest_file_modified_at_utc)}</div>
          </article>;
        })}
      </div>
      <div className="two-column">
        <section className="panel">
          <div className="panel-heading"><div><h2>Data quality & reconciliation</h2><p>Latest cross-layer checks</p></div><StateTag value={quality?.status || "UNKNOWN"} good={quality?.status === "PASS"} /></div>
          <div className="monitor-quality-summary"><strong>{checks.length ? passedChecks + " / " + checks.length : "—"}</strong><span>checks passed</span></div>
          <div className="check-list">{checks.map((item) => <div className="check-row" key={item.name}><span className={"check-icon " + (item.passed ? "pass" : "fail")}>{item.passed ? "✓" : "!"}</span><span>{label(item.name)}</span><strong>{item.passed ? "PASS" : "FAIL"}</strong></div>)}{!checks.length && <div className="empty">{loading ? "Loading quality checks…" : "No quality checks returned"}</div>}</div>
          <div className="gold-outputs"><strong>Gold outputs</strong>{(lake?.gold_outputs_present || []).map((file) => <span key={file}>✓ {file}</span>)}{!lake?.gold_outputs_present?.length && <Unavailable />}</div>
        </section>
        <section className="panel">
          <div className="panel-heading"><div><h2>Fraud model outputs</h2><p>Persisted model decisions, not confirmed outcomes</p></div><StateTag value={fraud?.latest_model_version || "MODEL UNKNOWN"} /></div>
          <div className="model-stat-grid"><Metric title="Predictions" value={fraud ? (fraud.prediction_count ?? 0).toLocaleString() : "—"} detail="Persisted outputs" /><Metric title="Predicted fraud" value={fraud ? (fraud.predicted_fraud_count ?? 0).toLocaleString() : "—"} detail="Above decision threshold" /><Metric title="Average score" value={percent(fraud?.average_fraud_probability)} detail="Across stored predictions" /><Metric title="Decision threshold" value={percent(fraud?.latest_decision_threshold)} detail="Latest stored prediction" /></div>
          <p className="notice">These are model decisions on synthetic data. They are not verified fraud labels or calibrated real-world probabilities.</p>
        </section>
      </div>
      <section className="panel monitor-panel">
        <div className="panel-heading"><div><h2>AML rule findings</h2><p>Frozen AML V3 rule output summary</p></div><StateTag value={aml?.rule_version || "RULE VERSION UNKNOWN"} /></div>
        <div className="monitor-metric-grid compact">
          <Metric title="Findings" value={aml ? (aml.finding_count ?? 0).toLocaleString() : "—"} detail="Persisted AML V3 findings" />
          <Metric title="High severity" value={aml ? (aml.severity_counts?.HIGH ?? 0).toLocaleString() : "—"} detail="Rule-assigned severity" />
          <Metric title="Medium severity" value={aml ? (aml.severity_counts?.MEDIUM ?? 0).toLocaleString() : "—"} detail="Rule-assigned severity" />
          <Metric title="Inbox / ledger coverage" value={percent(aml?.inbox_to_ledger_coverage)} detail="Inbox event count divided by ledger transaction count" />
        </div>
        <div className="typology-grid">{Object.entries(aml?.typology_counts || {}).map(([name, count]) => <div key={name}><span>{label(name)}</span><strong>{count.toLocaleString()}</strong></div>)}</div>
        <p className="notice">Inbox-to-ledger coverage is an event persistence/reconciliation ratio. It is not AML detection recall, precision or model accuracy. Findings are synthetic investigation leads, not confirmed money laundering.</p>
      </section>
      <section className="panel monitor-panel">
        <div className="panel-heading"><div><h2>Data lake recovery safeguards</h2><p>Read-only policy information; this page cannot trigger recovery</p></div><StateTag value={policy?.execution_via_api === false ? "CLI ONLY" : "POLICY UNKNOWN"} /></div>
        <div className="monitor-list"><div><strong>Recovery command</strong><span><code>{policy?.recovery_command || "Unavailable"}</code></span></div><div><strong>Execution via API</strong><span>{policy?.execution_via_api === false ? "Disabled by design" : "Not confirmed"}</span></div><div><strong>Data safety</strong><span>Bronze sources are preserved; automatic file deletion is disabled by policy.</span></div></div>
        <p className="recovery-note">{policy?.note || "Recovery policy endpoint unavailable."}</p>
      </section>
    </>}

    <footer>Sentinel · Monitoring Workspace <span>Auto-refresh every 60 seconds · API: {API_BASE}</span></footer>
  </>;
}
