"use client";

import Link from "next/link";
import { useParams, usePathname } from "next/navigation";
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
import { api, type DocumentContent, type PalaceDocument } from "@/lib/api";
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
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    loadVaults().catch((error) => toast(error.message, "error"));
    loadDocuments(vaultId).then((items) => !items.length && setUploaderOpen(true)).catch((error) => toast(error.message, "error"));
  }, [loadDocuments, loadVaults, toast, vaultId]);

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
    try {
      for (const file of files) await api.uploadDocument(vaultId, file);
      await loadDocuments(vaultId);
      toast(`${files.length} source${files.length === 1 ? "" : "s"} queued`, "success");
    } catch (error) {
      toast(error instanceof Error ? error.message : "Upload failed", "error");
    } finally {
      setUploading(false);
    }
  }

  async function addYouTube(event: React.FormEvent) {
    event.preventDefault();
    const urls = youtubeUrl.split(/\s+/).map((url) => url.trim()).filter(Boolean);
    if (!urls.length) return;
    setUploading(true);
    try {
      await Promise.all(urls.map((url) => api.ingestYouTube(vaultId, url)));
      setYoutubeUrl("");
      await loadDocuments(vaultId);
      toast(`${urls.length} YouTube ${urls.length === 1 ? "video" : "videos"} queued`, "success");
    } catch (error) {
      toast(error instanceof Error ? error.message : "YouTube ingestion failed", "error");
    } finally {
      setUploading(false);
    }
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
    setSelectedSource(document);
    setSourceContent(null);
    setSourceLoading(true);
    try {
      setSourceContent(await api.getDocumentContent(vaultId, document.id));
    } catch (error) {
      toast(error instanceof Error ? error.message : "Could not load source", "error");
    } finally {
      setSourceLoading(false);
    }
  }

  const base = `/palace/${vaultId}`;
  return (
    <div className="workspace-shell">
      {mobileOpen && <button className="mobile-scrim" onClick={() => setMobileOpen(false)} aria-label="Close navigation" />}
      <aside className={`sidebar ${collapsed ? "collapsed" : ""} ${mobileOpen ? "mobile-open" : ""}`}>
        <div className="sidebar-brand"><Link href="/">Memory Palace</Link><button className="icon-button desktop-only" onClick={() => setCollapsed(!collapsed)}><ChevronLeft className={collapsed ? "rotate" : ""} size={18} /></button><button className="icon-button mobile-only" onClick={() => setMobileOpen(false)}><X size={18} /></button></div>
        <div className="vault-identity"><span>{vault?.name?.[0]?.toUpperCase() ?? "P"}</span><div><small>PALACE</small><strong>{vault?.name ?? "Loading…"}</strong></div><button className="icon-button" onClick={async () => { const name = prompt("Rename palace", vault?.name); if (name?.trim()) { await api.renameVault(vaultId, name.trim()); await loadVaults(); } }}><Pencil size={15} /></button></div>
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
                <div><strong>{document.filename}</strong><small className={document.status}><i />{document.status}{document.page_count ? ` · ${document.page_count}p` : ""}</small>{document.error_message && <em title={document.error_message}>{document.error_message}</em>}</div>
                <button onClick={(event) => { event.stopPropagation(); removeSource(document); }} disabled={document.status === "queued" || document.status === "processing"}><Trash2 size={14} /></button>
              </div>
            ))}
            {!documentsLoading[vaultId] && !visibleDocuments.length && <p className="empty-copy">No sources yet.</p>}
          </div>
          <button className="add-source" onClick={() => setUploaderOpen(!uploaderOpen)}><Plus size={15} /><span>{uploaderOpen ? "Hide uploader" : "Add source"}</span></button>
          {uploaderOpen && <div className="uploader-panel">
            <input ref={fileInput} hidden type="file" multiple accept=".pdf,.docx,.md,.markdown,.txt" onChange={(event) => uploadFiles(Array.from(event.target.files ?? []))} />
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
