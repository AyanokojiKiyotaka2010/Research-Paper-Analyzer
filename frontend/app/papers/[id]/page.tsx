"use client";

import { useCallback, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import DependencyGraph from "@/components/graphs/DependencyGraph";
import ReferenceGraph from "@/components/graphs/ReferenceGraph";

interface Block {
  id: string;
  block_type: string;
  sequence: number;
  title: string | null;
  content: string;
}

interface Claim {
  id: string;
  statement: string;
  source_block_id: string;
  depends_on: string[];
}

interface Reference {
  id: string;
  title: string | null;
  authors: string | null;
  year: number | null;
  field: string | null;
  resolved_via: string | null;
}

interface PaperDetail {
  id: string;
  source_type: string;
  title: string | null;
  authors: string[] | null;
  abstract: string | null;
  published_year: number | null;
  field: string | null;
  status: string;
  error_message: string | null;
  blocks: Block[];
  claims: Claim[];
  references: Reference[];
}

const IN_PROGRESS = new Set(["pending", "fetching", "parsing", "decomposing", "embedding"]);

export default function PaperDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const [paper, setPaper] = useState<PaperDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState<"overview" | "dependencies" | "references">("overview");

  const loadPaper = useCallback(async () => {
    const res = await fetch(`/api/papers/${params.id}`);
    if (res.status === 401) {
      router.push("/login");
      return;
    }
    if (res.status === 404) {
      setPaper(null);
      setLoading(false);
      return;
    }
    if (res.ok) {
      setPaper(await res.json());
    }
    setLoading(false);
  }, [params.id, router]);

  useEffect(() => {
    loadPaper();
  }, [loadPaper]);

  useEffect(() => {
    if (!paper || !IN_PROGRESS.has(paper.status)) return;
    const interval = setInterval(loadPaper, 3000);
    return () => clearInterval(interval);
  }, [paper, loadPaper]);

  if (loading) {
    return (
      <main style={{ maxWidth: 800, margin: "60px auto", padding: "0 24px" }}>
        <p>Loading...</p>
      </main>
    );
  }

  if (!paper) {
    return (
      <main style={{ maxWidth: 800, margin: "60px auto", padding: "0 24px" }}>
        <p>Paper not found.</p>
        <Link href="/papers">Back to papers</Link>
      </main>
    );
  }

  return (
    <main style={{ maxWidth: 800, margin: "60px auto", padding: "0 24px" }}>
      <Link href="/papers">&larr; Papers</Link>

      <h1 style={{ marginTop: 16 }}>{paper.title ?? "(title pending)"}</h1>

      {paper.authors && paper.authors.length > 0 && (
        <p style={{ opacity: 0.7 }}>{paper.authors.join(", ")}</p>
      )}

      <p style={{ fontSize: 13 }}>
        Status: <strong>{paper.status}</strong>
        {IN_PROGRESS.has(paper.status) && " — refreshing automatically..."}
      </p>

      {paper.status === "failed" && paper.error_message && (
        <p style={{ color: "crimson", padding: 12, background: "#fee", borderRadius: 6 }}>
          {paper.error_message}
        </p>
      )}

      {paper.status === "complete" && (
        <div style={{ display: "flex", gap: 8, marginTop: 16, borderBottom: "1px solid #ddd" }}>
          {(
            [
              ["overview", "Overview"],
              ["dependencies", "Dependency graph"],
              ["references", "Reference graph"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setTab(key)}
              style={{
                padding: "8px 12px",
                border: "none",
                background: "transparent",
                cursor: "pointer",
                fontWeight: tab === key ? 700 : 400,
                borderBottom: tab === key ? "2px solid #111827" : "2px solid transparent",
              }}
            >
              {label}
            </button>
          ))}
        </div>
      )}

      {paper.status === "complete" && tab === "dependencies" && (
        <section style={{ marginTop: 24 }}>
          <DependencyGraph paperId={paper.id} />
        </section>
      )}

      {paper.status === "complete" && tab === "references" && (
        <section style={{ marginTop: 24 }}>
          <ReferenceGraph paperId={paper.id} />
        </section>
      )}

      {(tab === "overview" || paper.status !== "complete") && (
        <>
      {paper.abstract && (
        <section style={{ marginTop: 24 }}>
          <h2 style={{ fontSize: 16 }}>Abstract</h2>
          <p>{paper.abstract}</p>
        </section>
      )}

      {paper.claims.length > 0 && (
        <section style={{ marginTop: 24 }}>
          <h2 style={{ fontSize: 16 }}>Claims ({paper.claims.length})</h2>
          <ul>
            {paper.claims.map((c) => (
              <li key={c.id} style={{ marginBottom: 8 }}>
                {c.statement}
                {c.depends_on.length > 0 && (
                  <span style={{ fontSize: 12, opacity: 0.6 }}>
                    {" "}
                    (depends on {c.depends_on.length} other claim{c.depends_on.length > 1 ? "s" : ""})
                  </span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {paper.blocks.length > 0 && (
        <section style={{ marginTop: 24 }}>
          <h2 style={{ fontSize: 16 }}>Structure ({paper.blocks.length} blocks)</h2>
          <ul style={{ listStyle: "none", padding: 0 }}>
            {paper.blocks.map((b) => (
              <li key={b.id} style={{ marginBottom: 12, padding: 12, border: "1px solid #eee", borderRadius: 6 }}>
                <div style={{ fontSize: 12, textTransform: "uppercase", opacity: 0.5 }}>
                  {b.block_type} {b.title && `— ${b.title}`}
                </div>
                <p style={{ margin: "4px 0 0" }}>{b.content.slice(0, 280)}{b.content.length > 280 ? "..." : ""}</p>
              </li>
            ))}
          </ul>
        </section>
      )}

      {paper.references.length > 0 && (
        <section style={{ marginTop: 24 }}>
          <h2 style={{ fontSize: 16 }}>References ({paper.references.length})</h2>
          <ul>
            {paper.references.map((r) => (
              <li key={r.id} style={{ marginBottom: 4 }}>
                {r.title ?? "(untitled)"}
                {r.year && ` (${r.year})`}
                {r.field && <span style={{ fontSize: 12, opacity: 0.6 }}> · {r.field}</span>}
                {!r.resolved_via && <span style={{ fontSize: 12, opacity: 0.5 }}> · unresolved</span>}
              </li>
            ))}
          </ul>
        </section>
      )}
        </>
      )}
    </main>
  );
}
