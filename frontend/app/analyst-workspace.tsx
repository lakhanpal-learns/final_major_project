"use client";

import { useCallback, useEffect, useState } from "react";

type Overview = {
  customer_count: number;
  account_count: number;
  transaction_count: number;
  transaction_status_counts: Record<string, number>;
  transaction_channel_counts: Record<string, number>;
  transaction_amount_by_currency: { currency: string; amount: string; transaction_count: number }[];
  interpretation: string;
};
type Customer = { customer_id: string; full_name: string; customer_type: string; city: string; created_at_utc: string | null };
type Account = { account_id: string; account_number: string; customer_id: string; account_type: string; currency: string; balance: string; status: string; opened_at_utc: string | null; customer?: Customer };
type Transaction = {
  transaction_id: string; sender_account_id: string; receiver_account_id: string;
  sender_account_number?: string; receiver_account_number?: string;
  sender_customer_id?: string; receiver_customer_id?: string;
  amount: string; currency: string; transaction_type: string; channel: string; status: string; timestamp_utc: string | null;
};
type Page<T> = { total: number; limit: number; offset: number; items: T[] };
type CustomerDetail = Customer & { accounts: Account[]; account_count: number; transaction_count: number };
type AccountDetail = Account & { transaction_count: number; transactions: Transaction[] };
type Tab = "overview" | "customers" | "accounts" | "transactions";

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");
const PAGE_SIZE = 20;

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(API_BASE + path, { cache: "no-store" });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || path + " returned HTTP " + response.status);
  }
  return response.json() as Promise<T>;
}
function dateLabel(value: string | null) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}
function money(value: string, currency: string) {
  return currency + " " + Number(value).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export default function AnalystWorkspace() {
  const [tab, setTab] = useState<Tab>("overview");
  const [overview, setOverview] = useState<Overview | null>(null);
  const [customers, setCustomers] = useState<Page<Customer> | null>(null);
  const [accounts, setAccounts] = useState<Page<Account> | null>(null);
  const [transactions, setTransactions] = useState<Page<Transaction> | null>(null);
  const [selectedCustomer, setSelectedCustomer] = useState<CustomerDetail | null>(null);
  const [selectedAccount, setSelectedAccount] = useState<AccountDetail | null>(null);
  const [selectedTransaction, setSelectedTransaction] = useState<Transaction | null>(null);
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [channel, setChannel] = useState("");
  const [page, setPage] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");
    const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(page * PAGE_SIZE) });
    if (search) params.set("search", search);
    if (tab === "overview") {
      try { setOverview(await getJson<Overview>("/analyst/overview")); }
      catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    } else {
      if (tab === "customers" && search) params.set("search", search);
      if (tab === "accounts") {
        if (search) params.set("search", search);
        if (status) params.set("status", status);
      }
      if (tab === "transactions") {
        if (search) params.set("search", search);
        if (status) params.set("status", status);
        if (channel) params.set("channel", channel);
      }
      try {
        if (tab === "customers") setCustomers(await getJson<Page<Customer>>("/analyst/customers?" + params));
        if (tab === "accounts") setAccounts(await getJson<Page<Account>>("/analyst/accounts?" + params));
        if (tab === "transactions") setTransactions(await getJson<Page<Transaction>>("/analyst/transactions?" + params));
      } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    }
    setLoading(false);
  }, [tab, page, search, status, channel]);

  useEffect(() => { void refresh(); }, [refresh]);

  const changeTab = (next: Tab) => {
    setTab(next); setPage(0); setSearch(""); setSearchInput(""); setStatus(""); setChannel("");
    setSelectedCustomer(null); setSelectedAccount(null); setSelectedTransaction(null); setError("");
  };
  const submitSearch = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault(); setPage(0); setSearch(searchInput.trim());
  };
  const openCustomer = async (id: string) => {
    setError("");
    try { setSelectedCustomer(await getJson<CustomerDetail>("/analyst/customers/" + encodeURIComponent(id))); }
    catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
  };
  const openAccount = async (id: string) => {
    setError("");
    try { setSelectedAccount(await getJson<AccountDetail>("/analyst/accounts/" + encodeURIComponent(id))); }
    catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
  };
  const openTransaction = async (id: string) => {
    setError("");
    try { setSelectedTransaction(await getJson<Transaction>("/analyst/transactions/" + encodeURIComponent(id))); }
    catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
  };
  const currentTotal = tab === "customers" ? customers?.total || 0 : tab === "accounts" ? accounts?.total || 0 : transactions?.total || 0;
  const pageCount = Math.max(1, Math.ceil(currentTotal / PAGE_SIZE));

  return <>
    <div className="page-heading">
      <div><div className="eyebrow">BANKING DATA EXPLORATION</div><h1>Analyst workspace</h1><p>Explore canonical customers, accounts and ledger transactions.</p></div>
      <div className="fraud-heading-actions"><span className="environment">READ ONLY · LEDGER DATA</span><button className="refresh-button" onClick={() => void refresh()} disabled={loading}>{loading ? "Loading…" : "↻ Refresh"}</button></div>
    </div>
    <nav className="analyst-tabs" aria-label="Analyst pages">
      {(["overview", "customers", "accounts", "transactions"] as Tab[]).map((item) =>
        <button key={item} className={tab === item ? "active" : ""} onClick={() => changeTab(item)}>{item[0].toUpperCase() + item.slice(1)}</button>
      )}
    </nav>
    {error && <div className="error-banner"><strong>Analyst API request failed.</strong> {error}</div>}

    {tab === "overview" && <>{overview ? <>
      <div className="fraud-stat-grid analyst-stat-grid">
        <article className="fraud-stat-card"><span>Total customers</span><strong>{overview.customer_count.toLocaleString()}</strong><small>Canonical customer records</small></article>
        <article className="fraud-stat-card"><span>Total accounts</span><strong>{overview.account_count.toLocaleString()}</strong><small>Canonical bank accounts</small></article>
        <article className="fraud-stat-card"><span>Total transactions</span><strong>{overview.transaction_count.toLocaleString()}</strong><small>Persisted ledger records</small></article>
      </div>
      <section className="panel analyst-overview-panel">
        <div className="panel-heading"><div><h2>Transaction status</h2><p>Counts from the transaction ledger</p></div></div>
        <div className="analyst-simple-list">{Object.entries(overview.transaction_status_counts).map(([name, count]) => <div key={name}><span>{name.replaceAll("_", " ")}</span><strong>{count.toLocaleString()}</strong></div>)}</div>
      </section>
      <section className="panel analyst-overview-panel">
        <div className="panel-heading"><div><h2>Transaction channels</h2><p>Number of ledger transactions by channel</p></div></div>
        <div className="analyst-simple-list">{Object.entries(overview.transaction_channel_counts).map(([name, count]) => <div key={name}><span>{name}</span><strong>{count.toLocaleString()}</strong></div>)}</div>
      </section>
      <section className="panel analyst-overview-panel">
        <div className="panel-heading"><div><h2>Transaction amount by currency</h2><p>Amounts are kept separate; no currency conversion is applied</p></div></div>
        <div className="table-wrap"><table><thead><tr><th>Currency</th><th>Total amount</th><th>Transactions</th></tr></thead><tbody>
          {overview.transaction_amount_by_currency.map((item) => <tr key={item.currency}><td>{item.currency}</td><td>{money(item.amount, item.currency)}</td><td>{item.transaction_count.toLocaleString()}</td></tr>)}
          {!overview.transaction_amount_by_currency.length && <tr><td colSpan={3} className="empty">No transaction amounts available</td></tr>}
        </tbody></table></div>
      </section>
      <p className="notice">{overview.interpretation}</p>
    </> : <div className="panel empty">{loading ? "Loading overview…" : "No overview data available."}</div>}</>}

    {tab !== "overview" && <>
      <section className="panel analyst-list-panel">
        <div className="panel-heading"><div><h2>{tab[0].toUpperCase() + tab.slice(1)}</h2><p>{currentTotal.toLocaleString()} matching records</p></div></div>
        <div className="fraud-toolbar">
          <form className="fraud-search" onSubmit={submitSearch}>
            <input aria-label={"Search " + tab} value={searchInput} onChange={(event) => setSearchInput(event.target.value)} placeholder={tab === "customers" ? "Search customer ID, name or city" : tab === "accounts" ? "Search account or customer" : "Search transaction or account"} />
            <button type="submit" className="refresh-button">Search</button>
          </form>
          {tab !== "customers" && <select aria-label="Filter status" value={status} onChange={(event) => { setPage(0); setStatus(event.target.value); }}>
            <option value="">All statuses</option>
            {tab === "accounts" ? <><option value="ACTIVE">Active</option><option value="CLOSED">Closed</option></> : <><option value="COMPLETED">Completed</option><option value="FAILED">Failed</option><option value="PENDING">Pending</option></>}
          </select>}
          {tab === "transactions" && <select aria-label="Filter channel" value={channel} onChange={(event) => { setPage(0); setChannel(event.target.value); }}><option value="">All channels</option><option value="UPI">UPI</option><option value="NEFT">NEFT</option><option value="IMPS">IMPS</option><option value="ATM">ATM</option><option value="WEB">WEB</option><option value="MOBILE">MOBILE</option></select>}
        </div>
        <div className="table-wrap">
          {tab === "customers" && <table className="analyst-table"><thead><tr><th>Customer ID</th><th>Name</th><th>Type</th><th>City</th><th>Created</th></tr></thead><tbody>
            {(customers?.items || []).map((item) => <tr key={item.customer_id}><td><button className="transaction-link" onClick={() => void openCustomer(item.customer_id)}>{item.customer_id}</button></td><td>{item.full_name}</td><td>{item.customer_type}</td><td>{item.city}</td><td>{dateLabel(item.created_at_utc)}</td></tr>)}
            {!customers?.items.length && <tr><td colSpan={5} className="empty">{loading ? "Loading customers…" : "No customers found"}</td></tr>}
          </tbody></table>}
          {tab === "accounts" && <table className="analyst-table"><thead><tr><th>Account</th><th>Customer</th><th>Type</th><th>Balance</th><th>Status</th></tr></thead><tbody>
            {(accounts?.items || []).map((item) => <tr key={item.account_id}><td><button className="transaction-link" onClick={() => void openAccount(item.account_id)}>{item.account_number}</button><small>{item.account_id}</small></td><td>{item.customer?.full_name || item.customer_id}<small>{item.customer_id}</small></td><td>{item.account_type}</td><td>{money(item.balance, item.currency)}</td><td>{item.status}</td></tr>)}
            {!accounts?.items.length && <tr><td colSpan={5} className="empty">{loading ? "Loading accounts…" : "No accounts found"}</td></tr>}
          </tbody></table>}
          {tab === "transactions" && <table className="analyst-table"><thead><tr><th>Transaction</th><th>Amount</th><th>Sender → Receiver</th><th>Type / Channel</th><th>Status</th><th>Time</th></tr></thead><tbody>
            {(transactions?.items || []).map((item) => <tr key={item.transaction_id}><td><button className="transaction-link" onClick={() => void openTransaction(item.transaction_id)}>{item.transaction_id}</button></td><td>{money(item.amount, item.currency)}</td><td>{item.sender_account_number}<small>to {item.receiver_account_number}</small></td><td>{item.transaction_type}<small>{item.channel}</small></td><td>{item.status}</td><td>{dateLabel(item.timestamp_utc)}</td></tr>)}
            {!transactions?.items.length && <tr><td colSpan={6} className="empty">{loading ? "Loading transactions…" : "No transactions found"}</td></tr>}
          </tbody></table>}
        </div>
        <div className="pagination"><span>Showing {currentTotal ? page * PAGE_SIZE + 1 + "–" + Math.min((page + 1) * PAGE_SIZE, currentTotal) + " of " + currentTotal : "0 records"}</span><div><button className="refresh-button" disabled={page === 0 || loading} onClick={() => setPage((value) => Math.max(0, value - 1))}>Previous</button><span>Page {page + 1} of {pageCount}</span><button className="refresh-button" disabled={(page + 1) >= pageCount || loading} onClick={() => setPage((value) => value + 1)}>Next</button></div></div>
      </section>
    </>}

    {selectedCustomer && <section className="panel analyst-detail-panel"><div className="panel-heading"><div><h2>Customer details</h2><p>{selectedCustomer.customer_id}</p></div><button className="refresh-button" onClick={() => setSelectedCustomer(null)}>Close</button></div>
      <div className="detail-summary"><div><span>Customer name</span><strong>{selectedCustomer.full_name}</strong></div><div><span>Type</span><strong>{selectedCustomer.customer_type}</strong></div><div><span>City</span><strong>{selectedCustomer.city}</strong></div><div><span>Accounts / transactions</span><strong>{selectedCustomer.account_count} / {selectedCustomer.transaction_count}</strong></div></div>
      <div className="table-wrap"><table><thead><tr><th>Account number</th><th>Type</th><th>Currency</th><th>Balance</th><th>Status</th></tr></thead><tbody>{selectedCustomer.accounts.map((item) => <tr key={item.account_id}><td>{item.account_number}</td><td>{item.account_type}</td><td>{item.currency}</td><td>{money(item.balance, item.currency)}</td><td>{item.status}</td></tr>)}</tbody></table></div>
    </section>}
    {selectedAccount && <section className="panel analyst-detail-panel"><div className="panel-heading"><div><h2>Account details</h2><p>{selectedAccount.account_number}</p></div><button className="refresh-button" onClick={() => setSelectedAccount(null)}>Close</button></div>
      <div className="detail-summary"><div><span>Customer</span><strong>{selectedAccount.customer?.full_name || selectedAccount.customer_id}</strong></div><div><span>Account type</span><strong>{selectedAccount.account_type}</strong></div><div><span>Balance</span><strong>{money(selectedAccount.balance, selectedAccount.currency)}</strong></div><div><span>Status</span><strong>{selectedAccount.status}</strong></div></div>
      <h3 className="analyst-subheading">Recent transactions ({selectedAccount.transaction_count})</h3>
      <div className="table-wrap"><table><thead><tr><th>Transaction</th><th>Amount</th><th>Direction</th><th>Status</th><th>Time</th></tr></thead><tbody>{selectedAccount.transactions.map((item) => <tr key={item.transaction_id}><td>{item.transaction_id}</td><td>{money(item.amount, item.currency)}</td><td>{item.sender_account_id === selectedAccount.account_id ? "Outgoing" : "Incoming"}</td><td>{item.status}</td><td>{dateLabel(item.timestamp_utc)}</td></tr>)}{!selectedAccount.transactions.length && <tr><td colSpan={5} className="empty">No transactions for this account</td></tr>}</tbody></table></div>
    </section>}
    {selectedTransaction && <section className="panel analyst-detail-panel"><div className="panel-heading"><div><h2>Transaction details</h2><p>{selectedTransaction.transaction_id}</p></div><button className="refresh-button" onClick={() => setSelectedTransaction(null)}>Close</button></div>
      <div className="detail-columns"><div><h3>Transaction</h3><p><span>Amount</span><strong>{money(selectedTransaction.amount, selectedTransaction.currency)}</strong></p><p><span>Type</span><strong>{selectedTransaction.transaction_type}</strong></p><p><span>Channel</span><strong>{selectedTransaction.channel}</strong></p><p><span>Status</span><strong>{selectedTransaction.status}</strong></p><p><span>Time</span><strong>{dateLabel(selectedTransaction.timestamp_utc)}</strong></p></div><div><h3>Accounts</h3><p><span>Sender</span><strong>{selectedTransaction.sender_account_number || selectedTransaction.sender_account_id}</strong></p><p><span>Sender customer</span><strong>{selectedTransaction.sender_customer_id}</strong></p><p><span>Receiver</span><strong>{selectedTransaction.receiver_account_number || selectedTransaction.receiver_account_id}</strong></p><p><span>Receiver customer</span><strong>{selectedTransaction.receiver_customer_id}</strong></p></div></div>
    </section>}
    <footer>Sentinel · Analyst Workspace <span>Read-only canonical banking records · {API_BASE}</span></footer>
  </>;
}
