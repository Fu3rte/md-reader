import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "@/lib/apiClient";
import type {
  DocumentSummary,
  DocumentDetail,
  UploadResponse,
  ProgressResponse,
} from "./types";

/** Upload a Markdown file */
export async function uploadDocument(file: File): Promise<UploadResponse> {
  const form = new FormData();
  form.append("file", file);
  const { data } = await apiClient.post<UploadResponse>("/upload", form);
  return data;
}

/** List converted documents */
export async function getDocuments(): Promise<DocumentSummary[]> {
  const { data } = await apiClient.get<DocumentSummary[]>("/documents");
  return data;
}

/** Get single document detail */
export async function getDocument(id: string): Promise<DocumentDetail> {
  const { data } = await apiClient.get<DocumentDetail>(`/documents/${id}`);
  return data;
}

/** Poll conversion progress */
export async function getProgress(id: string): Promise<ProgressResponse> {
  const { data } = await apiClient.get<ProgressResponse>(
    `/documents/${id}/progress`,
  );
  return data;
}

/* ── TanStack Query hooks ── */

export function useUpload() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: uploadDocument,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["documents"] });
    },
  });
}

export function useDocuments() {
  return useQuery({
    queryKey: ["documents"],
    queryFn: getDocuments,
    refetchInterval: false,
  });
}

export function useDocument(id: string | undefined) {
  return useQuery({
    queryKey: ["document", id],
    queryFn: () => getDocument(id!),
    enabled: !!id,
  });
}

export function useProgress(
  id: string | undefined,
  enabled: boolean,
) {
  return useQuery({
    queryKey: ["progress", id],
    queryFn: () => getProgress(id!),
    enabled: !!id && enabled,
    refetchInterval: enabled ? 3000 : false, // poll every 3s while converting
  });
}
