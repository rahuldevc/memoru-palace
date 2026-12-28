export const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api";

export type DocumentStatus = "queued" | "processing" | "ready" | "error";
export type ArtifactType = "study_guide" | "faq" | "briefing";
export type ArtifactExportFormat = "md" | "txt" | "pdf" | "docx" | "pptx";
export type AudioStatus = "generating" | "ready" | "error";
export type ChatRole = "user" | "assistant";

export interface Vault {
  id: number;
  name: string;
  created_at: string;
}

export interface PalaceDocument {
  id: number;
  vault_id: number;
  filename: string;
  page_count: number | null;
  status: DocumentStatus;
  source_type: string;
  source_url: string | null;
  error_message: string | null;
  created_at: string | null;
}

export interface SourceChunk {
  page_num: number;
  text: string;
  chunk_id: string;
  start_time?: number | null;
  end_time?: number | null;
}

export interface DocumentContent {
  document_id: number;
  filename: string;
  source_type: string;
  source_url: string | null;
  download_available: boolean;
  chunks: SourceChunk[];
}

export interface Citation {
  filename: string;
  page_num: number;
  chunk_text: string;
}

export interface ChatMessage {
  id: string;
  role: ChatRole;
  content: string;
  citations: Citation[];
  grounded: boolean;
  createdAt: string;
  failed?: boolean;
  streaming?: boolean;
}

export interface ChatSession {
  id: number;
  vault_id: number;
  title: string;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface StoredMessage {
  id: number;
  session_id: number;
  role: ChatRole;
  content: string;
  citations: Citation[];
  grounded: boolean;
  created_at: string;
}

export interface ChatSessionDetail {
  session: ChatSession;
  messages: StoredMessage[];
}

export interface ChatDone {
  answer: string;
  citations: Citation[];
  session_id: number;
  grounded: boolean;
}

export interface Artifact {
  id: number;
  vault_id: number;
  type: ArtifactType;
  content_md: string;
  created_at: string;
}

export interface DialogueLine {
  speaker: "A" | "B";
  text: string;
}

export interface AudioJob {
  job_id: string;
  vault_id: number;
  status: AudioStatus;
  url: string | null;
  script: DialogueLine[];
  error_message: string | null;
  created_at: string;
}

export interface PalaceRoomSource {
  filename: string;
  /** Durable source identity; null only for rooms built before it was recorded. */
  document_id: number | null;
  page_num: number;
  preview: string;
  chunk_count: number;
  chunk_ids: string[];
  start_time: number | null;
  end_time: number | null;
}

export interface PalaceRoomPageIndex {
  filename: string;
  document_id: number | null;
  pages: number[];
  page_start: number;
  page_end: number;
  chunk_count: number;
}

export interface PalaceRoom {
  id: number;
  vault_id: number;
  cluster_id: number;
  name: string;
  summary: string;
  keywords: string[];
  coherence: number;
  image_prompt: string;
  image_url: string;
  video_url?: string | null;
  chunk_count: number;
  position: { x: number; y: number; z: number; rotation_y: number; layout_version: number };
  sources: PalaceRoomSource[];
  page_index: PalaceRoomPageIndex[];
  created_at: string;
}

export interface PalaceLayout {
  vault_id: number;
  rooms: PalaceRoom[];
  cached: boolean;
}

export interface AppSettings {
  ai_provider: "gemini" | "openrouter" | "openai" | "anthropic" | "xai" | "codex";
  gemini_key_configured: boolean;
  gemini_key_hint: string | null;
  gemini_model: string;
  openrouter_key_configured: boolean;
  openrouter_key_hint: string | null;
  openrouter_model: string;
  openai_key_configured: boolean;
  openai_key_hint: string | null;
  openai_model: string;
  anthropic_key_configured: boolean;
  anthropic_key_hint: string | null;
  anthropic_model: string;
  xai_key_configured: boolean;
  xai_key_hint: string | null;
  xai_model: string;
  max_upload_bytes: number;
  whisper_model: string;
  youtube_cookies_browser: string;
  youtube_cookie_file: string;
  youtube_user_agent: string;
  youtube_proxy: string;
  preload_embedding_model: boolean;
  preload_whisper_model: boolean;
  tts_provider: "edge" | "kokoro" | "auto";
  audio_script_provider: "auto" | "gemini" | "local";
  audio_voice_a: string;
  audio_voice_b: string;
  kokoro_voice_a: string;
  kokoro_voice_b: string;
  kokoro_lang_code: string;
  demo_cache_enabled: boolean;
  log_level: string;
  log_timezone: string;
  log_file: string;
  log_max_bytes: number;
  log_backup_count: number;
  database_path: string;
  chroma_persist_dir: string;
  upload_dir: string;
  audio_output_dir: string;
  demo_cache_path: string;
  cors_origins: string;
  room_video_provider: "none" | "slidecast" | "api";
  restart_required: string[];
}

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public retryAfter: number | null = null,
    public sessionId: number | null = null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

// FastAPI sends a string detail, or a list of {loc, msg} for validation errors.
function errorDetail(detail: unknown, fallback: string): string {
  if (typeof detail === "string" && detail) return detail;
  if (!Array.isArray(detail) || !detail.length) return fallback;
  return detail
    .map((item: { loc?: (string | number)[]; msg?: string }) => {
      const field = item.loc?.[item.loc.length - 1];
      return field === undefined ? `${item.msg}` : `${field}: ${item.msg}`;
    })
    .join("; ");
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: { Accept: "application/json", ...init.headers },
      cache: init.cache ?? "no-store",
    });
  } catch {
    throw new ApiError("Cannot reach the Memory Palace API.", 0);
  }
  if (!response.ok) {
    let detail = `Request failed with status ${response.status}`;
    try {
      const payload = await response.json();
      detail = errorDetail(payload.detail, detail);
    } catch {
      // Keep the HTTP fallback.
    }
    const retry = response.headers.get("Retry-After");
    throw new ApiError(detail, response.status, retry ? Number(retry) : null);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export const api = {
  listVaults: () => request<Vault[]>("/vaults"),
  createVault: (name: string) =>
    request<Vault>("/vaults", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    }),
  renameVault: (vaultId: number, name: string) =>
    request<Vault>(`/vaults/${vaultId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    }),
  deleteVault: (vaultId: number) =>
    request<void>(`/vaults/${vaultId}`, { method: "DELETE" }),
  listDocuments: (vaultId: number) =>
    request<PalaceDocument[]>(`/vaults/${vaultId}/documents`),
  uploadDocument: (vaultId: number, file: File) => {
    const body = new FormData();
    body.append("file", file);
    return request<PalaceDocument>(`/vaults/${vaultId}/documents`, { method: "POST", body });
  },
  ingestYouTube: (vaultId: number, url: string) =>
    request<PalaceDocument>(`/vaults/${vaultId}/youtube`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    }),
  deleteDocument: (vaultId: number, documentId: number) =>
    request<void>(`/vaults/${vaultId}/documents/${documentId}`, { method: "DELETE" }),
  getDocumentContent: (vaultId: number, documentId: number) =>
    request<DocumentContent>(`/vaults/${vaultId}/documents/${documentId}/content`),
  documentDownloadUrl: (vaultId: number, documentId: number) =>
    `${API_BASE}/vaults/${vaultId}/documents/${documentId}/download`,
  listChatSessions: (vaultId: number) =>
    request<ChatSession[]>(`/vaults/${vaultId}/chat/sessions`),
  getChatSession: (vaultId: number, sessionId: number) =>
    request<ChatSessionDetail>(`/vaults/${vaultId}/chat/sessions/${sessionId}`),
  listArtifacts: (vaultId: number) => request<Artifact[]>(`/vaults/${vaultId}/artifacts`),
  generateArtifact: (vaultId: number, type: ArtifactType) =>
    request<Artifact>(`/vaults/${vaultId}/artifacts`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ type }),
    }),
  artifactDownloadUrl: (vaultId: number, artifactId: number, format: ArtifactExportFormat) =>
    `${API_BASE}/vaults/${vaultId}/artifacts/${artifactId}/download?format=${format}`,
  listAudio: (vaultId: number) => request<AudioJob[]>(`/vaults/${vaultId}/audio`),
  createAudio: (vaultId: number) =>
    request<AudioJob>(`/vaults/${vaultId}/audio`, { method: "POST" }),
  getAudio: (vaultId: number, jobId: string) =>
    request<AudioJob>(`/vaults/${vaultId}/audio/${jobId}`),
  getPalaceLayout: (vaultId: number, refresh = false, clusters = 0) => {
    const parameters = new URLSearchParams();
    if (refresh) parameters.set("refresh", "true");
    parameters.set("clusters", String(clusters));
    return request<PalaceLayout>(`/vaults/${vaultId}/3d-layout?${parameters}`);
  },
  roomDownloadUrl: (vaultId: number, clusterId: number, format: ArtifactExportFormat) =>
    `${API_BASE}/vaults/${vaultId}/rooms/${clusterId}/download?format=${format}`,
  updateRoom: (vaultId: number, clusterId: number, payload: { name?: string; summary?: string; keywords?: string[] }) =>
    request<PalaceRoom>(`/vaults/${vaultId}/rooms/${clusterId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  generateRoomVideo: (vaultId: number, clusterId: number) =>
    request<{
      video_url: string | null;
      audio_url?: string | null;
      provider: string;
      status: string;
      script: string;
    }>(`/vaults/${vaultId}/rooms/${clusterId}/video`, {
      method: "POST",
    }),
  getSettings: () => request<AppSettings>("/settings"),
  updateSettings: (payload: Partial<AppSettings> & Record<string, unknown>) =>
    request<AppSettings>("/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  testProvider: () => request<{ ok: boolean; message: string; provider: string; model: string }>(
    "/settings/test-provider",
    { method: "POST" },
  ),
};

export async function streamChat(
  vaultId: number,
  payload: {
    query: string;
    chat_history: { role: ChatRole; content: string }[];
    session_id: number | null;
    grounded: boolean;
  },
  onToken: (token: string) => void,
): Promise<ChatDone> {
  const response = await fetch(`${API_BASE}/vaults/${vaultId}/chat/stream`, {
    method: "POST",
    headers: { Accept: "text/event-stream", "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok || !response.body) {
    let detail = `Chat failed with status ${response.status}`;
    try {
      const body = await response.json();
      detail = errorDetail(body.detail, detail);
    } catch {
      // Keep fallback.
    }
    throw new ApiError(detail, response.status);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let completed: ChatDone | null = null;
  while (true) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value ?? new Uint8Array(), { stream: !done });
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() ?? "";
    for (const block of blocks) {
      // Split on "\n" only: a multiline regex would also break on U+2028/U+2029,
      // which the JSON payload may carry unescaped.
      const lines = block.split("\n");
      const field = (name: string) =>
        lines.find((line) => line.startsWith(`${name}:`))?.slice(name.length + 1).trim();
      const event = field("event");
      const data = field("data");
      if (!event || !data) continue;
      const parsed = JSON.parse(data);
      if (event === "token") onToken(parsed.text);
      if (event === "done") completed = parsed as ChatDone;
      if (event === "error") {
        throw new ApiError(
          parsed.message,
          parsed.retry_after ? 429 : 502,
          parsed.retry_after ?? null,
          parsed.session_id ?? null,
        );
      }
    }
    if (done) break;
  }
  if (!completed) throw new ApiError("The chat stream ended unexpectedly.", 502);
  return completed;
}

export function generatedUrl(url: string | null): string | null {
  if (!url) return null;
  return url.startsWith("/static/") ? url.replace("/static/", "/generated/") : url;
}
