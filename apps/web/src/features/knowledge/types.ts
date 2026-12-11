export type Job = {
  id: string;
  source_version: number;
  kind: "ingest" | "reprocess";
  status: "QUEUED" | "RUNNING" | "SUCCEEDED" | "FAILED";
  stage: "extract" | "chunk" | "embed" | "index" | null;
  attempts: number;
  error_code: string | null;
  started_at: string | null;
  finished_at: string | null;
};

export type Source = {
  id: string;
  business_id: string | null;
  title: string;
  file_type: "pdf" | "docx" | "txt";
  original_filename: string;
  checksum: string;
  size_bytes: number;
  rights_basis: string;
  scan_mode: string;
  status: "processing" | "ready" | "active" | "failed" | "deleted";
  version: number;
  approved_version: number | null;
  approved_at: string | null;
  expires_at: string | null;
  processed_at: string | null;
  error_code: string | null;
  chunk_count: number;
  created_at: string;
  job: Job | null;
};

export type ChunkPreview = {
  chunk_no: number;
  page: number | null;
  text: string;
  suspicious: boolean;
  source_version: number;
};

export type Evidence = {
  kind: "document" | "structured_fact";
  source_id: string | null;
  title: string;
  version: number | null;
  chunk_no: number | null;
  page: number | null;
  text: string;
  score: number;
  suspicious: boolean;
};

export type SearchResult = {
  status: "ANSWERED" | "ABSTAINED";
  reason: string | null;
  answer: string | null;
  evidence: Evidence[];
};

export const RIGHTS: readonly (readonly [string, string])[] = [
  ["", "Choose…"],
  ["owned", "We own it"],
  ["licensed", "Licensed to us"],
  ["customer_provided", "Provided by a customer for this use"],
  ["public_permitted", "Public, and its terms allow this use"],
];

export const STATUS_LABEL: Record<Source["status"], string> = {
  processing: "Processing",
  ready: "Ready — needs approval",
  active: "Approved",
  failed: "Failed",
  deleted: "Deleted",
};

export const ERROR_LABEL: Record<string, string> = {
  NO_TEXT_EXTRACTED: "No text could be extracted (scanned images are not supported yet).",
  EXTRACTION_FAILED: "The file could not be read.",
  EXTRACTION_TIMEOUT: "Reading the file took too long.",
  EXTRACTION_OUTPUT_TOO_LARGE: "The file contains too much text.",
  OBJECT_MISSING: "The stored file is missing.",
};
