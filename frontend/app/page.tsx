"use client";

import { useState } from "react";
import FraudWorkspace, { type FraudPage } from "./fraud-workspace";
import AMLWorkspace, { type AMLPage } from "./aml-workspace";
import AnalystWorkspace, { type AnalystPage } from "./analyst-workspace";
import MonitoringWorkspace, { type MonitoringPage } from "./monitoring-workspace";

type Workspace = "monitoring" | "analyst" | "fraud" | "aml";

const monitoringPages: { id: MonitoringPage; label: string; icon: string }[] = [
  { id: "overview", label: "System Overview", icon: "▦" },
  { id: "pipeline", label: "Pipeline Monitoring", icon: "⇢" },
  { id: "infrastructure", label: "Infrastructure", icon: "⌘" },
  { id: "data-model", label: "Data & Model", icon: "◫" }
];

export default function DashboardPage() {
  const [workspace, setWorkspace] = useState<Workspace>("monitoring");
  const [monitoringPage, setMonitoringPage] = useState<MonitoringPage>("overview");
  const [analystPage, setAnalystPage] = useState<AnalystPage>("overview");
  const [fraudPage, setFraudPage] = useState<FraudPage>("overview");
  const [fraudReviewTransaction, setFraudReviewTransaction] = useState<string | null>(null);
  const [amlPage, setAmlPage] = useState<AMLPage>("overview");
  const [amlReviewCaseId, setAmlReviewCaseId] = useState<string | null>(null);

  const openWorkspace = (next: Workspace) => setWorkspace(next);
  const workspaceName = workspace === "monitoring" ? "Monitoring" : workspace === "analyst" ? "Analyst" : workspace === "fraud" ? "Fraud" : "AML";
  const childName = workspace === "monitoring"
    ? monitoringPages.find((item) => item.id === monitoringPage)?.label || "System Overview"
    : workspace === "analyst" ? label(analystPage)
    : workspace === "fraud" ? label(fraudPage)
    : label(amlPage);

  return (
    <main className="shell">
      <aside className="sidebar">
        <div className="brand"><span className="brand-mark">S</span><span>sentinel<span className="brand-dot">.</span></span></div>
        <div className="side-label">WORKSPACES</div>

        <button className={"nav-item nav-button " + (workspace === "monitoring" ? "active" : "muted")} onClick={() => openWorkspace("monitoring")}><span className="nav-icon">⌁</span> Monitoring workspace</button>
        {workspace === "monitoring" && <div className="nav-children" aria-label="Monitoring workspace pages">
          {monitoringPages.map((item) => <button key={item.id} className={"nav-child " + (monitoringPage === item.id ? "active" : "")} onClick={() => { setWorkspace("monitoring"); setMonitoringPage(item.id); }}><span>{item.icon}</span>{item.label}</button>)}
        </div>}

        <button className={"nav-item nav-button " + (workspace === "analyst" ? "active" : "muted")} onClick={() => openWorkspace("analyst")}><span className="nav-icon">⌕</span> Analyst workspace</button>
        {workspace === "analyst" && <div className="nav-children" aria-label="Analyst workspace pages">
          {([{id:"overview",label:"Overview",icon:"▦"},{id:"customers",label:"Customers",icon:"♙"},{id:"accounts",label:"Accounts",icon:"▤"},{id:"transactions",label:"Transactions",icon:"⇄"}] as {id:AnalystPage;label:string;icon:string}[]).map((item) => <button key={item.id} className={"nav-child " + (analystPage === item.id ? "active" : "")} onClick={() => { setWorkspace("analyst"); setAnalystPage(item.id); }}><span>{item.icon}</span>{item.label}</button>)}
        </div>}

        <button className={"nav-item nav-button " + (workspace === "fraud" ? "active" : "muted")} onClick={() => openWorkspace("fraud")}><span className="nav-icon">⌁</span> Fraud workspace</button>
        {workspace === "fraud" && <div className="nav-children" aria-label="Fraud workspace pages">
          {([{id:"overview",label:"Overview",icon:"▦"},{id:"monitoring",label:"Monitoring",icon:"⌁"},{id:"investigations",label:"Investigations",icon:"◎"}] as {id:FraudPage;label:string;icon:string}[]).map((item) => <button key={item.id} className={"nav-child " + (fraudPage === item.id ? "active" : "")} onClick={() => { setWorkspace("fraud"); setFraudPage(item.id); }}><span>{item.icon}</span>{item.label}</button>)}
        </div>}

        <button className={"nav-item nav-button " + (workspace === "aml" ? "active" : "muted")} onClick={() => openWorkspace("aml")}><span className="nav-icon">⌘</span> AML workspace</button>
        {workspace === "aml" && <div className="nav-children" aria-label="AML workspace pages">
          {([{id:"overview",label:"Overview",icon:"▦"},{id:"monitoring",label:"Monitoring",icon:"⌁"},{id:"investigations",label:"Investigations",icon:"◎"}] as {id:AMLPage;label:string;icon:string}[]).map((item) => <button key={item.id} className={"nav-child " + (amlPage === item.id ? "active" : "")} onClick={() => { setWorkspace("aml"); setAmlPage(item.id); }}><span>{item.icon}</span>{item.label}</button>)}
        </div>}

        <div className="side-bottom"><span className="live-dot" /> Local environment<small>Banking intelligence platform</small></div>
      </aside>

      <section className="main-area">
        <header className="topbar">
          <div className="breadcrumb">Sentinel <span>/</span> Workspaces <span>/</span> <strong>{workspaceName} / {childName}</strong></div>
          <div className="top-actions"><span className="environment">LOCAL · SYNTHETIC DATA</span></div>
        </header>
        <div className="content">
          {workspace === "monitoring" && <MonitoringWorkspace key={monitoringPage} activePage={monitoringPage} />}
          {workspace === "analyst" && <AnalystWorkspace key={analystPage} activePage={analystPage} />}
          {workspace === "fraud" && <FraudWorkspace key={fraudPage} activePage={fraudPage} reviewTransactionId={fraudReviewTransaction} onReviewTransaction={(transactionId) => { setFraudReviewTransaction(transactionId); setFraudPage("investigations"); }} />}
          {workspace === "aml" && <AMLWorkspace key={amlPage} activePage={amlPage} initialCaseId={amlReviewCaseId} onOpenInvestigation={(investigationId) => { setAmlReviewCaseId(investigationId); setAmlPage("investigations"); }} />}
        </div>
      </section>
    </main>
  );
}

function label(value: string) {
  return value.charAt(0).toUpperCase() + value.slice(1);
}
