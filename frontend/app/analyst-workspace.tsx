"use client";

import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";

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
export type AnalystPage = "overview" | "customers" | "accounts" | "transactions";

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

export default function AnalystWorkspace({ activePage, onPageChange }: { activePage: AnalystPage; onPageChange: (page: AnalystPage) => void }) {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [customers, setCustomers] = useState<Page<Customer> | null>(null);
  const [accounts, setAccounts] = useState<Page<Account> | null>(null);
  const [transactions, setTransactions] = useState<Page<Transaction> | null>(null);
  const [selectedCustomer, setSelectedCustomer] = useState<CustomerDetail | null>(null);
  const [selectedAccount, setSelectedAccount] = useState<AccountDetail | null>(null);
  const [selectedTransaction, setSelectedTransaction] = useState<Transaction | null>(null);
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");
    const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(page * PAGE_SIZE) });
    if (search) params.set("search", search);
    if (activePage === "overview") {
      try { setOverview(await getJson<Overview>("/analyst/overview")); }
      catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    } else {
      if (activePage === "accounts") {
        if (search) params.set("search", search);
      }
      if (activePage === "transactions") {
        if (search) params.set("search", search);
      }
      try {
        if (activePage === "customers") setCustomers(await getJson<Page<Customer>>("/analyst/customers?" + params));
        if (activePage === "accounts") setAccounts(await getJson<Page<Account>>("/analyst/accounts?" + params));
        if (activePage === "transactions") setTransactions(await getJson<Page<Transaction>>("/analyst/transactions?" + params));
      } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    }
    setLoading(false);
  }, [activePage, page, search]);

  useEffect(() => { void refresh(); }, [refresh]);

  const submitSearch = (event: FormEvent<HTMLFormElement>) => {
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
  const currentTotal = activePage === "customers" ? customers?.total || 0 : activePage === "accounts" ? accounts?.total || 0 : transactions?.total || 0;
  const pageCount = Math.max(1, Math.ceil(currentTotal / PAGE_SIZE));
  const visibleRecords = activePage === "customers" ? customers?.items || [] : activePage === "accounts" ? accounts?.items || [] : transactions?.items || [];
  const visibleCount = visibleRecords.length;
  const statusEntries = Object.entries(overview?.transaction_status_counts || {});
  const channelEntries = Object.entries(overview?.transaction_channel_counts || {});
  const statusMax = Math.max(1, ...statusEntries.map(([, count]) => count));
  const channelMax = Math.max(1, ...channelEntries.map(([, count]) => count));
  const pageCustomerTypes = new Set((customers?.items || []).map((item) => item.customer_type)).size;
  const pageAccountCurrencies = new Set((accounts?.items || []).map((item) => item.currency)).size;
  const pageTransactionChannels = new Set((transactions?.items || []).map((item) => item.channel)).size;


  return <>
    <div className="page-heading">
      <div><div className="eyebrow">BANKING DATA EXPLORATION</div><h1>{activePage === "overview" ? "Banking overview" : activePage === "customers" ? "Customer directory" : activePage === "accounts" ? "Account portfolio" : "Transaction explorer"}</h1><p>{activePage === "overview" ? "A consolidated view of recorded banking activity." : activePage === "customers" ? "Search customer records and inspect their linked accounts." : activePage === "accounts" ? "Explore account ownership, recorded balances and ledger activity." : "Search and inspect canonical ledger transactions."}</p></div>
      <div className="fraud-heading-actions"><span className="environment">READ ONLY · LEDGER DATA</span><button className="refresh-button" onClick={() => void refresh()} disabled={loading}>{loading ? "Loading…" : "↻ Refresh"}</button></div>
    </div>
    {error && <div className="error-banner"><strong>Analyst API request failed.</strong> {error}</div>}

    {activePage === "overview" && <>{overview ? <>
      <div className="fraud-stat-grid analyst-stat-grid">
        <article className="fraud-stat-card"><span>Total customers</span><strong>{overview.customer_count.toLocaleString()}</strong><small>Canonical customer records</small></article>
        <article className="fraud-stat-card"><span>Total accounts</span><strong>{overview.account_count.toLocaleString()}</strong><small>Canonical bank accounts</small></article>
        <article className="fraud-stat-card"><span>Total transactions</span><strong>{overview.transaction_count.toLocaleString()}</strong><small>Persisted ledger records</small></article>
      </div>
      <section className="panel analyst-overview-panel">
        <div className="panel-heading"><div><h2>Transaction status</h2><p>Counts from the transaction ledger</p></div></div>
        <div className="analyst-chart-list">{statusEntries.map(([name, count]) => <div className="analyst-chart-row" key={name}><span>{name.replaceAll("_", " ")}</span><div className="analyst-chart-track"><i style={{ width: ((count / statusMax) * 100) + "%" }} /></div><strong>{count.toLocaleString()}</strong></div>)}</div>
      </section>
      <section className="panel analyst-overview-panel">
        <div className="panel-heading"><div><h2>Transaction channels</h2><p>Number of ledger transactions by channel</p></div></div>
        <div className="analyst-chart-list">{channelEntries.map(([name, count]) => <div className="analyst-chart-row" key={name}><span>{name}</span><div className="analyst-chart-track"><i style={{ width: ((count / channelMax) * 100) + "%" }} /></div><strong>{count.toLocaleString()}</strong></div>)}</div>
      </section>
      <section className="panel analyst-overview-panel">
        <div className="panel-heading"><div><h2>Recorded transaction amount by currency</h2><p>Includes all ledger statuses; currencies are not converted or combined</p></div></div>
        <div className="analyst-currency-grid">{overview.transaction_amount_by_currency.map((item) => <article className="analyst-currency-card" key={item.currency}><span>{item.currency} · RECORDED AMOUNT</span><strong>{money(item.amount, item.currency)}</strong><small>{item.transaction_count.toLocaleString()} ledger transactions</small></article>)}{!overview.transaction_amount_by_currency.length && <p className="empty">No transaction amounts available</p>}</div>
      </section>
      <p className="notice">{overview.interpretation}</p>
    </> : <div className="panel empty">{loading ? "Loading overview…" : "No overview data available."}</div>}</>}

    {activePage !== "overview" && <>
      <div className="fraud-stat-grid analyst-stat-grid">
        <article className="fraud-stat-card"><span>Matching records</span><strong>{currentTotal.toLocaleString()}</strong><small>Records matching current search</small></article>
        <article className="fraud-stat-card"><span>Visible on this page</span><strong>{visibleCount.toLocaleString()}</strong><small>Current page only · maximum {PAGE_SIZE}</small></article>
        <article className="fraud-stat-card"><span>{activePage === "customers" ? "Customer types on page" : activePage === "accounts" ? "Currencies on page" : "Channels on page"}</span><strong>{activePage === "customers" ? pageCustomerTypes : activePage === "accounts" ? pageAccountCurrencies : pageTransactionChannels}</strong><small>Distinct values in visible records</small></article>
      </div>
      <section className="panel analyst-list-panel">
        <div className="panel-heading"><div><h2>{activePage[0].toUpperCase() + activePage.slice(1)} records</h2><p>{currentTotal.toLocaleString()} matching records</p></div></div>
        <div className="fraud-toolbar">
          <form className="fraud-search" onSubmit={submitSearch}>
            <input aria-label={"Search " + activePage} value={searchInput} onChange={(event) => setSearchInput(event.target.value)} placeholder={activePage === "customers" ? "Search customer ID, name or city" : activePage === "accounts" ? "Search account or customer" : "Search transaction or account"} />
            <button type="submit" className="refresh-button">Search</button>
          </form>
        </div>
        <div className="table-wrap">
          {activePage === "customers" && <table className="analyst-table"><thead><tr><th>Customer ID</th><th>Name</th><th>Type</th><th>City</th><th>Created</th></tr></thead><tbody>
            {(customers?.items || []).map((item) => <tr key={item.customer_id}><td><button className="transaction-link" onClick={() => void openCustomer(item.customer_id)}>{item.customer_id}</button></td><td>{item.full_name}</td><td>{item.customer_type}</td><td>{item.city}</td><td>{dateLabel(item.created_at_utc)}</td></tr>)}
            {!customers?.items.length && <tr><td colSpan={5} className="empty">{loading ? "Loading customers…" : "No customers found"}</td></tr>}
          </tbody></table>}
          {activePage === "accounts" && <table className="analyst-table"><thead><tr><th>Account</th><th>Customer</th><th>Type</th><th>Balance</th><th>Status</th></tr></thead><tbody>
            {(accounts?.items || []).map((item) => <tr key={item.account_id}><td><button className="transaction-link" onClick={() => void openAccount(item.account_id)}>{item.account_number}</button><small>{item.account_id}</small></td><td>{item.customer?.full_name || item.customer_id}<small>{item.customer_id}</small></td><td>{item.account_type}</td><td>{money(item.balance, item.currency)}</td><td>{item.status}</td></tr>)}
            {!accounts?.items.length && <tr><td colSpan={5} className="empty">{loading ? "Loading accounts…" : "No accounts found"}</td></tr>}
          </tbody></table>}
          {activePage === "transactions" && <table className="analyst-table"><thead><tr><th>Transaction</th><th>Amount</th><th>Sender → Receiver</th><th>Type / Channel</th><th>Status</th><th>Time</th></tr></thead><tbody>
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
      <h3 className="analyst-subheading">Recent transactions — showing {selectedAccount.transactions.length} of {selectedAccount.transaction_count}</h3>
      <div className="table-wrap"><table><thead><tr><th>Transaction</th><th>Amount</th><th>Direction</th><th>Status</th><th>Time</th></tr></thead><tbody>{selectedAccount.transactions.map((item) => <tr key={item.transaction_id}><td>{item.transaction_id}</td><td>{money(item.amount, item.currency)}</td><td>{item.sender_account_id === selectedAccount.account_id ? "Outgoing" : "Incoming"}</td><td>{item.status}</td><td>{dateLabel(item.timestamp_utc)}</td></tr>)}{!selectedAccount.transactions.length && <tr><td colSpan={5} className="empty">No transactions for this account</td></tr>}</tbody></table></div>
    </section>}
    {selectedTransaction && <section className="panel analyst-detail-panel"><div className="panel-heading"><div><h2>Transaction details</h2><p>{selectedTransaction.transaction_id}</p></div><button className="refresh-button" onClick={() => setSelectedTransaction(null)}>Close</button></div>
      <div className="detail-columns"><div><h3>Transaction</h3><p><span>Amount</span><strong>{money(selectedTransaction.amount, selectedTransaction.currency)}</strong></p><p><span>Type</span><strong>{selectedTransaction.transaction_type}</strong></p><p><span>Channel</span><strong>{selectedTransaction.channel}</strong></p><p><span>Status</span><strong>{selectedTransaction.status}</strong></p><p><span>Time</span><strong>{dateLabel(selectedTransaction.timestamp_utc)}</strong></p></div><div><h3>Accounts</h3><p><span>Sender</span><strong>{selectedTransaction.sender_account_number || selectedTransaction.sender_account_id}</strong></p><p><span>Sender customer</span><strong>{selectedTransaction.sender_customer_id}</strong></p><p><span>Receiver</span><strong>{selectedTransaction.receiver_account_number || selectedTransaction.receiver_account_id}</strong></p><p><span>Receiver customer</span><strong>{selectedTransaction.receiver_customer_id}</strong></p></div></div>
    </section>}
    <footer>Sentinel · Analyst Workspace <span>Read-only canonical banking records · {API_BASE}</span></footer>
  </>;
}
