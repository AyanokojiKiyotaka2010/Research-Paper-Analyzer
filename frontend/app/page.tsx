"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";

interface PaperListItem {
  id: string;
  source_type: "arxiv" | "doi" | "upload";
  title: string | null;
  published_year: number | null;
  field: string | null;
  status: string;
  created_at: string;
}

const STATUS_LABELS: Record<string, string> = {
  pending: "Queued",
  fetching: "Fetching",
  parsing: "Parsing",
  decomposing: "Analyzing structure",
  embedding: "Generating embeddings",
  complete: "Complete",
  failed: "Failed",
};

const IN_PROGRESS = new Set(["pending", "fetching", "parsing", "decomposing", "embedding"]);

export default function PapersPage() {
  const router = useRouter();
  const [papers, setPapers] = useState<PaperListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [mode, setMode] = useState<"arxiv" | "doi" | "upload">("arxiv");
  const [arxivId, setArxivId] = useState("");
  const [doi, setDoi] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadPapers = useCallback(async () => {
    const res = await fetch("/api/papers");
    if (res.status === 401) {
      router.push("/login");
      return;
    }
    if (res.ok) {
      setPapers(await res.json());
    }
    setLoading(false);
  }, [router]);

  useEffect(() => {
    loadPapers();
  }, [loadPapers]);

  // Poll while any paper is still in progress — stops automatically once
  // nothing is in a non-terminal state, so this doesn't poll forever.
  useEffect(() => {
    const hasInProgress = papers.some((p) => IN_PROGRESS.has(p.status));
    if (!hasInProgress) return;

    const interval = setInterval(loadPapers, 4000);
    return () => clearInterval(interval);
  }, [papers, loadPapers]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);

    try {
      let res: Response;

      if (mode === "arxiv") {
        res = await fetch("/api/papers/ingest/arxiv", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ arxiv_id: arxivId }),
        });
      } else if (mode === "doi") {
        res = await fetch("/api/papers/ingest/doi", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ doi }),
        });
      } else {
        if (!file) {
          setError("Choose a PDF file first");
          setSubmitting(false);
          return;
        }
        const formData = new FormData();
        formData.append("file", file);
        res = await fetch("/api/papers/ingest/upload", { method: "POST", body: formData });
      }

      if (!res.ok) {
        const data = await res.json();
        setError(data.detail ?? "Ingestion failed to start");
        setSubmitting(false);
        return;
      }

      setArxivId("");
      setDoi("");
      setFile(null);
      await loadPapers();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main style={{ maxWidth: 720, margin: "60px auto", padding: "0 24px" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <h1>Papers</h1>
        <Link href="/dashboard">Dashboard</Link>
      </div>

      <section style={{ marginTop: 24, padding: 16, border: "1px solid #ddd", borderRadius: 8 }}>
        <h2 style={{ marginTop: 0, fontSize: 18 }}>Ingest a paper</h2>

        <div style={{ display: "flex", gap: 8, marginBottom: 16 }}>
          {(["arxiv", "doi", "upload"] as const).map((m) => (
            <button
              key={m}
              onClick={() => setMode(m)}
              type="button"
              style={{
                padding: "4px 12px",
                fontWeight: mode === m ? 700 : 400,
                background: mode === m ? "#eee" : "transparent",
              }}
            >
              {m === "arxiv" ? "arXiv ID" : m === "doi" ? "DOI" : "Upload PDF"}
            </button>
          ))}
        </div>

        <form onSubmit={handleSubmit} style={{ display: "flex", gap: 8 }}>
          {mode === "arxiv" && (
            <input
              type="text"
              placeholder="e.g. 2401.12345 or arxiv.org/abs/2401.12345"
              value={arxivId}
              onChange={(e) => setArxivId(e.target.value)}
              style={{ flex: 1 }}
              required
            />
          )}
          {mode === "doi" && (
            <input
              type="text"
              placeholder="e.g. 10.1000/xyz123"
              value={doi}
              onChange={(e) => setDoi(e.target.value)}
              style={{ flex: 1 }}
              required
            />
          )}
          {mode === "upload" && (
            <input
              type="file"
              accept="application/pdf"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              style={{ flex: 1 }}
              required
            />
          )}
          <button type="submit" disabled={submitting}>
            {submitting ? "Starting..." : "Ingest"}
          </button>
        </form>
        {error && <p style={{ color: "crimson", marginTop: 8 }}>{error}</p>}
        <p style={{ fontSize: 13, opacity: 0.6, marginTop: 8 }}>
          Ingestion runs in the background — this page refreshes automatically while a paper is
          processing.
        </p>
      </section>

      <section style={{ marginTop: 32 }}>
        {loading ? (
          <p>Loading...</p>
        ) : papers.length === 0 ? (
          <p style={{ opacity: 0.6 }}>No papers ingested yet.</p>
        ) : (
          <ul style={{ listStyle: "none", padding: 0, display: "flex", flexDirection: "column", gap: 8 }}>
            {papers.map((p) => (
              <li key={p.id}>
                <Link
                  href={`/papers/${p.id}`}
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    padding: 12,
                    border: "1px solid #ddd",
                    borderRadius: 6,
                    textDecoration: "none",
                    color: "inherit",
                  }}
                >
                  <span>
                    <strong>{p.title ?? `(${p.source_type} — fetching title...)`}</strong>
                    {p.published_year && <span style={{ opacity: 0.6 }}> · {p.published_year}</span>}
                    {p.field && <span style={{ opacity: 0.6 }}> · {p.field}</span>}
                  </span>
                  <span
                    style={{
                      fontSize: 13,
                      color: p.status === "failed" ? "crimson" : p.status === "complete" ? "green" : "#666",
                    }}
                  >
                    {STATUS_LABELS[p.status] ?? p.status}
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
