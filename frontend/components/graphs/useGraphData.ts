"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import type { GraphDto } from "@/lib/graph-types";

export function useGraphData(paperId: string, kind: "dependencies" | "references") {
  const router = useRouter();
  const [graph, setGraph] = useState<GraphDto | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setGraph(null);
    setError(null);

    (async () => {
      const res = await fetch(`/api/papers/${paperId}/graph/${kind}`);
      if (cancelled) return;
      if (res.status === 401) {
        router.push("/login");
        return;
      }
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        setError(body.detail ?? "Could not load graph");
        return;
      }
      setGraph(await res.json());
    })();

    return () => {
      cancelled = true;
    };
  }, [paperId, kind, router]);

  return { graph, error };
}
