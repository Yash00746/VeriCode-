import { useEffect, useState } from "react";

/**
 * Black Box dashboard (owner: person B).
 *
 * TODO(B):
 *  - SessionList: fetch /api/sessions
 *  - Timeline: fetch /api/sessions/:id/entries and show each action
 *  - RedFlags: fetch /api/sessions/:id/flags, highlight by severity
 *  - Integrity badge: fetch /api/verify
 */
export default function App() {
  const [status, setStatus] = useState("checking...");

  useEffect(() => {
    fetch("/api/health")
      .then((r) => r.json())
      .then((d) => setStatus(d.status))
      .catch(() => setStatus("API not reachable (run `blackbox serve`)"));
  }, []);

  return (
    <main style={{ fontFamily: "system-ui, sans-serif", padding: "1rem" }}>
      <h1>Black Box</h1>
      <p>API status: {status}</p>
      <p>TODO: sessions, timeline and red flags.</p>
    </main>
  );
}
