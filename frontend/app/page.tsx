"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  BookOpen,
  Box,
  Headphones,
  MessageSquareText,
  Plus,
  Search,
  Settings,
  Sparkles,
  Trash2,
  Upload,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { Modal } from "@/components/ui/Modal";
import { Spinner } from "@/components/ui/Spinner";
import { useToast } from "@/components/ui/ToastProvider";
import { useAppStore } from "@/store/useAppStore";

export default function HomePage() {
  const router = useRouter();
  const toast = useToast();
  const { vaults, vaultsLoading, loadVaults, createVault, deleteVault } = useAppStore();
  const [search, setSearch] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [name, setName] = useState("");
  const [creating, setCreating] = useState(false);
  const [pendingDelete, setPendingDelete] = useState<{ id: number; name: string } | null>(null);
  const [deleting, setDeleting] = useState(false);

  const [connection, setConnection] = useState<"checking" | "online" | "offline">("checking");
  const [loadError, setLoadError] = useState("");

  const load = useCallback(
    () =>
      loadVaults().then(
        () => setConnection("online"),
        (error) => {
          setLoadError(error instanceof Error ? error.message : "Could not load palaces");
          setConnection("offline");
        },
      ),
    [loadVaults],
  );

  useEffect(() => {
    void load();
  }, [load]);

  // An empty list only means "no palaces" once the backend has answered.
  const unknownCount = connection !== "online" && !vaults.length;

  const visibleVaults = useMemo(
    () => vaults.filter((vault) => vault.name.toLowerCase().includes(search.toLowerCase())),
    [vaults, search],
  );
  const showcaseVault = vaults.find((vault) => vault.name === "Royal Gallery Showcase");

  async function submitCreate(event: React.FormEvent) {
    event.preventDefault();
    if (!name.trim()) return;
    setCreating(true);
    try {
      const vault = await createVault(name.trim());
      setCreateOpen(false);
      router.push(`/palace/${vault.id}`);
    } catch (error) {
      toast(error instanceof Error ? error.message : "Could not create palace", "error");
    } finally {
      setCreating(false);
    }
  }

  return (
    <main className="home-page">
      <nav className="topbar full-bleed">
        <Link className="wordmark" href="/">
          <strong>Memory Palace</strong>
          <small>Spatial, source-aware learning</small>
        </Link>
        <div className="topbar-actions">
          <span className={`connection-pill ${connection}`}><i />{connection === "online" ? "Connected" : connection === "offline" ? "Offline" : "Connecting…"}</span>
          <Link className="icon-button bare" href="/settings" aria-label="Settings"><Settings size={21} /></Link>
        </div>
      </nav>

      <header className="hero">
        <div className="hero-copy">
          <p className="eyebrow">SOURCE TO SPATIAL MEMORY</p>
          <h1>Turn knowledge into<br /><em>a place you remember.</em></h1>
          <p>Upload a document or video. AI maps the concepts into immersive rooms, cited conversations, visual anchors, study guides, and narrated overviews.</p>
          <div className="trust-row"><span>Local embeddings</span><i /><span>Traceable evidence</span><i /><span>Immersive 3D recall</span></div>
        </div>
        <aside className="hero-action">
          <Sparkles size={30} />
          <small>CREATE YOUR FIRST SPACE</small>
          <h2>Make learning spatial</h2>
          <p>Build a private knowledge palace from material you trust.</p>
          {showcaseVault && <Link className="showcase-launch" href={`/palace/${showcaseVault.id}/3d`}><Sparkles size={16} /><span><small>READY-MADE EXPERIENCE</small>Explore the full 3D showcase</span><ArrowRight size={16} /></Link>}
          <button className="button primary" onClick={() => setCreateOpen(true)}>Build a palace <ArrowRight size={17} /></button>
        </aside>
      </header>

      <section className="capability-strip">
        <article><Box /><div><strong>{unknownCount ? "—" : String(vaults.length).padStart(2, "0")}</strong><span>Immersive palaces</span></div></article>
        <article><MessageSquareText /><div><strong>Cited chat</strong><span>Sources or general AI</span></div></article>
        <article><BookOpen /><div><strong>Study artifacts</strong><span>Guides, FAQs, briefings</span></div></article>
        <article><Headphones /><div><strong>Multi-sensory</strong><span>Spatial, visual, audio</span></div></article>
      </section>

      <section className="method-section">
        <div><p className="section-label">HOW IT WORKS</p><h2>From source to spatial recall</h2><p>Information becomes locations and sensory cues while the original evidence stays one click away.</p></div>
        <div className="method-grid">
          <article><span>01</span><Upload /><h3>Bring your source</h3><p>PDF, DOCX, Markdown, text, or a locally transcribed video.</p></article>
          <article><span>02</span><Sparkles /><h3>Map the concepts</h3><p>Embeddings and topic clustering discover meaningful rooms.</p></article>
          <article><span>03</span><Box /><h3>Explore and recall</h3><p>Walk the palace, inspect visual cues, ask questions, and listen.</p></article>
        </div>
      </section>

      <section className="library-section">
        <div className="section-heading">
          <div><p className="section-label">LIBRARY</p><h2>Your palaces</h2><span>{unknownCount ? "Palaces not loaded" : `${vaults.length} spaces ready to explore`}</span></div>
          <label className="search-input"><Search size={17} /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search palaces" /></label>
        </div>

        {connection === "offline" && !vaultsLoading && (
          <div className="error-banner load-error" role="alert">
            <span>Could not load your palaces. {loadError}</span>
            <button type="button" className="button secondary" onClick={() => void load()}>Retry</button>
          </div>
        )}

        {vaultsLoading ? <Spinner label="Loading palaces" /> : (
          <div className="vault-grid">
            {visibleVaults.map((vault, index) => (
              <div className="vault-card-shell" key={vault.id}>
                <Link className="vault-card" href={`/palace/${vault.id}`}>
                  <i className={`vault-accent tone-${index % 4}`} />
                  <div className="vault-card-top"><span className={`vault-letter tone-${index % 4}`}>{vault.name[0]?.toUpperCase()}</span><ArrowRight size={19} /></div>
                  <small>KNOWLEDGE PALACE · {String(vault.id).padStart(2, "0")}</small>
                  <h3>{vault.name}</h3>
                  <p>Created {new Date(`${vault.created_at}Z`).toLocaleDateString()}</p>
                  <footer><span>Open workspace</span><span>•••</span></footer>
                </Link>
                <button
                  type="button"
                  className="vault-delete"
                  aria-label={`Delete ${vault.name}`}
                  title={`Delete ${vault.name}`}
                  onClick={() => setPendingDelete({ id: vault.id, name: vault.name })}
                >
                  <Trash2 size={15} />
                </button>
              </div>
            ))}
            {connection === "online" && !visibleVaults.length && (
              <button className="empty-card" onClick={() => setCreateOpen(true)}><Plus /><strong>{search ? "No matching palace" : "Create your first palace"}</strong><span>{search ? "Try another search." : "Add a source and begin exploring."}</span></button>
            )}
          </div>
        )}
      </section>

      <Modal open={createOpen} onClose={() => setCreateOpen(false)} className="small-modal">
        <p className="eyebrow">NEW KNOWLEDGE SPACE</p>
        <h2>Name your palace</h2>
        <p>Choose a short name that describes the material you will collect.</p>
        <form onSubmit={submitCreate} className="stack-form">
          <label>Palace name<input autoFocus maxLength={120} value={name} onChange={(event) => setName(event.target.value)} placeholder="e.g. Cognitive Science" /></label>
          <div className="form-actions"><button type="button" className="button secondary" onClick={() => setCreateOpen(false)}>Cancel</button><button className="button primary" disabled={creating || !name.trim()}>{creating ? "Creating…" : "Create palace"}</button></div>
        </form>
      </Modal>

      <Modal open={pendingDelete !== null} onClose={() => (deleting ? undefined : setPendingDelete(null))} className="small-modal">
        <p className="eyebrow">DELETE PALACE</p>
        <h2>Delete “{pendingDelete?.name}”?</h2>
        <p>This removes its sources, indexed chunks, chat history, study artifacts, generated audio, and 3D rooms. This cannot be undone.</p>
        <div className="form-actions">
          <button type="button" className="button secondary" disabled={deleting} onClick={() => setPendingDelete(null)}>Cancel</button>
          <button
            type="button"
            className="button danger"
            disabled={deleting}
            onClick={async () => {
              if (!pendingDelete) return;
              setDeleting(true);
              try {
                await deleteVault(pendingDelete.id);
                toast(`Deleted “${pendingDelete.name}”`, "success");
                setPendingDelete(null);
              } catch (error) {
                toast(error instanceof Error ? error.message : "Could not delete palace", "error");
              } finally {
                setDeleting(false);
              }
            }}
          >
            {deleting ? "Deleting…" : "Delete palace"}
          </button>
        </div>
      </Modal>
    </main>
  );
}
