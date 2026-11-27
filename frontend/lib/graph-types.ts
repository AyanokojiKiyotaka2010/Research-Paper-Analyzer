export interface GraphNodeDto {
  id: string;
  label: string;
  kind: "claim" | "paper" | "reference";
  data: Record<string, unknown>;
}

export interface GraphEdgeDto {
  id: string;
  source: string;
  target: string;
  kind: string;
}

export interface GraphDto {
  nodes: GraphNodeDto[];
  edges: GraphEdgeDto[];
}

// Colors for structural block types in the dependency graph.
export const BLOCK_COLORS: Record<string, string> = {
  definition: "#d97706",
  theorem: "#2563eb",
  lemma: "#7c3aed",
  result: "#059669",
  other: "#6b7280",
};

// Stage 3.5 verdict categories. INCONCLUSIVE (the check could not examine
// enough to say anything) and NOT_COMPARED (a candidate the model never judged)
// are additions, so that "we couldn't tell" is never drawn as "no overlap".
export type Verdict =
  | "CONFIRMED_OVERLAP"
  | "RESULT_OVERLAP_METHOD_DIFFERS"
  | "PARTIAL_OVERLAP"
  | "NO_OVERLAP_FOUND"
  | "INCONCLUSIVE"
  | "NOT_COMPARED";

export const VERDICT_STYLE: Record<Verdict, { color: string; label: string }> = {
  CONFIRMED_OVERLAP: { color: "#dc2626", label: "Confirmed overlap" },
  RESULT_OVERLAP_METHOD_DIFFERS: { color: "#ea580c", label: "Same result, different method" },
  PARTIAL_OVERLAP: { color: "#ca8a04", label: "Partial overlap" },
  NO_OVERLAP_FOUND: { color: "#6b7280", label: "No overlap found" },
  INCONCLUSIVE: { color: "#7c3aed", label: "Inconclusive" },
  NOT_COMPARED: { color: "#cbd5e1", label: "Not compared" },
};
