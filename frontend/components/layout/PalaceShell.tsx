"use client";

import Link from "next/link";
import { notFound, useParams, usePathname } from "next/navigation";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  ArrowLeft,
  Box,
  ChevronLeft,
  Download,
  FileText,
  Headphones,
  Home,
  Menu,
  MessageSquareText,
  Pencil,
  Plus,
  Search,
  Settings,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { api, ApiError, type DocumentContent, type PalaceDocument } from "@/lib/api";
import { useAppStore } from "@/store/useAppStore";
import { useToast } from "@/components/ui/ToastProvider";
import { Modal } from "@/components/ui/Modal";
import { Spinner } from "@/components/ui/Spinner";

const navItems = [
  ["", "Workspace", Home],
  ["/3d", "3D Palace", Box],
  ["/chat", "Chat", MessageSquareText],
  ["/artifacts", "Artifacts", FileText],
  ["/audio", "Audio", Headphones],
] as const;

export function PalaceShell({ children }: { children: ReactNode }) {
  const params = useParams<{ id: string }>();
  const pathname = usePathname();
  const vaultId = Number(params.id);
  const toast = useToast();
  const { vaults, loadVaults, documents, documentsLoading, loadDocuments } = useAppStore();
  const docs = useMemo(() => documents[vaultId] ?? [], [documents, vaultId]);
  const vault = vaults.find((item) => item.id === vaultId);
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [sourceSearch, setSourceSearch] = useState("");
  const [uploaderOpen, setUploaderOpen] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [youtubeUrl, setYoutubeUrl] = useState("");
  const [selectedSource, setSelectedSource] = useState<PalaceDocument | null>(null);
  const [sourceContent, setSourceContent] = useState<DocumentContent | null>(null);
  const [sourceLoading, setSourceLoading] = useState(false);
  const [missingVaultId, setMissingVaultId] = useState<number | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const sourceRequest = useRef(0);
  const validVaultId = Number.isInteger(vaultId) && vaultId > 0;

  useEffect(() => {
    if (!validVaultId) return;
    loadVaults().catch((error) => toast(error.message, "error"));
    loadDocuments(vaultId)
      .then((items) => !items.length && setUploaderOpen(true))
      .catch((error) => {
        if (error instanceof ApiError && error.status === 404) setMissingVaultId(vaultId);
        else toast(error.message, "error");
      });
  }, [loadDocuments, loadVaults, toast, validVaultId, vaultId]);

  const activeJobs = docs.some((document) => document.status === "queued" || document.status === "processing");
  useEffect(() => {
    if (!activeJobs) return;
    const timer = window.setInterval(() => loadDocuments(vaultId).catch(() => {}), 3000);
    return () => window.clearInterval(timer);
  }, [activeJobs, loadDocuments, vaultId]);

  const visibleDocuments = useMemo(
    () => docs.filter((document) => document.filename.toLowerCase().includes(sourceSearch.toLowerCase())),
    [docs, sourceSearch],
  );

  async function uploadFiles(files: File[]) {
    if (!files.length) return;
    setUploading(true);
    const failures: string[] = [];
    // One rejected file must not stop the rest or hide the ones already queued.
    for (const file of files) {
      try {
        await api.uploadDocument(vaultId, file);
      } catch (error) {
        failures.push(`${file.name}: ${error instanceof Error ? error.message : "Upload failed"}`);
      }
    }
    await reportQueued(files.length - failures.length, "source", failures);
    setUploading(false);
  }

  async function addYouTube(event: React.FormEvent) {
    event.preventDefault();
    const urls = youtubeUrl.split(/\s+/).map((url) => url.trim()).filter(Boolean);
    if (!urls.length) return;
    setUploading(true);
    const results = await Promise.allSettled(urls.map((url) => api.ingestYouTube(vaultId, url)));
    const failedUrls: string[] = [];
    const failures: string[] = [];
    results.forEach((result, index) => {
      if (result.status === "fulfilled") return;
      failedUrls.push(urls[index]);
      failures.push(`${urls[index]}: ${result.reason instanceof Error ? result.reason.message : "YouTube ingestion failed"}`);
    });
    // Keep only the failures, so retrying does not queue the others twice.
    setYoutubeUrl(failedUrls.join("\n"));
    await reportQueued(urls.length - failures.length, "YouTube video", failures);
    setUploading(false);
  }

  async function reportQueued(queued: number, noun: string, failures: string[]) {
    try {
      await loadDocuments(vaultId);
    } catch (error) {
      toast(error instanceof Error ? error.message : "Could not refresh sources", "error");
    }
    if (queued) toast(`${queued} ${noun}${queued === 1 ? "" : "s"} queued`, "success");
    failures.forEach((failure) => toast(failure, "error"));
  }

  async function removeSource(document: PalaceDocument) {
    if (!window.confirm(`Delete “${document.filename}” and its indexed chunks?`)) return;
    try {
      await api.deleteDocument(vaultId, document.id);
      await loadDocuments(vaultId);
      toast("Source removed", "success");
    } catch (error) {
      toast(error instanceof Error ? error.message : "Delete failed", "error");
    }
  }

  async function inspectSource(document: PalaceDocument) {
    // A slower, earlier request must not fill the dialog of a later selection.
    const request = ++sourceRequest.current;
    setSelectedSource(document);
    setSourceContent(null);
    setSourceLoading(true);
    try {
      const content = await api.getDocumentContent(vaultId, document.id);
      if (request === sourceRequest.current) setSourceContent(content);
    } catch (error) {
      if (request === sourceRequest.current) toast(error instanceof Error ? error.message : "Could not load source", "error");
    } finally {
      if (request === sourceRequest.current) setSourceLoading(false);
    }
  }

  async function renameVault() {
    const name = prompt("Rename palace", vault?.name);
    if (!name?.trim()) return;
    try {
      await api.renameVault(vaultId, name.trim());
      await loadVaults();
    } catch (error) {
      toast(error instanceof Error ? error.message : "Rename failed", "error");
    }
  }

  // Renders app/not-found.tsx, which links back to the palace list.
  if (!validVaultId || missingVaultId === vaultId) notFound();

  const base = `/palace/${vaultId}`;
  return (
    <div className="workspace-shell">
      {mobileOpen && <button className="mobile-scrim" onClick={() => setMobileOpen(false)} aria-label="Close navigation" />}
      <aside className={`sidebar ${collapsed ? "collapsed" : ""} ${mobileOpen ? "mobile-open" : ""}`}>
        <div className="sidebar-brand"><Link href="/">Memory Palace</Link><button className="icon-button desktop-only" onClick={() => setCollapsed(!collapsed)}><ChevronLeft className={collapsed ? "rotate" : ""} size={18} /></button><button className="icon-button mobile-only" onClick={() => setMobileOpen(false)}><X size={18} /></button></div>
        <div className="vault-identity"><span>{vault?.name?.[0]?.toUpperCase() ?? "P"}</span><div><small>PALACE</small><strong>{vault?.name ?? "Loading…"}</strong></div><button className="icon-button" onClick={renameVault} aria-label="Rename palace"><Pencil size={15} /></button></div>
        <nav className="sidebar-nav">
          {navItems.map(([suffix, label, Icon]) => {
            const href = `${base}${suffix}`;
            const active = suffix ? pathname === href : pathname === base;
            return <Link className={active ? "active" : ""} href={href} key={label} title={label} onClick={() => setMobileOpen(false)}><Icon size={19} /><span>{label}</span></Link>;
          })}
        </nav>

        <section className="sources-panel">
          <header><span>SOURCES</span><b>{docs.length}</b></header>
          <label className="sidebar-search"><Search size={15} /><input value={sourceSearch} onChange={(event) => setSourceSearch(event.target.value)} placeholder="Filter sources" /></label>
          <div className="source-list">
            {documentsLoading[vaultId] && !docs.length ? <Spinner /> : visibleDocuments.map((document) => (
              <div className="source-row" key={document.id} onClick={() => inspectSource(document)}>
                <span className={`file-badge ${document.source_type}`}>{document.source_type === "youtube" ? "YT" : document.filename.split(".").pop()?.slice(0, 4).toUpperCase()}</span>
                <div><button type="button" className="source-title" title={document.filename}><strong>{document.filename}</strong></button><small className={document.status}><i />{document.status}{document.page_count ? ` · ${document.page_count}p` : ""}</small>{document.error_message && <em title={document.error_message}>{document.error_message}</em>}</div>
                <button onClick={(event) => { event.stopPropagation(); removeSource(document); }} disabled={document.status === "queued" || document.status === "processing"} aria-label={`Delete ${document.filename}`}><Trash2 size={14} /></button>
              </div>
            ))}
            {!documentsLoading[vaultId] && !visibleDocuments.length && <p className="empty-copy">No sources yet.</p>}
          </div>
          <button className="add-source" onClick={() => setUploaderOpen(!uploaderOpen)}><Plus size={15} /><span>{uploaderOpen ? "Hide uploader" : "Add source"}</span></button>
          {uploaderOpen && <div
            className="uploader-panel"
            // On the panel, not the button: a disabled button receives no drop, and an unhandled one opens the file.
            onDragOver={(event) => { if (event.dataTransfer.types.includes("Files")) event.preventDefault(); }}
            onDrop={(event) => {
              if (!event.dataTransfer.types.includes("Files")) return;
              event.preventDefault();
              if (!uploading) void uploadFiles(Array.from(event.dataTransfer.files));
            }}
          >
            <input ref={fileInput} hidden type="file" multiple accept=".pdf,.docx,.md,.markdown,.txt" onChange={(event) => {
              const files = Array.from(event.target.files ?? []);
              // Reset so that choosing the same file again fires another change event.
              event.target.value = "";
              void uploadFiles(files);
            }} />
            <button className="drop-button" onClick={() => fileInput.current?.click()} disabled={uploading}><Upload size={20} /><strong>{uploading ? "Working…" : "Drop files or browse"}</strong><small>PDF, DOCX, MD, TXT · 50 MB max</small></button>
            <div className="or-divider">or</div>
            <form onSubmit={addYouTube} className="youtube-form"><label>YouTube URLs <small>one per line</small></label><div><textarea rows={3} value={youtubeUrl} onChange={(event) => setYoutubeUrl(event.target.value)} placeholder={'https://youtube.com/watch?v=…\nhttps://youtu.be/…'} /><button disabled={uploading}>Queue</button></div></form>
          </div>}
        </section>
        <footer className="sidebar-footer"><Link href="/"><ArrowLeft size={16} /><span>All palaces</span></Link><Link href="/settings" aria-label="Settings"><Settings size={17} /></Link></footer>
      </aside>

      <div className="workspace-main">
        <div className="mobile-topbar"><button className="icon-button" onClick={() => setMobileOpen(true)}><Menu size={19} /></button><strong>{vault?.name ?? "Memory Palace"}</strong><Link href="/settings"><Settings size={18} /></Link></div>
        {children}
      </div>

      <Modal open={Boolean(selectedSource)} onClose={() => setSelectedSource(null)} className="source-modal">
        <header className="modal-heading"><div className="file-badge large">{selectedSource?.source_type === "youtube" ? "YT" : "DOC"}</div><div><p className="eyebrow">INDEXED SOURCE</p><h2>{selectedSource?.filename}</h2></div></header>
        {sourceLoading ? <Spinner label="Loading indexed chunks" /> : sourceContent && <>
          <div className="source-actions">{sourceContent.source_url && <a className="button secondary" target="_blank" rel="noreferrer" href={sourceContent.source_url}>Open video</a>}{sourceContent.download_available && <a className="button secondary" href={api.documentDownloadUrl(vaultId, sourceContent.document_id)}><Download size={15} />Download original</a>}</div>
          <div className="chunk-list">{sourceContent.chunks.map((chunk, index) => <article key={chunk.chunk_id}><header><span>PAGE {chunk.page_num}</span><small>Chunk {index + 1}</small></header><p>{chunk.text}</p></article>)}</div>
        </>}
      </Modal>
    </div>
  );
}
