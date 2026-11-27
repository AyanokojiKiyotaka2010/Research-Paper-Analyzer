export interface SourceReport {
  name: string;
  status: "ok" | "partial" | "failed" | "skipped";
  queries_run: number;
  queries_failed: number;
  count: number;
  error: string | null;
}

export interface NoveltyCandidate {
  id: string;
  rank: number;
  title: string;
  authors: string[] | null;
  year: number | null;
  url: string | null;
  arxiv_id: string | null;
  doi: string | null;
  corpus_paper_id: string | null;
  sources: string[] | null;
  abstract: string | null;
  evidence_level: "abstract_only" | "corpus_full_text" | "title_only";
  lexical_score: number;
  embedding_score: number | null;
  combined_score: number;
  compared: boolean;
  relation: string | null;
  confidence: string | null;
  mapping: string | null;
  differences: string | null;
  evidence_quote: string | null;
  quote_verified: boolean | null;
  verification_hint: string | null;
  comparison_note: string | null;
}

export interface NoveltyCheckDetail {
  id: string;
  idea_text: string;
  fingerprint: {
    core_construct: string;
    target_domain: string;
    method_type: string;
    key_parameters: string[];
    search_queries: string[];
  } | null;
  status: string;
  error_message: string | null;
  overall_verdict: string | null;
  confidence: string | null;
  summary: string | null;
  verification_notes: string[] | null;
  sources_report: SourceReport[] | null;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
  candidates: NoveltyCandidate[];
}

export interface NoveltyCheckListItem {
  id: string;
  idea_preview: string;
  status: string;
  overall_verdict: string | null;
  confidence: string | null;
  created_at: string;
}

export const IN_PROGRESS_STATUSES = new Set(["pending", "fingerprinting", "retrieving", "ranking", "comparing"]);

export const STATUS_STEPS: { status: string; label: string }[] = [
  { status: "pending", label: "Queued" },
  { status: "fingerprinting", label: "Reading your idea" },
  { status: "retrieving", label: "Searching arXiv, Semantic Scholar and your corpus" },
  { status: "ranking", label: "Ranking candidates" },
  { status: "comparing", label: "Comparing candidates with your idea" },
];
