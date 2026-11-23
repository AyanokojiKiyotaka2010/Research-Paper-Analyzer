"use client";

import { useMemo } from "react";
import { VERDICT_STYLE, type Verdict } from "@/lib/graph-types";

export interface SimilarityCandidate {
  id: string;
  title: string;
  /** Combined similarity, 0 (unrelated) to 1 (identical). */
  score: number;
  verdict: Verdict;
}

interface Props {
  ideaLabel: string;
  candidates: SimilarityCandidate[];
  selectedId?: string | null;
  onSelect?: (id: string) => void;
}

const SIZE = 640;
const CENTER = SIZE / 2;
const MIN_R = 56; // score 1.0 sits just outside the idea node
const MAX_R = 290; // score 0.0 sits at the outer edge
const GOLDEN_ANGLE = 2.399963; // spreads points evenly without overlap on a spiral
const RINGS = [0.75, 0.5, 0.25];

const radiusFor = (score: number) => MIN_R + (1 - Math.min(1, Math.max(0, score))) * (MAX_R - MIN_R);

/**
 * Stage 2.6 novelty-check visualization: the idea is the center node, and each
 * candidate is placed at a distance set by its similarity score, so closer
 * means more similar. Angles carry no meaning; they only keep nodes apart.
 * Phase 4 supplies the candidate data.
 */
export default function SimilarityMap({ ideaLabel, candidates, selectedId, onSelect }: Props) {
  const placed = useMemo(
    () =>
      [...candidates]
        .sort((a, b) => b.score - a.score)
        .map((c, i) => {
          const angle = i * GOLDEN_ANGLE;
          const r = radiusFor(c.score);
          return { ...c, x: CENTER + r * Math.cos(angle), y: CENTER + r * Math.sin(angle) };
        }),
    [candidates],
  );

  const presentVerdicts = Array.from(new Set(candidates.map((c) => c.verdict)));
  const selected = placed.find((p) => p.id === selectedId);

  return (
    <div>
      <svg viewBox={`0 0 ${SIZE} ${SIZE}`} role="img" aria-label="Similarity map of candidate papers around your idea" style={{ width: "100%", maxWidth: 640, height: "auto", border: "1px solid #ddd", borderRadius: 8 }}>
        {RINGS.map((s) => (
          <g key={s}>
            <circle cx={CENTER} cy={CENTER} r={radiusFor(s)} fill="none" stroke="#e5e7eb" strokeDasharray="4 4" />
            <text x={CENTER + radiusFor(s) + 4} y={CENTER - 4} fontSize="10" fill="#9ca3af">
              {s.toFixed(2)}
            </text>
          </g>
        ))}

        {placed.map((p) => (
          <line key={`l-${p.id}`} x1={CENTER} y1={CENTER} x2={p.x} y2={p.y} stroke="#e5e7eb" strokeWidth={selectedId === p.id ? 2 : 1} />
        ))}

        <circle cx={CENTER} cy={CENTER} r={26} fill="#111827" />
        <text x={CENTER} y={CENTER + 4} textAnchor="middle" fontSize="11" fill="#fff">
          Your idea
        </text>

        {placed.map((p) => (
          <g
            key={p.id}
            role="button"
            tabIndex={0}
            aria-label={`${p.title}, similarity ${p.score.toFixed(2)}, ${VERDICT_STYLE[p.verdict].label}`}
            onClick={() => onSelect?.(p.id)}
            onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && onSelect?.(p.id)}
            style={{ cursor: onSelect ? "pointer" : "default" }}
          >
            <title>{`${p.title} (similarity ${p.score.toFixed(2)})`}</title>
            <circle cx={p.x} cy={p.y} r={selectedId === p.id ? 12 : 9} fill={VERDICT_STYLE[p.verdict].color} stroke={selectedId === p.id ? "#111827" : "#fff"} strokeWidth={2} />
          </g>
        ))}
      </svg>

      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", fontSize: 12, marginTop: 8 }}>
        {presentVerdicts.map((v) => (
          <span key={v} style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
            <span style={{ width: 10, height: 10, borderRadius: "50%", background: VERDICT_STYLE[v].color }} />
            {VERDICT_STYLE[v].label}
          </span>
        ))}
        <span style={{ opacity: 0.6 }}>· closer to the center = more similar to "{ideaLabel}"</span>
      </div>

      {selected && (
        <p style={{ fontSize: 14 }}>
          <strong>{selected.title}</strong>
          <br />
          Similarity {selected.score.toFixed(2)} · {VERDICT_STYLE[selected.verdict].label}
        </p>
      )}
    </div>
  );
}
