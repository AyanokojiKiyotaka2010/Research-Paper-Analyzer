"use client";

import { useCallback, useMemo, useState } from "react";
import type { Core, ElementDefinition, LayoutOptions, StylesheetJson } from "cytoscape";
import { BLOCK_COLORS, type GraphDto, type GraphNodeDto } from "@/lib/graph-types";
import { useCytoscape } from "./useCytoscape";
import { useGraphData } from "./useGraphData";

const STYLE = [
  {
    selector: "node",
    style: {
      label: "data(label)",
      "text-wrap": "wrap",
      "text-max-width": "150px",
      "font-size": 11,
      "text-valign": "center",
      "text-halign": "center",
      color: "#ffffff",
      "background-color": "data(color)",
      shape: "round-rectangle",
      width: "label",
      height: "label",
      padding: "10px",
    },
  },
  {
    selector: "edge",
    style: {
      width: 2,
      "line-color": "#9ca3af",
      "target-arrow-color": "#9ca3af",
      "target-arrow-shape": "triangle",
      "curve-style": "bezier",
    },
  },
  { selector: ".dim", style: { opacity: 0.15 } },
  { selector: "node.selected", style: { "border-width": 3, "border-color": "#111827" } },
] as unknown as StylesheetJson;

const LAYOUT = {
  name: "dagre",
  rankDir: "TB",
  nodeSep: 30,
  rankSep: 60,
  padding: 20,
} as unknown as LayoutOptions;

function typeLabel(node: GraphNodeDto): string {
  const type = String(node.data.block_type ?? "other");
  const title = node.data.block_title as string | null | undefined;
  if (!title) return type;
  // Titles like "Lemma 2" already name the type; don't repeat it.
  return title.toLowerCase().startsWith(type.toLowerCase()) ? title : `${type} · ${title}`;
}

/** Presentational view: takes an already-loaded graph. */
export function DependencyGraphView({ graph }: { graph: GraphDto }) {
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const elements = useMemo<ElementDefinition[]>(
    () => [
      ...graph.nodes.map((n) => ({
        data: {
          id: n.id,
          label: n.label,
          color: BLOCK_COLORS[String(n.data.block_type)] ?? BLOCK_COLORS.other,
        },
      })),
      ...graph.edges.map((e) => ({ data: { id: e.id, source: e.source, target: e.target } })),
    ],
    [graph],
  );

  const onReady = useCallback((cy: Core) => {
    setSelectedId(null);
    const clear = () => cy.elements().removeClass("dim selected");

    cy.on("tap", "node", (evt) => {
      const node = evt.target;
      clear();
      // "Expanding" a node = everything it depends on plus everything that
      // depends on it, transitively; the rest of the graph is dimmed.
      const related = node.predecessors().union(node.successors()).union(node);
      cy.elements().not(related).addClass("dim");
      node.addClass("selected");
      setSelectedId(node.id());
    });
    cy.on("tap", (evt) => {
      if (evt.target === cy) {
        clear();
        setSelectedId(null);
      }
    });
  }, []);

  const { containerRef, cyRef } = useCytoscape({
    elements,
    style: STYLE,
    layout: LAYOUT,
    useDagre: true,
    onReady,
  });

  const byId = useMemo(() => new Map(graph.nodes.map((n) => [n.id, n])), [graph]);
  const selected = selectedId ? byId.get(selectedId) : undefined;
  const dependsOn = selected
    ? graph.edges.filter((e) => e.target === selected.id).map((e) => byId.get(e.source))
    : [];
  const supports = selected
    ? graph.edges.filter((e) => e.source === selected.id).map((e) => byId.get(e.target))
    : [];

  const presentTypes = Array.from(new Set(graph.nodes.map((n) => String(n.data.block_type ?? "other"))));

  function focusNode(id: string) {
    cyRef.current?.getElementById(id).emit("tap");
  }

  function NodeList({ items }: { items: (GraphNodeDto | undefined)[] }) {
    return (
      <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>
        {items.filter(Boolean).map((n) => (
          <li key={n!.id}>
            <button
              type="button"
              onClick={() => focusNode(n!.id)}
              style={{ background: "none", border: "none", padding: 0, textAlign: "left", cursor: "pointer", color: "#2563eb" }}
            >
              {n!.label}
            </button>
          </li>
        ))}
      </ul>
    );
  }

  return (
    <div>
      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", fontSize: 13, marginBottom: 8, alignItems: "center" }}>
        {presentTypes.map((t) => (
          <span key={t} style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
            <span style={{ width: 12, height: 12, borderRadius: 3, background: BLOCK_COLORS[t] ?? BLOCK_COLORS.other }} />
            {t}
          </span>
        ))}
        <button type="button" onClick={() => cyRef.current?.fit(undefined, 30)} style={{ marginLeft: "auto" }}>
          Fit to view
        </button>
      </div>

      {graph.edges.length === 0 && (
        <p style={{ fontSize: 13, opacity: 0.7, marginTop: 0 }}>
          No dependencies were linked between these claims. Linking is best-effort, so claims
          can appear unconnected even when the paper builds one on another.
        </p>
      )}

      <div style={{ display: "flex", gap: 16, flexWrap: "wrap" }}>
        <div
          ref={containerRef}
          style={{ flex: "1 1 460px", height: 520, border: "1px solid #ddd", borderRadius: 8 }}
        />
        <aside style={{ flex: "0 1 280px", fontSize: 14 }}>
          {selected ? (
            <>
              <div style={{ fontSize: 12, textTransform: "uppercase", opacity: 0.6 }}>{typeLabel(selected)}</div>
              <p style={{ marginTop: 4 }}>{String(selected.data.statement ?? selected.label)}</p>
              <strong>Depends on</strong>
              {dependsOn.length ? <NodeList items={dependsOn} /> : <p style={{ margin: "4px 0", opacity: 0.6 }}>Nothing linked.</p>}
              <strong>Supports</strong>
              {supports.length ? <NodeList items={supports} /> : <p style={{ margin: "4px 0", opacity: 0.6 }}>Nothing linked.</p>}
            </>
          ) : (
            <p style={{ opacity: 0.6 }}>
              Click a claim to see what it depends on and what depends on it. Click empty space to reset.
            </p>
          )}
        </aside>
      </div>
    </div>
  );
}

/** Fetches the graph for a paper, then renders it. */
export default function DependencyGraph({ paperId }: { paperId: string }) {
  const { graph, error } = useGraphData(paperId, "dependencies");

  if (error) return <p style={{ color: "crimson" }}>{error}</p>;
  if (!graph) return <p>Loading graph...</p>;
  if (graph.nodes.length === 0) {
    return (
      <p style={{ opacity: 0.7 }}>
        No claims were extracted from this paper, so there is nothing to graph. Claims are
        extracted only from theorem, lemma, and result sections.
      </p>
    );
  }
  return <DependencyGraphView graph={graph} />;
}
