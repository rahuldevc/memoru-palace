"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { Clipboard, Download, FileQuestion, FileText, Sparkles } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  api,
  type Artifact,
  type ArtifactExportFormat,
  type ArtifactType,
} from "@/lib/api";
import { Spinner } from "@/components/ui/Spinner";
import { useToast } from "@/components/ui/ToastProvider";
import { useAppStore } from "@/store/useAppStore";

const types: { type: ArtifactType; title: string; copy: string; Icon: typeof Sparkles }[] = [
  { type: "study_guide", title: "Study Guide", copy: "Concepts, themes, definitions, and a concise summary.", Icon: Sparkles },
  { type: "faq", title: "FAQ", copy: "Ten source-answerable questions with detailed answers.", Icon: FileQuestion },
  { type: "briefing", title: "Briefing Document", copy: "Executive summary, findings, implications, and gaps.", Icon: FileText },
];

const downloadFormats: { format: ArtifactExportFormat; label: string; extension: string }[] = [
  { format: "pdf", label: "PDF", extension: "pdf" },
  { format: "docx", label: "Word", extension: "docx" },
  { format: "pptx", label: "PowerPoint", extension: "pptx" },
  { format: "txt", label: "Text", extension: "txt" },
  { format: "md", label: "Markdown", extension: "md" },
];

export default function ArtifactsPage() {
  const vaultId = Number(useParams<{ id: string }>().id);
  const toast = useToast();
  const ready = (useAppStore((state) => state.documents[vaultId]) ?? []).some((doc) => doc.status === "ready");
  const [artifacts, setArtifacts] = useState<Artifact[]>([]);
  const [selected, setSelected] = useState<Artifact | null>(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState<ArtifactType | null>(null);
  const [downloading, setDownloading] = useState<ArtifactExportFormat | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.listArtifacts(vaultId)
      .then((items) => {
        setArtifacts(items);
        setSelected(items[0] ?? null);
      })
      .catch((cause) => setError(cause.message))
      .finally(() => setLoading(false));
  }, [vaultId]);

  async function generate(type: ArtifactType) {
    setGenerating(type);
    setError("");
    try {
      const artifact = await api.generateArtifact(vaultId, type);
      setArtifacts((items) => [artifact, ...items.filter((item) => item.id !== artifact.id)]);
      setSelected(artifact);
      toast(`${label(type)} created`, "success");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Artifact generation failed");
    } finally {
      setGenerating(null);
    }
  }

  async function copyMarkdown(text: string) {
    try {
      // navigator.clipboard is undefined outside HTTPS and localhost.
      await navigator.clipboard.writeText(text);
      toast("Markdown copied", "success");
    } catch {
      toast("Could not copy. Use a download instead.", "error");
    }
  }

  async function download(format: ArtifactExportFormat) {
    if (!selected || downloading) return;
    setDownloading(format);
    setError("");
    try {
      const response = await fetch(api.artifactDownloadUrl(vaultId, selected.id, format));
      if (!response.ok) {
        let detail = `Could not create the ${format.toUpperCase()} download.`;
        try {
          const body = await response.json();
          if (typeof body.detail === "string") detail = body.detail;
        } catch {
          // Preserve the clear fallback message.
        }
        throw new Error(detail);
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      const details = downloadFormats.find((item) => item.format === format);
      anchor.href = url;
      anchor.download = `memory-palace-${selected.type}.${details?.extension ?? format}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 0);
      toast(`${details?.label ?? format.toUpperCase()} download ready`, "success");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Artifact download failed");
    } finally {
      setDownloading(null);
    }
  }

  return (
    <main className="workspace-page artifacts-page page-enter">
      <header className="page-header">
        <div>
          <p className="eyebrow">SOURCE-GROUNDED OUTPUTS</p>
          <h1>Study artifacts</h1>
          <p>Generate reusable learning material from broad palace context, then download it in the format you need.</p>
        </div>
      </header>

      <section className="artifact-types">
        {types.map(({ type, title, copy, Icon }) => (
          <article key={type}>
            <Icon /><h2>{title}</h2><p>{copy}</p>
            <button onClick={() => generate(type)} disabled={!ready || Boolean(generating)}>
              {generating === type ? "Generating…" : "Generate"}<span>→</span>
            </button>
          </article>
        ))}
      </section>
      {error && <div className="error-banner">{error}</div>}

      <section className="artifact-layout">
        <aside>
          <header><span>PAST ARTIFACTS</span><b>{artifacts.length}</b></header>
          {loading ? <Spinner /> : artifacts.length ? artifacts.map((artifact) => (
            <button className={selected?.id === artifact.id ? "active" : ""} onClick={() => setSelected(artifact)} key={artifact.id}>
              <strong>{label(artifact.type)}</strong><small>{new Date(`${artifact.created_at}Z`).toLocaleString()}</small>
            </button>
          )) : <p>No generated artifacts yet.</p>}
        </aside>

        <article className="artifact-preview">
          {generating ? <div className="generation-state"><span className="spinner" /><h2>Building your {label(generating).toLowerCase()}</h2><p>Retrieving context, generating Markdown, and validating citations…</p></div>
            : selected ? <>
              <header className="artifact-preview-header">
                <div><p className="section-label">{label(selected.type).toUpperCase()}</p><h2>{label(selected.type)}</h2><small>{new Date(`${selected.created_at}Z`).toLocaleString()}</small></div>
                <div className="artifact-toolbar">
                  <button onClick={() => copyMarkdown(selected.content_md)}><Clipboard size={15} />Copy</button>
                  <div className="artifact-downloads" aria-label="Download artifact in another format">
                    <span><Download size={14} />Download</span>
                    {downloadFormats.map((item) => (
                      <button
                        key={item.format}
                        className="artifact-format-button"
                        onClick={() => download(item.format)}
                        disabled={Boolean(downloading)}
                        title={`Download as ${item.label} (.${item.extension})`}
                      >
                        {downloading === item.format ? "Preparing…" : item.label}
                      </button>
                    ))}
                  </div>
                </div>
              </header>
              <div className="markdown"><ReactMarkdown remarkPlugins={[remarkGfm]}>{selected.content_md}</ReactMarkdown></div>
            </>
              : <div className="panel-empty"><FileText /><h3>No artifact selected</h3><p>Choose a generator above. Every factual point is checked against source citations.</p></div>}
        </article>
      </section>
    </main>
  );
}

function label(type: ArtifactType) {
  return type === "study_guide" ? "Study Guide" : type === "faq" ? "FAQ" : "Briefing Document";
}
