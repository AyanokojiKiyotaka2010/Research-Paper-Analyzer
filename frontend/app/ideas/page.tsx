"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { VerdictBadge } from "@/components/novelty/VerdictBadge";
import { VERDICT_STYLE } from "@/lib/graph-types";
import { IN_PROGRESS_STATUSES, type NoveltyCheckListItem } from "@/lib/novelty-types";

const MIN_CHARS = 20;
const MAX_CHARS = 8000;

export default function IdeasPage() {
  const router = useRouter();
  const [idea, setIdea] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [items, setItems] = useState<NoveltyCheckListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [q, setQ] = useState("");
  const [verdict, setVerdict] = useState("");
  const [since, setSince] = useState("");
  const [until, setUntil] = useState("");

  const loadChecks = useCallback(async () => {
    const params = new URLSearchParams();
    if (q.trim()) params.set("q", q.trim());
    if (verdict) params.set("verdict", verdict);
    if (since) params.set("since", since);
    if (until) params.set("until", until);
    const res = await fetch(`/api/ideas/checks${params.size ? `?${params}` : ""}`);
    if (res.status === 401) {
      router.push("/login");
      return;
    }
    if (res.ok) setItems(await res.json());
    setLoading(false);
  }, [q, verdict, since, until, router]);

  // Re-query shortly after the filters change (debounced so typing doesn't spam the API).
  useEffect(() => {
    const timer = setTimeout(loadChecks, 250);
    return () => clearTimeout(timer);
  }, [loadChecks]);

  useEffect(() => {
    if (!items.some((i) => IN_PROGRESS_STATUSES.has(i.status))) return;
    const interval = setInterval(loadChecks, 4000);
    return () => clearInterval(interval);
  }, [items, loadChecks]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const res = await fetch("/api/ideas/check", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ idea_text: idea }),
      });
      const data = await res.json();
      if (!res.ok) {
        setError(typeof data.detail === "string" ? data.detail : "Could not start the check");
        return;
      }
      router.push(`/ideas/${data.id}`);
    } finally {
      setSubmitting(false);
    }
  }

  const tooShort = idea.trim().length < MIN_CHARS;

  return (
    <main style={{ maxWidth: 760, margin: "60px auto", padding: "0 24px" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <h1>Idea Checker</h1>
        <Link href="/dashboard">Dashboard</Link>
      </div>

      <section style={{ marginTop: 16, padding: 16, border: "1px solid #ddd", borderRadius: 8 }}>
        <h2 style={{ marginTop: 0, fontSize: 18 }}>Check an idea against the literature</h2>
        <form onSubmit={handleSubmit}>
          <textarea
            value={idea}
            onChange={(e) => setIdea(e.target.value)}
            rows={7}
            maxLength={MAX_CHARS}
            placeholder="Describe the idea in a few sentences: what you want to construct or prove, and how."
            style={{ width: "100%", boxSizing: "border-box", padding: 8, fontFamily: "inherit" }}
          />
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 8 }}>
            <span style={{ fontSize: 12, opacity: 0.6 }}>
              {idea.trim().length}/{MAX_CHARS} characters (at least {MIN_CHARS})
            </span>
            <button type="submit" disabled={submitting || tooShort}>
              {submitting ? "Starting..." : "Check novelty"}
            </button>
          </div>
        </form>
        {error && <p style={{ color: "crimson" }}>{error}</p>}

        <p style={{ fontSize: 13, padding: 10, background: "#fef3c7", borderRadius: 6, marginBottom: 0 }}>
          <strong>Privacy:</strong> your idea text is sent to Google&rsquo;s Gemini API, and search keywords taken from it go to
          arXiv and Semantic Scholar. On Gemini&rsquo;s free tier, Google may use submitted content to improve its products and
          human reviewers may read it (
          <a href="https://ai.google.dev/gemini-api/terms" target="_blank" rel="noreferrer noopener">
            terms
          </a>
          ). If the idea is unpublished and you need to protect it, describe it in general terms rather than pasting specifics.
        </p>
      </section>

      <section style={{ marginTop: 32 }}>
        <h2 style={{ fontSize: 18 }}>Your ledger</h2>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
          <input type="search" placeholder="Search ideas..." value={q} onChange={(e) => setQ(e.target.value)} style={{ flex: "1 1 180px" }} />
          <select value={verdict} onChange={(e) => setVerdict(e.target.value)}>
            <option value="">Any verdict</option>
            {Object.entries(VERDICT_STYLE)
              .filter(([key]) => key !== "NOT_COMPARED")
              .map(([key, v]) => (
                <option key={key} value={key}>
                  {v.label}
                </option>
              ))}
          </select>
          <label style={{ fontSize: 13 }}>
            From <input type="date" value={since} onChange={(e) => setSince(e.target.value)} />
          </label>
          <label style={{ fontSize: 13 }}>
            To <input type="date" value={until} onChange={(e) => setUntil(e.target.value)} />
          </label>
          {(q || verdict || since || until) && (
            <button
              type="button"
              onClick={() => {
                setQ("");
                setVerdict("");
                setSince("");
                setUntil("");
              }}
            >
              Clear
            </button>
          )}
        </div>

        {loading ? (
          <p>Loading...</p>
        ) : items.length === 0 ? (
          <p style={{ opacity: 0.6 }}>{q || verdict || since || until ? "No checks match these filters." : "No ideas checked yet."}</p>
        ) : (
          <ul style={{ listStyle: "none", padding: 0, display: "flex", flexDirection: "column", gap: 8 }}>
            {items.map((item) => (
              <li key={item.id}>
                <Link
                  href={`/ideas/${item.id}`}
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    gap: 12,
                    padding: 12,
                    border: "1px solid #ddd",
                    borderRadius: 6,
                    textDecoration: "none",
                    color: "inherit",
                  }}
                >
                  <span>
                    {item.idea_preview}
                    <span style={{ display: "block", fontSize: 12, opacity: 0.55 }}>{new Date(item.created_at).toLocaleString()}</span>
                  </span>
                  <span style={{ flexShrink: 0 }}>
                    {item.status === "complete" ? (
                      <VerdictBadge verdict={item.overall_verdict} />
                    ) : item.status === "failed" ? (
                      <span style={{ color: "crimson", fontSize: 13 }}>Failed</span>
                    ) : (
                      <span style={{ fontSize: 13, opacity: 0.6 }}>In progress…</span>
                    )}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}
