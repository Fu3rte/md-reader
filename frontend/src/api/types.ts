/** Card shown on home page */
export interface DocumentSummary {
  id: string;
  title: string;
  summary: string;
  tags: string[];
  created_at: string;
  section_count: number;
}

/** Full document detail for reader page */
export interface DocumentDetail {
  id: string;
  title: string;
  html: string | null;
  status: "pending" | "processing" | "done" | "failed";
  section_count: number;
  created_at: string;
}

/** Upload response */
export interface UploadResponse {
  document_id: string;
  title: string;
  cached?: boolean;
}

/** Conversion progress (polled) */
export interface ProgressResponse {
  current_batch: number;
  total_batches: number;
  status: string;
}
