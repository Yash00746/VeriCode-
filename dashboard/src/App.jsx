import { useCallback, useEffect, useState } from "react";

async function getJSON(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url} returned ${res.status}`);
  return res.json();
}

function formatTime(iso) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

/** One-line description of a ledger entry, built from its payload. */
function summarize(entry) {
  const p = entry.payload || {};
  switch (entry.action) {
    case "tool_call":
      return p.tool ?? "tool call";
    case "file_edit":
    case "file_delete":
      return p.path ?? "";
    case "command":
      return `${p.command ?? ""}${p.exit_code != null ? `  (exit ${p.exit_code})` : ""}`;
    case "checkpoint":
      return `${p.label ?? ""} ${p.sha ? p.sha.slice(0, 8) : ""}`;
    default:
      return "";
  }
}

function IntegrityBadge({ verify, error }) {
  if (error) return <span className="badge badge-unknown">integrity unknown</span>;
  if (!verify) return <span className="badge badge-unknown">checking…</span>;
  if (verify.ok) {
    return <span className="badge badge-ok">ledger intact · {verify.entries_checked} entries</span>;
  }
  return (
    <span className="badge badge-bad" title={verify.errors.join("\n")}>
      LEDGER TAMPERED · {verify.errors.length} problem{verify.errors.length === 1 ? "" : "s"}
    </span>
  );
}

function SessionList({ sessions, selected, onSelect }) {
  if (sessions.length === 0) {
    return <p className="muted">No sessions recorded yet.</p>;
  }
  return (
    <ul className="sessions">
      {sessions.map((s) => (
        <li key={s.session_id}>
          <button
            className={s.session_id === selected ? "session active" : "session"}
            onClick={() => onSelect(s.session_id)}
          >
            <span className="session-id">{s.session_id}</span>
            <span className="session-meta">
              {s.agent} · {s.entry_count} actions · {formatTime(s.started_at)}
            </span>
            {s.flag_count > 0 && (
              <span className="badge badge-bad">
                {s.flag_count} red flag{s.flag_count === 1 ? "" : "s"}
              </span>
            )}
          </button>
        </li>
      ))}
    </ul>
  );
}

function RedFlags({ flags }) {
  if (flags.length === 0) {
    return <p className="muted">No red flags for this session.</p>;
  }
  return (
    <ul className="flags">
      {flags.map((f) => (
        <li key={f.id + f.file + (f.line ?? "")} className={`flag flag-${f.severity}`}>
          <div className="flag-head">
            <span className={`sev sev-${f.severity}`}>{f.severity}</span>
            <strong>{f.rule}</strong>
            <code>
              {f.file}
              {f.line ? `:${f.line}` : ""}
              {f.symbol ? ` · ${f.symbol}` : ""}
            </code>
          </div>
          <p>{f.message}</p>
          {f.evidence && (f.evidence.before || f.evidence.after) && (
            <div className="diff">
              {f.evidence.before && <pre className="before">{f.evidence.before}</pre>}
              {f.evidence.after && <pre className="after">{f.evidence.after}</pre>}
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}

function Timeline({ entries }) {
  const [open, setOpen] = useState(null);
  return (
    <ol className="timeline">
      {entries.map((e) => (
        <li key={e.seq} className={`entry action-${e.action}`}>
          <button className="entry-row" onClick={() => setOpen(open === e.seq ? null : e.seq)}>
            <span className="seq">#{e.seq}</span>
            <span className="action">{e.action.replace("_", " ")}</span>
            <span className="summary">{summarize(e)}</span>
            <span className="time">{formatTime(e.timestamp)}</span>
          </button>
          {open === e.seq && (
            <div className="entry-detail">
              <pre>{JSON.stringify(e.payload, null, 2)}</pre>
              <dl>
                <dt>hash</dt>
                <dd>{e.hash}</dd>
                <dt>prev</dt>
                <dd>{e.prev_hash}</dd>
              </dl>
            </div>
          )}
        </li>
      ))}
    </ol>
  );
}

export default function App() {
  const [apiUp, setApiUp] = useState(null);
  const [verify, setVerify] = useState(null);
  const [verifyError, setVerifyError] = useState(false);
  const [sessions, setSessions] = useState([]);
  const [selected, setSelected] = useState(null);
  const [entries, setEntries] = useState([]);
  const [flags, setFlags] = useState([]);
  const [error, setError] = useState(null);

  const refresh = useCallback(async () => {
    try {
      await getJSON("/api/health");
      setApiUp(true);
    } catch {
      setApiUp(false);
      return;
    }
    try {
      setVerify(await getJSON("/api/verify"));
      setVerifyError(false);
    } catch {
      setVerifyError(true);
    }
    try {
      const list = await getJSON("/api/sessions");
      setSessions(list);
      setSelected((cur) => cur ?? list[0]?.session_id ?? null);
      setError(null);
    } catch (e) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    if (!selected) {
      setEntries([]);
      setFlags([]);
      return;
    }
    let cancelled = false;
    const id = encodeURIComponent(selected);
    Promise.all([getJSON(`/api/sessions/${id}/entries`), getJSON(`/api/sessions/${id}/flags`)])
      .then(([e, f]) => {
        if (!cancelled) {
          setEntries(e);
          setFlags(f);
        }
      })
      .catch((err) => !cancelled && setError(err.message));
    return () => {
      cancelled = true;
    };
  }, [selected, sessions]);

  return (
    <div className="app">
      <header>
        <h1>Black Box</h1>
        <IntegrityBadge verify={verify} error={verifyError} />
        <button className="refresh" onClick={refresh}>
          Refresh
        </button>
      </header>

      {apiUp === false && (
        <p className="banner">API not reachable. Start it with <code>blackbox serve</code>.</p>
      )}
      {error && <p className="banner">{error}</p>}
      {verify && !verify.ok && (
        <ul className="banner banner-bad">
          {verify.errors.map((e) => (
            <li key={e}>{e}</li>
          ))}
        </ul>
      )}

      <div className="layout">
        <aside>
          <h2>Sessions</h2>
          <SessionList sessions={sessions} selected={selected} onSelect={setSelected} />
        </aside>
        <main>
          {selected ? (
            <>
              <h2>
                Red flags <span className="count">{flags.length}</span>
              </h2>
              <RedFlags flags={flags} />
              <h2>
                Timeline <span className="count">{entries.length}</span>
              </h2>
              <Timeline entries={entries} />
            </>
          ) : (
            <p className="muted">Select a session.</p>
          )}
        </main>
      </div>
    </div>
  );
}
