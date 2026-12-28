"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { BookOpen, Box, FileText, Headphones, MessageSquareText, RefreshCw } from "lucide-react";
import { useAppStore } from "@/store/useAppStore";

export default function WorkspacePage() {
  const vaultId = Number(useParams<{ id: string }>().id);
  const { vaults, documents } = useAppStore();
  const vault = vaults.find((item) => item.id === vaultId);
  const docs = documents[vaultId] ?? [];
  const ready = docs.filter((doc) => doc.status === "ready").length;
  const processing = docs.filter((doc) => doc.status === "processing" || doc.status === "queued").length;
  const pages = docs.reduce((sum, doc) => sum + (doc.page_count ?? 0), 0);
  const base = `/palace/${vaultId}`;
  const health = !documents[vaultId] ? "Sources not loaded" : processing ? `${processing} processing` : ready ? "Knowledge base ready" : "No ready sources";

  return (
    <main className="workspace-page page-enter">
      <header className="page-header">
        <div><p className="eyebrow">PALACE WORKSPACE</p><h1>{vault?.name ?? "Your palace"}</h1><p>Move from trusted evidence to spatial understanding.</p></div>
        <div className="header-actions"><span className={`health-pill ${processing ? "busy" : ready ? "" : "idle"}`}><i />{health}</span><Link className={`button primary ${!ready ? "disabled" : ""}`} href={`${base}/chat`}>Ask sources →</Link></div>
      </header>

      <section className="stats-grid">
        <Stat icon={<FileText />} label="Sources" value={docs.length} detail={`${ready} ready`} />
        <Stat icon={<BookOpen />} label="Pages indexed" value={pages} detail="Citation addressable" />
        <Stat icon={<RefreshCw />} label="Pipeline" value={processing || "Ready"} detail={processing ? "Sources processing" : "Up to date"} />
      </section>

      <section className="quick-grid">
        <Quick href={`${base}/3d`} icon={<Box />} label="EXPLORE" title="Walk the 3D palace" copy="Visit immersive topic rooms built from source embeddings." disabled={!ready} />
        <Quick href={`${base}/chat`} icon={<MessageSquareText />} label="ASK" title="Chat with your sources" copy="Get cited answers or switch to general AI when needed." disabled={!ready} />
        <Quick href={`${base}/artifacts`} icon={<FileText />} label="CREATE" title="Generate study material" copy="Build a guide, FAQ, or executive briefing." disabled={!ready} />
        <Quick href={`${base}/audio`} icon={<Headphones />} label="LISTEN" title="Produce an audio overview" copy="Turn key ideas into a dual-host explanation." disabled={!ready} />
      </section>

      <section className="overview-grid">
        <article className="panel source-readiness"><header><div><p className="section-label">LIBRARY</p><h2>Source readiness</h2></div><span>{docs.length} total</span></header>{docs.length ? <div>{docs.slice(0, 7).map((doc) => <div className="readiness-row" key={doc.id}><i className={doc.status} /><strong>{doc.filename}</strong><span>{doc.status === "ready" ? `${doc.page_count ?? 1} pages indexed` : doc.status}</span></div>)}</div> : <div className="panel-empty"><FileText /><h3>Your palace is empty</h3><p>Add a source from the sidebar to begin.</p></div>}</article>
        <article className="panel evidence-card"><p className="section-label">GROUNDING PIPELINE</p><h2>Answers with evidence</h2><p>Every source-only answer moves through retrieval, model generation, and citation validation before it reaches the interface.</p><ol><li><span>1</span>Retrieve relevant source chunks</li><li><span>2</span>Generate from bounded context</li><li><span>3</span>Resolve every citation marker</li></ol><Link href={`${base}/chat`}>{ready ? "Start a grounded conversation →" : "Waiting for a ready source"}</Link></article>
      </section>
    </main>
  );
}

function Stat({ icon, label, value, detail }: { icon: React.ReactNode; label: string; value: string | number; detail: string }) {
  return <article className="stat-card"><header><span>{label}</span>{icon}</header><strong>{value}</strong><small>{detail}</small></article>;
}

function Quick({ href, icon, label, title, copy, disabled }: { href: string; icon: React.ReactNode; label: string; title: string; copy: string; disabled: boolean }) {
  return <Link href={href} className={`quick-card ${disabled ? "disabled" : ""}`}><span>{icon}</span><div><small>{label}</small><strong>{title}</strong><p>{copy}</p></div><b>→</b></Link>;
}
