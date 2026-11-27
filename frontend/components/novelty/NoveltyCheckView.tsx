"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import SimilarityMap, { type SimilarityCandidate } from "@/components/graphs/SimilarityMap";
import type { Verdict } from "@/lib/graph-types";
import { IN_PROGRESS_STATUSES, STATUS_STEPS, type NoveltyCandidate, type NoveltyCheckDetail } from "@/lib/novelty-types";
import { VerdictBadge } from "./VerdictBadge";

const SOURCE_LABELS: Record<string, string> = { arxiv: "arXiv", semantic_scholar: "Semantic Scholar", corpus: "Your corpus" };
const SOURCE_COLORS: Record<string, string> = { ok: "#15803d", partial: "#b45309", failed: "#b91c1c", skipped: "#6b7280" };
const EVIDENCE_LABELS: Record<string, string> = {
  abstract_only: "judged from the abstract only",
  corpus_full_text: "judged from sections of the paper in your corpus",
  title_only: "judged from the title only (no abstract available)",
};

const CONFIDENCE_EXPLANATION: Record<string, string> = {
  NO_OVERLAP_FOUND:
    "Here confidence measures how thoroughly the sources were searched. It is never \"high\": not finding something is not proof that it doesn't exist.",
  INCONCLUSIVE: "Nothing could be examined well enough to say anything either way.",
  default: "Confidence reflects what the comparison could actually see; an abstract alone cannot support high confidence.",
};

/** Only https links are rendered as links; anything else is shown as plain text. */
function safeHref(url: string | null): string | null {
  return url && /^https:\/\//i.test(url) ? url : null;
}

function CandidateDetail({ c }: { c: NoveltyCandidate }) {
  const href = safeHref(c.url);
  return (
    <div style={{ marginTop: 8, padding: 12, background: "#f9fafb", borderRadius: 6, fontSize: 14 }}>
      {c.comparison_note && (
        <p style={{ margin: "0 0 8px", padding: 8, background: "#fef3c7", borderRadius: 4 }}>{c.comparison_note}</p>
      )}
      {c.compared ? (
        <>
          <p style={{ margin: "0 0 4px", opacity: 0.7 }}>
            Confidence: {c.confidence ?? "n/a"} · {EVIDENCE_LABELS[c.evidence_level] ?? c.evidence_level}
          </p>
          {c.mapping && (
            <p style={{ margin: "4px 0" }}>
              <strong>How it relates:</strong> {c.mapping}
            </p>
          )}
          {c.differences && (
            <p style={{ margin: "4px 0" }}>
              <strong>Differences:</strong> {c.differences}
            </p>
          )}
          {c.evidence_quote && (
            <p style={{ margin: "4px 0" }}>
              <strong>Supporting excerpt:</strong> &ldquo;{c.evidence_quote}&rdquo;{" "}
              {c.quote_verified === true && <span style={{ color: "#15803d" }}>✓ found in the paper text</span>}
              {c.quote_verified === false && <span style={{ color: "#b91c1c" }}>✗ not found in the paper text</span>}
            </p>
          )}
          {c.verification_hint && (
            <p style={{ margin: "4px 0" }}>
              <strong>To verify:</strong> {c.verification_hint}
            </p>
          )}
        </>
      ) : (
        !c.comparison_note && <p style={{ margin: 0, opacity: 0.7 }}>This paper was not compared.</p>
      )}
      <p style={{ margin: "8px 0 0", fontSize: 12, opacity: 0.6 }}>
        Retrieval score {c.combined_score.toFixed(2)} (embedding {c.embedding_score?.toFixed(2) ?? "n/a"}, keywords {c.lexical_score.toFixed(2)}) ·
        found via {(c.sources ?? []).map((s) => SOURCE_LABELS[s] ?? s).join(", ") || "unknown"}
      </p>
      <p style={{ margin: "4px 0 0", fontSize: 13 }}>
        {href && (
          <a href={href} target="_blank" rel="noreferrer noopener">
            Open paper
          </a>
        )}
        {c.corpus_paper_id && (
          <>
            {href && " · "}
            <Link href={`/papers/${c.corpus_paper_id}`}>View in your corpus</Link>
          </>
        )}
      </p>
    </div>
  );
}

/** Presentational view of one novelty check (works for in-progress, failed and complete). */
export default function NoveltyCheckView({ check }: { check: NoveltyCheckDetail }) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const inProgress = IN_PROGRESS_STATUSES.has(check.status);
  const stepIndex = STATUS_STEPS.findIndex((s) => s.status === check.status);

  const mapCandidates = useMemo<SimilarityCandidate[]>(
    () =>
      check.candidates.map((c) => ({
        id: c.id,
        title: c.title,
        score: c.combined_score,
        verdict: (c.relation ?? "NOT_COMPARED") as Verdict,
      })),
    [check.candidates],
  );

  return (
    <div>
      <section style={{ padding: 12, background: "#f9fafb", borderRadius: 8, marginBottom: 20 }}>
        <div style={{ fontSize: 12, textTransform: "uppercase", opacity: 0.6 }}>
          Your idea · checked {new Date(check.created_at).toLocaleString()}
        </div>
        <p style={{ margin: "6px 0 0", whiteSpace: "pre-wrap" }}>{check.idea_text}</p>
      </section>

      {inProgress && (
        <section style={{ marginBottom: 20 }}>
          <strong>
            Step {Math.max(stepIndex, 0) + 1} of {STATUS_STEPS.length}: {STATUS_STEPS[Math.max(stepIndex, 0)].label}
          </strong>
          <ol style={{ margin: "8px 0", paddingLeft: 20 }}>
            {STATUS_STEPS.map((s, i) => (
              <li key={s.status} style={{ opacity: i < stepIndex ? 0.5 : i === stepIndex ? 1 : 0.35, fontWeight: i === stepIndex ? 600 : 400 }}>
                {s.label}
                {i < stepIndex && " ✓"}
              </li>
            ))}
          </ol>
          <p style={{ fontSize: 13, opacity: 0.6, margin: 0 }}>
            This can take a minute or two: it makes a few rate-limited AI calls. The page refreshes by itself.
          </p>
        </section>
      )}

      {check.status === "failed" && (
        <p style={{ color: "#b91c1c", padding: 12, background: "#fee2e2", borderRadius: 6 }}>
          This check failed: {check.error_message ?? "unknown error"}
        </p>
      )}

      {check.status === "complete" && (
        <section style={{ padding: 16, border: "1px solid #ddd", borderRadius: 8, marginBottom: 24 }}>
          <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
            <VerdictBadge verdict={check.overall_verdict} large />
            <span>
              Confidence: <strong>{check.confidence ?? "n/a"}</strong>
            </span>
          </div>
          <p style={{ margin: "12px 0 4px" }}>{check.summary}</p>
          <p style={{ margin: 0, fontSize: 13, opacity: 0.65 }}>
            {CONFIDENCE_EXPLANATION[check.overall_verdict ?? ""] ?? CONFIDENCE_EXPLANATION.default}
          </p>

          {check.verification_notes && check.verification_notes.length > 0 && (
            <>
              <h3 style={{ fontSize: 15, marginBottom: 4 }}>What would change this verdict</h3>
              <ul style={{ marginTop: 4 }}>
                {check.verification_notes.map((n, i) => (
                  <li key={i} style={{ marginBottom: 4 }}>
                    {n}
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
      )}

      {check.sources_report && (
        <section style={{ marginBottom: 24 }}>
          <h3 style={{ fontSize: 15 }}>Sources checked</h3>
          <table style={{ borderCollapse: "collapse", fontSize: 14, width: "100%" }}>
            <thead>
              <tr style={{ textAlign: "left", opacity: 0.6 }}>
                <th style={{ padding: "4px 8px 4px 0" }}>Source</th>
                <th>Result</th>
                <th>Queries</th>
                <th>Papers found</th>
                <th>Note</th>
              </tr>
            </thead>
            <tbody>
              {check.sources_report.map((r) => (
                <tr key={r.name} style={{ borderTop: "1px solid #eee" }}>
                  <td style={{ padding: "6px 8px 6px 0" }}>{SOURCE_LABELS[r.name] ?? r.name}</td>
                  <td style={{ color: SOURCE_COLORS[r.status], fontWeight: 600 }}>{r.status}</td>
                  <td>{r.queries_run ? `${r.queries_run - r.queries_failed}/${r.queries_run}` : "–"}</td>
                  <td>{r.count}</td>
                  <td style={{ opacity: 0.7 }}>{r.error ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {check.fingerprint && (
        <section style={{ marginBottom: 24 }}>
          <h3 style={{ fontSize: 15 }}>How your idea was read</h3>
          <p style={{ margin: "4px 0" }}>
            <strong>Core construct:</strong> {check.fingerprint.core_construct}
          </p>
          <p style={{ margin: "4px 0" }}>
            <strong>Domain:</strong> {check.fingerprint.target_domain || "n/a"} · <strong>Method:</strong>{" "}
            {check.fingerprint.method_type || "n/a"}
          </p>
          {check.fingerprint.key_parameters.length > 0 && (
            <p style={{ margin: "4px 0" }}>
              <strong>Key parameters:</strong> {check.fingerprint.key_parameters.join(", ")}
            </p>
          )}
          <p style={{ margin: "4px 0", fontSize: 13, opacity: 0.7 }}>
            Searched for: {check.fingerprint.search_queries.map((q) => `“${q}”`).join(", ")}. If this misreads your idea, the
            results will too; rephrase it and re-check.
          </p>
        </section>
      )}

      {check.candidates.length > 0 && (
        <section>
          <h3 style={{ fontSize: 15 }}>Papers compared ({check.candidates.length})</h3>
          <div style={{ display: "flex", gap: 20, flexWrap: "wrap", alignItems: "flex-start" }}>
            <div style={{ flex: "1 1 360px", maxWidth: 520 }}>
              <SimilarityMap ideaLabel="your idea" candidates={mapCandidates} selectedId={selectedId} onSelect={setSelectedId} />
              <p style={{ fontSize: 12, opacity: 0.6 }}>
                Distance from the center shows the retrieval score (a heuristic blend of embedding and keyword similarity),
                not the verdict. Color shows the verdict.
              </p>
            </div>
            <ul style={{ flex: "1 1 320px", listStyle: "none", padding: 0, margin: 0 }}>
              {check.candidates.map((c) => (
                <li key={c.id} style={{ marginBottom: 8 }}>
                  <button
                    type="button"
                    onClick={() => setSelectedId(selectedId === c.id ? null : c.id)}
                    style={{
                      width: "100%",
                      textAlign: "left",
                      padding: 10,
                      cursor: "pointer",
                      border: selectedId === c.id ? "2px solid #111827" : "1px solid #ddd",
                      borderRadius: 6,
                      background: "transparent",
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", gap: 8, alignItems: "flex-start" }}>
                      <span>
                        <strong>{c.title}</strong>
                        {c.year && <span style={{ opacity: 0.6 }}> · {c.year}</span>}
                      </span>
                      <VerdictBadge verdict={c.relation ?? "NOT_COMPARED"} />
                    </div>
                  </button>
                  {selectedId === c.id && <CandidateDetail c={c} />}
                </li>
              ))}
            </ul>
          </div>
        </section>
      )}
    </div>
  );
}
