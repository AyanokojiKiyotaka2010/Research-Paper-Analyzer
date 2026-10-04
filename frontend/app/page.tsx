import Link from "next/link";

export default function Home() {
  return (
    <main style={{ maxWidth: 480, margin: "80px auto", padding: "0 24px" }}>
      <h1>Research Paper Analyzer</h1>
      <p>Structural paper analysis, novelty checking, and your personal research corpus.</p>
      <div style={{ display: "flex", gap: 12, marginTop: 24 }}>
        <Link href="/login">Log in</Link>
        <Link href="/register">Register</Link>
      </div>
    </main>
  );
}
