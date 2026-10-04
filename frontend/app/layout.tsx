import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Research Paper Analyzer",
  description: "Personal research corpus, novelty-checking, and paper analysis",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body style={{ fontFamily: "system-ui, sans-serif", margin: 0 }}>{children}</body>
    </html>
  );
}
