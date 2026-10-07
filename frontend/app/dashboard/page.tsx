"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";

interface User {
  id: string;
  email: string;
  role: string;
  is_active: boolean;
}

export default function DashboardPage() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function loadUser() {
      const res = await fetch("/api/auth/me");

      if (res.ok) {
        setUser(await res.json());
        setLoading(false);
        return;
      }

      // Access token may have expired — try a silent refresh, then retry once.
      const refreshRes = await fetch("/api/auth/refresh", { method: "POST" });
      if (refreshRes.ok) {
        const retryRes = await fetch("/api/auth/me");
        if (retryRes.ok) {
          setUser(await retryRes.json());
          setLoading(false);
          return;
        }
      }

      router.push("/login");
    }

    loadUser();
  }, [router]);

  async function handleLogout() {
    await fetch("/api/auth/logout", { method: "POST" });
    router.push("/login");
  }

  if (loading) {
    return (
      <main style={{ maxWidth: 720, margin: "80px auto", padding: "0 24px" }}>
        <p>Loading...</p>
      </main>
    );
  }

  return (
    <main style={{ maxWidth: 720, margin: "80px auto", padding: "0 24px" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <h1>Dashboard</h1>
        <button onClick={handleLogout}>Log out</button>
      </div>

      {user && (
        <p>
          Signed in as <strong>{user.email}</strong> ({user.role})
        </p>
      )}

      {/* Idea Checker (Phase 4) and Corpus (Phase 7) are still placeholders;
          Paper Explorer is live now that Phase 2 is built. */}
      <nav style={{ display: "flex", gap: 16, marginTop: 32 }}>
        <Link href="/papers">Paper Explorer</Link>
        <span style={{ opacity: 0.5 }}>Idea Checker (coming in Phase 4)</span>
        <span style={{ opacity: 0.5 }}>Corpus (coming in Phase 7)</span>
      </nav>
    </main>
  );
}
