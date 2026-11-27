"use client";

import { useCallback, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import NoveltyCheckView from "@/components/novelty/NoveltyCheckView";
import { IN_PROGRESS_STATUSES, type NoveltyCheckDetail } from "@/lib/novelty-types";

export default function NoveltyCheckPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const [check, setCheck] = useState<NoveltyCheckDetail | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    const res = await fetch(`/api/ideas/checks/${params.id}`);
    if (res.status === 401) {
      router.push("/login");
      return;
    }
    setCheck(res.ok ? await res.json() : null);
    setLoading(false);
  }, [params.id, router]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (!check || !IN_PROGRESS_STATUSES.has(check.status)) return;
    const interval = setInterval(load, 3000);
    return () => clearInterval(interval);
  }, [check, load]);

  async function handleDelete() {
    if (!window.confirm("Delete this check from your ledger?")) return;
    const res = await fetch(`/api/ideas/checks/${params.id}`, { method: "DELETE" });
    if (res.ok || res.status === 204) router.push("/ideas");
  }

  return (
    <main style={{ maxWidth: 900, margin: "60px auto", padding: "0 24px" }}>
      <Link href="/ideas">&larr; Idea Checker</Link>
      <h1 style={{ marginTop: 16 }}>Novelty check</h1>

      {loading ? (
        <p>Loading...</p>
      ) : !check ? (
        <p>Check not found.</p>
      ) : (
        <>
          <NoveltyCheckView check={check} />
          <p style={{ marginTop: 32 }}>
            <button type="button" onClick={handleDelete} style={{ color: "crimson" }}>
              Delete this check
            </button>
          </p>
        </>
      )}
    </main>
  );
}
