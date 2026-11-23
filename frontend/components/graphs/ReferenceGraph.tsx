"use client";

import { useCallback, useMemo, useState } from "react";
import type { Core, ElementDefinition, LayoutOptions, StylesheetJson } from "cytoscape";
import type { GraphDto } from "@/lib/graph-types";
import { useCytoscape } from "./useCytoscape";
import { useGraphData } from "./useGraphData";

const FIELD_PALETTE = ["#2563eb", "#dc2626", "#059669", "#d97706", "#7c3aed", "#db2777", "#0891b2", "#65a30d", "#9333ea", "#ea580c"];
const NEUTRAL = "#9ca3af";
const CENTER_COLOR = "#111827";

const STYLE = [
  {
    selector: "node",
    style: {
      "background-color": "data(color)",
      width: 18,
      height: 18,
      "font-size": 11,
      "text-wrap": "wrap",
      "text-max-width": "180px",
      "text-valign": "bottom",
      "text-margin-y": 4,
    },
  },
  { selector: "node[kind = 'paper']", style: { width: 34, height: 34, label: "data(label)", "font-weight": "bold" } },
  // Unresolved references are drawn hollow so they stand out as "not verified".
  { selector: "node.unresolved", style: { "background-opacity": 0.3, "border-width": 2, "border-color": "data(color)" } },
  // Labels for references are hidden until hover/selection to avoid clutter.
  {
    selector: "node.show-label",
    style: { label: "data(label)", "text-background-color": "#ffffff", "text-background-opacity": 0.9, "text-background-padding": "2px", "z-index": 10 },
  },
  { selector: "node.selected", style: { "border-width": 3, "border-color": "#111827" } },
  { selector: "edge", style: { width: 1, "line-color": "#d1d5db", "curve-style": "straight", opacity: 0.7 } },
] as unknown as StylesheetJson;

// Inner ring = references that resolved against CrossRef/Semantic Scholar,
// outer ring = references that could not be resolved.
const LAYOUT = {
  name: "concentric",
  concentric: (n: { data: (k: string) => unknown }) => (n.data("kind") === "paper" ? 10 : n.data("resolved") ? 2 : 1),
  levelWidth: () => 1,
  minNodeSpacing: 14,
  padding: 30,
  animate: false,
} as unknown as LayoutOptions;

type ColorMode = "field" | "year";

function yearColor(year: number, min: number, max: number): string {
  const t = max === min ? 1 : (year - min) / (max - min);
  const lightness = Math.round(78 - t * 43); // older = light, newer = dark
  return `hsl(215, 70%, ${lightness}%)`;
}

export function ReferenceGraphView({ graph }: { graph: GraphDto }) {
  const [mode, setMode] = useState<ColorMode>("field");
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const refs = useMemo(() => graph.nodes.filter((n) => n.kind === "reference"), [graph]);

  const fieldColors = useMemo(() => {
    const fields = Array.from(new Set(refs.map((r) => r.data.field as string | null).filter((f): f is string => !!f))).sort();
    return new Map(fields.map((f, i) => [f, FIELD_PALETTE[i % FIELD_PALETTE.length]]));
  }, [refs]);

  const [minYear, maxYear] = useMemo(() => {
    const years = refs.map((r) => r.data.year as number | null).filter((y): y is number => typeof y === "number");
    return years.length ? [Math.min(...years), Math.max(...years)] : [0, 0];
  }, [refs]);

  const elements = useMemo<ElementDefinition[]>(() => {
    const nodes = graph.nodes.map((n) => {
      let color = NEUTRAL;
      if (n.kind === "paper") color = CENTER_COLOR;
      else if (mode === "field") color = fieldColors.get(n.data.field as string) ?? NEUTRAL;
      else if (typeof n.data.year === "number") color = yearColor(n.data.year, minYear, maxYear);

      const resolved = n.kind === "paper" || !!n.data.resolved_via;
      return {
        data: { id: n.id, label: n.label, kind: n.kind, color, resolved },
        classes: resolved ? "" : "unresolved",
      };
    });
    const edges = graph.edges.map((e) => ({ data: { id: e.id, source: e.source, target: e.target } }));
    return [...nodes, ...edges];
  }, [graph, mode, fieldColors, minYear, maxYear]);

  const onReady = useCallback((cy: Core) => {
    setSelectedId(null);
    cy.on("mouseover", "node[kind = 'reference']", (evt) => evt.target.addClass("show-label"));
    cy.on("mouseout", "node[kind = 'reference']", (evt) => {
      if (!evt.target.hasClass("selected")) evt.target.removeClass("show-label");
    });
    cy.on("tap", "node[kind = 'reference']", (evt) => {
      cy.nodes().removeClass("selected show-label");
      evt.target.addClass("selected show-label");
      setSelectedId(evt.target.id());
    });
    cy.on("tap", (evt) => {
      if (evt.target === cy) {
        cy.nodes().removeClass("selected show-label");
        setSelectedId(null);
      }
    });
  }, []);

  const { containerRef, cyRef } = useCytoscape({ elements, style: STYLE, layout: LAYOUT, onReady });

  const selected = refs.find((r) => r.id === selectedId);
  const resolvedCount = refs.filter((r) => r.data.resolved_via).length;
  const doi = selected?.data.doi as string | null | undefined;

  return (
    <div>
      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", fontSize: 13, marginBottom: 8, alignItems: "center" }}>
        <span>
          {refs.length} references · {resolvedCount} resolved
        </span>
        <span style={{ display: "inline-flex", gap: 4 }}>
          Color by:
          {(["field", "year"] as const).map((m) => (
            <button
              key={m}
              type="button"
              onClick={() => setMode(m)}
              style={{ fontWeight: mode === m ? 700 : 400, background: mode === m ? "#eee" : "transparent" }}
            >
              {m}
            </button>
          ))}
        </span>
        <button type="button" onClick={() => cyRef.current?.fit(undefined, 30)} style={{ marginLeft: "auto" }}>
          Fit to view
        </button>
      </div>

      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", fontSize: 12, marginBottom: 8, alignItems: "center" }}>
        {mode === "field" ? (
          <>
            {Array.from(fieldColors.entries()).map(([f, c]) => (
              <span key={f} style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                <span style={{ width: 10, height: 10, borderRadius: "50%", background: c }} />
                {f}
              </span>
            ))}
            <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
              <span style={{ width: 10, height: 10, borderRadius: "50%", background: NEUTRAL }} />
              field unknown
            </span>
          </>
        ) : minYear ? (
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            {minYear}
            <span style={{ width: 120, height: 10, borderRadius: 5, background: `linear-gradient(to right, ${yearColor(minYear, minYear, maxYear)}, ${yearColor(maxYear, minYear, maxYear)})` }} />
            {maxYear}
          </span>
        ) : (
          <span style={{ opacity: 0.6 }}>No publication years available.</span>
        )}
        <span style={{ opacity: 0.6 }}>· hollow nodes on the outer ring are unresolved references</span>
      </div>

      <div style={{ display: "flex", gap: 16, flexWrap: "wrap" }}>
        <div ref={containerRef} style={{ flex: "1 1 460px", height: 520, border: "1px solid #ddd", borderRadius: 8 }} />
        <aside style={{ flex: "0 1 280px", fontSize: 14 }}>
          {selected ? (
            <>
              <strong>{(selected.data.title as string | null) ?? selected.label}</strong>
              <p style={{ margin: "4px 0", opacity: 0.7 }}>
                {[selected.data.authors as string | null, selected.data.year as number | null, selected.data.field as string | null]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
              {doi && (
                <p style={{ margin: "4px 0" }}>
                  <a href={`https://doi.org/${doi.split("/").map(encodeURIComponent).join("/")}`} target="_blank" rel="noreferrer noopener">
                    {doi}
                  </a>
                </p>
              )}
              {selected.data.abstract ? <p>{String(selected.data.abstract)}</p> : <p style={{ opacity: 0.6 }}>No abstract available.</p>}
              <p style={{ fontSize: 12, opacity: 0.6 }}>
                {selected.data.resolved_via ? `Resolved via ${String(selected.data.resolved_via).replace("_", " ")}` : "Unresolved: showing the bibliography entry as extracted."}
              </p>
            </>
          ) : (
            <p style={{ opacity: 0.6 }}>Hover a node to see its title, click it for details.</p>
          )}
        </aside>
      </div>
    </div>
  );
}

export default function ReferenceGraph({ paperId }: { paperId: string }) {
  const { graph, error } = useGraphData(paperId, "references");

  if (error) return <p style={{ color: "crimson" }}>{error}</p>;
  if (!graph) return <p>Loading graph...</p>;
  if (graph.nodes.filter((n) => n.kind === "reference").length === 0) {
    return (
      <p style={{ opacity: 0.7 }}>
        No references were extracted for this paper. That is expected for DOI-only papers and
        for PDFs parsed with the PyMuPDF fallback, since neither provides a bibliography.
      </p>
    );
  }
  return <ReferenceGraphView graph={graph} />;
}
