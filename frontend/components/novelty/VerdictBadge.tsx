import { VERDICT_STYLE, type Verdict } from "@/lib/graph-types";

export function VerdictBadge({ verdict, large = false }: { verdict: string | null; large?: boolean }) {
  const style = verdict && verdict in VERDICT_STYLE ? VERDICT_STYLE[verdict as Verdict] : null;
  const color = style?.color ?? "#9ca3af";
  return (
    <span
      style={{
        display: "inline-block",
        padding: large ? "4px 12px" : "2px 8px",
        borderRadius: 999,
        fontSize: large ? 15 : 12,
        fontWeight: 600,
        color: "#fff",
        background: color,
        whiteSpace: "nowrap",
      }}
    >
      {style?.label ?? "Pending"}
    </span>
  );
}
