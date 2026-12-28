"use client";

import dynamic from "next/dynamic";
import Image from "next/image";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Compass,
  Download,
  Expand,
  Eye,
  FileSearch,
  Headphones,
  Maximize2,
  MessageSquareText,
  Minimize2,
  MousePointer2,
  RefreshCw,
  Pencil,
  RotateCcw,
  Check,
  X,
  Video,
} from "lucide-react";
import {
  api,
  generatedUrl,
  type ArtifactExportFormat,
  type DocumentContent,
  type PalaceLayout,
  type PalaceRoom,
  type PalaceRoomSource,
} from "@/lib/api";
import { Modal } from "@/components/ui/Modal";
import { Spinner } from "@/components/ui/Spinner";
import { useToast } from "@/components/ui/ToastProvider";
import { useAppStore } from "@/store/useAppStore";

const PalaceCanvas = dynamic(
  () => import("@/components/palace3d/PalaceCanvas").then((module) => module.PalaceCanvas),
  { ssr: false },
);

type EvidenceSelection = { room: PalaceRoom; source: PalaceRoomSource };

const roomExportFormats: { format: ArtifactExportFormat; label: string; extension: string }[] = [
  { format: "pdf", label: "PDF", extension: "pdf" },
  { format: "docx", label: "Word", extension: "docx" },
  { format: "pptx", label: "PowerPoint", extension: "pptx" },
  { format: "txt", label: "Text", extension: "txt" },
  { format: "md", label: "Markdown", extension: "md" },
];

export default function Palace3DPage() {
  const vaultId = Number(useParams<{ id: string }>().id);
  const router = useRouter();
  const toast = useToast();
  const {
    selectedRoom,
    setSelectedRoom,
    palaceExpanded,
    setPalaceExpanded,
    setChatDraft,
    setGrounded,
    enterChatVault,
    documents,
    loadDocuments,
  } = useAppStore();
  const [layout, setLayout] = useState<PalaceLayout | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [ambient, setAmbient] = useState(false);
  const [focusRoom, setFocusRoom] = useState<PalaceRoom | null>(null);
  const [activeRoomId, setActiveRoomId] = useState<number | null>(null);
  const [returnToGallery, setReturnToGallery] = useState(false);
  const [roomDetail, setRoomDetail] = useState(0);
  const [generatingVideo, setGeneratingVideo] = useState(false);
  const [focusMode, setFocusMode] = useState<"board" | "entrance">("board");
  const [walkSpeed, setWalkSpeed] = useState<"slow" | "normal">("normal");
  const [resetCamera, setResetCamera] = useState(false);
  const [travelHistory, setTravelHistory] = useState<number[]>([]);
  const [travelHistoryIndex, setTravelHistoryIndex] = useState(-1);
  const [evidence, setEvidence] = useState<EvidenceSelection | null>(null);
  const [evidenceContent, setEvidenceContent] = useState<DocumentContent | null>(null);
  const [evidenceLoading, setEvidenceLoading] = useState(false);
  const [evidenceExpanded, setEvidenceExpanded] = useState(false);
  const [downloadingRoom, setDownloadingRoom] = useState<ArtifactExportFormat | null>(null);
  const audio = useRef<{ context: AudioContext; nodes: AudioNode[] } | null>(null);
  // Only the latest evidence request may write to the modal.
  const evidenceRequest = useRef(0);

  const load = useCallback(async (refresh = false, clusters = 0) => {
    setLoading(true);
    setError("");
    try {
      setLayout(await api.getPalaceLayout(vaultId, refresh, clusters));
      // Rebuilding replaces every room id, so the old travel trail points nowhere.
      setTravelHistory([]);
      setTravelHistoryIndex(-1);
      setActiveRoomId(null);
      setFocusRoom(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not build the 3D palace");
    } finally {
      setLoading(false);
    }
  }, [vaultId]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);
  useEffect(() => {
    if (documents[vaultId]) return;
    void loadDocuments(vaultId).catch((cause) => {
      toast(cause instanceof Error ? cause.message : "Could not load source evidence", "error");
    });
  }, [documents, loadDocuments, toast, vaultId]);
  useEffect(() => () => {
    stopAmbient(audio, () => {});
    window.speechSynthesis?.cancel();
  }, []);
  // The selected room lives in the global store and must not follow us elsewhere.
  useEffect(() => () => setSelectedRoom(null), [setSelectedRoom, vaultId]);
  useEffect(() => {
    // Escape belongs to an open modal first. Capture phase, so this reads the
    // class before the modal's own handler closes it.
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !document.body.classList.contains("modal-open")) setPalaceExpanded(false);
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [setPalaceExpanded]);

  async function toggleAmbient() {
    if (ambient) {
      stopAmbient(audio, setAmbient);
      return;
    }
    if (audio.current) return; // already starting
    let context: AudioContext | null = null;
    try {
      const Context = window.AudioContext || window.webkitAudioContext;
      if (!Context) throw new Error("Web Audio is not supported by this browser");
      context = new Context();
      // Claim the slot before awaiting, so a second click or an unmount can see it.
      audio.current = { context, nodes: [] };
      await context.resume();
      if (audio.current?.context !== context) return;
      const master = context.createGain();
      master.gain.value = 0.022;
      master.connect(context.destination);
      const nodes: AudioNode[] = [master];
      for (const [index, frequency] of [174.61, 261.63, 349.23].entries()) {
        const oscillator = context.createOscillator();
        const gain = context.createGain();
        oscillator.type = index === 0 ? "sine" : "triangle";
        oscillator.frequency.value = frequency;
        gain.gain.value = index === 0 ? 0.5 : 0.18;
        oscillator.connect(gain).connect(master);
        oscillator.start();
        nodes.push(oscillator, gain);
      }
      audio.current = { context, nodes };
      setAmbient(true);
    } catch (cause) {
      if (context && audio.current?.context !== context) return; // stopped or left meanwhile
      stopAmbient(audio, setAmbient);
      toast(cause instanceof Error ? cause.message : "Could not start ambience", "error");
    }
  }

  function askRoom(room: PalaceRoom) {
    window.speechSynthesis?.cancel();
    // Enter the vault first: entering a new one resets the draft.
    enterChatVault(vaultId);
    setGrounded(true);
    setChatDraft(`Explain the key ideas in the ${room.name} topic room.`);
    setSelectedRoom(null);
    router.push(`/palace/${vaultId}/chat`);
  }

  function narrate(room: PalaceRoom) {
    if (!window.speechSynthesis) return toast("Browser narration is unavailable", "error");
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance([
      `Welcome to the ${room.name} topic room.`,
      ...room.sources.slice(0, 3).map((source) => source.preview),
    ].join(" ").slice(0, 1800));
    utterance.rate = 0.95;
    utterance.pitch = 0.95;
    window.speechSynthesis.speak(utterance);
  }

  // Narration kept when a video could not be encoded, for example without FFmpeg.
  const [roomAudio, setRoomAudio] = useState<{ roomId: number; url: string } | null>(null);

  async function generateVideo(room: PalaceRoom) {
    setGeneratingVideo(true);
    try {
      const result = await api.generateRoomVideo(vaultId, room.cluster_id);
      if (result.video_url) {
        const video_url = result.video_url;
        // The visitor may have moved on or renamed the room while this ran, so
        // patch only the video and never reopen a modal.
        const current = useAppStore.getState().selectedRoom;
        if (current?.id === room.id) setSelectedRoom({ ...current, video_url });
        setLayout((prev) =>
          prev
            ? { ...prev, rooms: prev.rooms.map((r) => (r.id === room.id ? { ...r, video_url } : r)) }
            : null
        );
        toast("Video briefing generated successfully!", "success");
      } else if (result.audio_url) {
        setRoomAudio({ roomId: room.id, url: result.audio_url });
        toast("The video could not be made, but its narration is ready to play.", "info");
      } else {
        toast(`Video briefing provider returned status: ${result.status}`, "info");
      }
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "Could not generate video briefing", "error");
    } finally {
      setGeneratingVideo(false);
    }
  }

  const [editingRoom, setEditingRoom] = useState<{ clusterId: number; name: string; summary: string } | null>(null);
  const [savingRoom, setSavingRoom] = useState(false);

  async function saveRoomEdits() {
    if (!editingRoom || !layout) return;
    setSavingRoom(true);
    try {
      const updated = await api.updateRoom(vaultId, editingRoom.clusterId, {
        name: editingRoom.name.trim(),
        summary: editingRoom.summary.trim(),
      });
      // Keep the on-screen position: the stored one may predate the current layout.
      const position = layout.rooms.find((r) => r.cluster_id === editingRoom.clusterId)?.position;
      const merged = { ...updated, position: position ?? updated.position };
      setLayout((prev) =>
        prev
          ? { ...prev, rooms: prev.rooms.map((r) => (r.cluster_id === editingRoom.clusterId ? merged : r)) }
          : null,
      );
      if (useAppStore.getState().selectedRoom?.id === merged.id) {
        setSelectedRoom(merged);
      }
      setEditingRoom(null);
      toast("Room updated", "success");
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "Could not update room", "error");
    } finally {
      setSavingRoom(false);
    }
  }

  const rooms = useMemo(() => layout?.rooms ?? [], [layout]);
  const activeRoom = rooms.find((room) => room.id === activeRoomId) ?? null;

  const vaultDocuments = useMemo(() => documents[vaultId] ?? [], [documents, vaultId]);

  // Stable callbacks let the memoized WebGL canvas and static room rail skip
  // React reconciliation when unrelated UI state (modals, ambience) changes.
  const selectRoom = useCallback((room: PalaceRoom) => {
    setActiveRoomId(room.id);
    setSelectedRoom(room);
  }, [setSelectedRoom]);

  const travelToRoom = useCallback((
    room: PalaceRoom,
    mode: "board" | "entrance" = "board",
    recordHistory = true,
  ) => {
    try {
      document.exitPointerLock?.();
    } catch {}
    window.speechSynthesis?.cancel();
    setSelectedRoom(null);
    setReturnToGallery(false);
    setResetCamera(false);
    setFocusMode(mode);
    setActiveRoomId(room.id);
    setFocusRoom(room);
    if (recordHistory) {
      const base = travelHistory.slice(0, travelHistoryIndex + 1);
      const next = base.at(-1) === room.id ? base : [...base, room.id].slice(-16);
      setTravelHistory(next);
      setTravelHistoryIndex(next.length - 1);
    }
  }, [setSelectedRoom, travelHistory, travelHistoryIndex]);

  const advanceGuidedTour = useCallback(() => {
    if (!rooms.length) return;
    const currentIndex = rooms.findIndex((room) => room.id === activeRoomId);
    const nextRoom = rooms[(currentIndex + 1) % rooms.length];
    travelToRoom(nextRoom);
  }, [activeRoomId, rooms, travelToRoom]);

  const moveHistory = useCallback((direction: -1 | 1) => {
    const nextIndex = travelHistoryIndex + direction;
    if (nextIndex < 0 || nextIndex >= travelHistory.length) return;
    const room = rooms.find((item) => item.id === travelHistory[nextIndex]);
    if (!room) return;
    setTravelHistoryIndex(nextIndex);
    travelToRoom(room, "board", false);
  }, [rooms, travelHistory, travelHistoryIndex, travelToRoom]);

  const openEvidence = useCallback(async (room: PalaceRoom, source: PalaceRoomSource) => {
    const request = ++evidenceRequest.current;
    setEvidence({ room, source });
    setEvidenceContent(null);
    setEvidenceLoading(true);
    // Resolve by document_id when the room carries one. Filename matching is only a
    // fallback for rooms built before that was recorded, and picks the wrong upload
    // whenever a vault holds two sources with the same display name.
    const match = (documents: typeof vaultDocuments) =>
      (source.document_id != null
        ? documents.find((document) => document.id === source.document_id)
        : undefined) ?? documents.find((document) => document.filename === source.filename);
    let documentRecord = match(vaultDocuments);
    try {
      if (!documentRecord) {
        documentRecord = match(await api.listDocuments(vaultId));
      }
      if (!documentRecord) throw new Error(`The indexed source “${source.filename}” is unavailable.`);
      const content = await api.getDocumentContent(vaultId, documentRecord.id);
      if (request === evidenceRequest.current) setEvidenceContent(content);
    } catch (cause) {
      if (request === evidenceRequest.current) toast(cause instanceof Error ? cause.message : "Could not load source evidence", "error");
    } finally {
      if (request === evidenceRequest.current) setEvidenceLoading(false);
    }
  }, [toast, vaultDocuments, vaultId]);

  const downloadRoom = useCallback(async (room: PalaceRoom, format: ArtifactExportFormat) => {
    setDownloadingRoom(format);
    try {
      const response = await fetch(api.roomDownloadUrl(vaultId, room.cluster_id, format));
      if (!response.ok) {
        const payload = await response.json().catch(() => null);
        throw new Error(payload?.detail || `Could not prepare ${format.toUpperCase()} export.`);
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      const details = roomExportFormats.find((item) => item.format === format);
      anchor.href = url;
      anchor.download = `${room.name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}.${details?.extension ?? format}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 0);
      toast(`${details?.label ?? format.toUpperCase()} room export ready`, "success");
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "Could not download room export", "error");
    } finally {
      setDownloadingRoom(null);
    }
  }, [toast, vaultId]);

  const clearFocus = useCallback(() => setFocusRoom(null), []);
  const completeReturn = useCallback(() => setReturnToGallery(false), []);
  const completeReset = useCallback(() => setResetCamera(false), []);

  const selectedRoomIndex = selectedRoom ? rooms.findIndex((room) => room.id === selectedRoom.id) : -1;
  const previousInspectorRoom = selectedRoomIndex > 0 ? rooms[selectedRoomIndex - 1] : null;
  const nextInspectorRoom = selectedRoomIndex >= 0 && selectedRoomIndex < rooms.length - 1 ? rooms[selectedRoomIndex + 1] : null;

  useEffect(() => {
    const onNavigationKey = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey || event.target instanceof HTMLInputElement || event.target instanceof HTMLTextAreaElement) return;
      const match = event.code.match(/^Digit([1-6])$/);
      if (!match) return;
      const room = rooms[Number(match[1]) - 1];
      if (!room) return;
      event.preventDefault();
      travelToRoom(room);
    };
    window.addEventListener("keydown", onNavigationKey);
    return () => window.removeEventListener("keydown", onNavigationKey);
  }, [rooms, travelToRoom]);

  return (
    <main className={`palace-3d-page ${palaceExpanded ? "browser-expanded" : ""}`}>
      <header className="page-header palace-3d-header">
        <div><p className="eyebrow">SPATIAL MEMORY</p><h1>3D Memory Palace</h1><p>Walk a grand interior gallery and enter furnished rooms discovered from source embeddings.</p></div>
        <div className="header-actions wrap">
          <span className="source-count"><i />{rooms.length} topic rooms</span>
          <button className="button secondary" onClick={() => setPalaceExpanded(!palaceExpanded)}>{palaceExpanded ? <Minimize2 size={16} /> : <Maximize2 size={16} />}{palaceExpanded ? "Exit full view" : "Full browser view"}</button>
          <button className="button secondary" onClick={toggleAmbient} disabled={!rooms.length}><Headphones size={16} />{ambient ? "Stop ambience" : "Ambient focus"}</button>
          <label className="room-detail-select">Room detail<select value={roomDetail} onChange={(event) => setRoomDetail(Number(event.target.value))}><option value={0}>Auto topics</option><option value={3}>3 broad rooms</option><option value={5}>5 rooms</option><option value={8}>8 detailed rooms</option><option value={12}>12 fine rooms</option><option value={16}>16 max rooms</option></select></label>
          <button className="button secondary" onClick={() => load(true, roomDetail)} disabled={loading}><RefreshCw size={16} />Rebuild rooms</button>
        </div>
      </header>

      {error && <div className="error-banner">{error}</div>}
      <section className="palace-3d-layout">
        <div className="palace-viewport">
          {loading ? <Spinner label="Clustering source embeddings and building rooms" /> : rooms.length ? (
            <>
              <PalaceCanvas
                rooms={rooms}
                onRoom={selectRoom}
                onEvidence={openEvidence}
                focusRoom={focusRoom}
                focusMode={focusMode}
                activeRoomId={activeRoomId}
                walkSpeed={walkSpeed}
                onFocusComplete={clearFocus}
                returnToGallery={returnToGallery}
                onReturnComplete={completeReturn}
                resetCamera={resetCamera}
                onResetComplete={completeReset}
              />
              {/* Lens grade over the canvas: vignette, a warm centre bloom and a
                  faint grain. Done in CSS because the palace has no post-processing
                  pass and adding one for this would cost a full-screen render
                  target and a second draw of the scene every frame. */}
              <div className="palace-atmosphere" aria-hidden="true" />
              <div className="palace-crosshair" aria-hidden="true" />
              <div className="viewport-controls">
                <button id="enter-walkthrough" className="walkthrough-button"><MousePointer2 size={16} />Enter walkthrough</button>
                <button
                  className="walkthrough-button tour-button"
                  onClick={advanceGuidedTour}
                  title="Travel to the next semantic topic room"
                >
                  <Compass size={16} />{activeRoom ? "Next room" : "Guided tour"}
                </button>
                <button className="walkthrough-button history-button" onClick={() => moveHistory(-1)} disabled={travelHistoryIndex <= 0} title="Previous room">
                  <ChevronLeft size={16} />Previous
                </button>
                <button className="walkthrough-button history-button" onClick={() => moveHistory(1)} disabled={travelHistoryIndex >= travelHistory.length - 1} title="Next room in travel history">
                  Next<ChevronRight size={16} />
                </button>
                <button className="walkthrough-button speed-button" onClick={() => setWalkSpeed((speed) => speed === "normal" ? "slow" : "normal")} title="Toggle walk speed">
                  {walkSpeed === "normal" ? "Walk · Normal" : "Walk · Slow"}
                </button>
                <button
                  className="walkthrough-button return-gallery-button"
                  onClick={() => {
                    try {
                      document.exitPointerLock?.();
                    } catch {}
                    setFocusRoom(null);
                    setActiveRoomId(null);
                    setResetCamera(false);
                    setReturnToGallery(true);
                  }}
                  title="Walk back out to the central gallery corridor"
                >
                  ← Return to Gallery
                </button>
                <button
                  className="walkthrough-button reset-camera-button"
                  onClick={() => {
                    setFocusRoom(null);
                    setReturnToGallery(false);
                    setActiveRoomId(null);
                    setResetCamera(true);
                  }}
                  title="Reset to the palace entrance"
                >
                  <RotateCcw size={15} />Reset view
                </button>
              </div>
              <div className="palace-hud">
                {activeRoom && <span className="palace-route-status"><Compass size={12} /> Exploring · {activeRoom.name}</span>}
                <span>W A S D · walk</span>
                <span>Mouse · look around</span>
                <span>Room list · travel</span>
                <span>Hover objects · interactive badges</span>
                <span>Click room · inspect</span>
                <span>ESC · unlock cursor</span>
              </div>
            </>
          ) : <div className="panel-empty"><Expand /><h3>No rooms yet</h3><p>Add a ready source and rebuild the palace.</p></div>}
        </div>
        <aside className="room-rail">
          <header><span>TOPIC ROOMS</span><b>{rooms.length}</b></header>
          <div>
            {rooms.map((room) => (
              <div className={`room-list-item ${activeRoomId === room.id ? "active" : ""}`} key={room.id}>
                <Image src={room.image_url} alt="" width={58} height={46} unoptimized referrerPolicy="no-referrer" onClick={() => travelToRoom(room)} style={{ cursor: "pointer" }} />
                <div onClick={() => travelToRoom(room)} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); travelToRoom(room); } }} style={{ cursor: "pointer" }} role="button" tabIndex={0} title="Walk to this room" aria-current={activeRoomId === room.id ? "location" : undefined}>
                  <strong>{room.name}</strong>
                  <small>{formatRoomPages(room)} · {Math.round(room.coherence * 100)}% coherence</small>
                </div>
                <button
                  className="room-edit-button"
                  title="Rename room"
                  onClick={(e) => { e.stopPropagation(); setEditingRoom({ clusterId: room.cluster_id, name: room.name, summary: room.summary }); setSelectedRoom(room); }}
                ><Pencil size={12} /></button>
              </div>
            ))}
          </div>
        </aside>
      </section>

      <Modal
        open={Boolean(selectedRoom)}
        onClose={() => { window.speechSynthesis?.cancel(); setSelectedRoom(null); setEditingRoom(null); }}
        className="room-modal"
        hideCloseButton
      >
        {selectedRoom && <>
          <div className="room-inspector-topline">
            <p className="eyebrow">TOPIC ROOM {selectedRoom.cluster_id + 1}</p>
            <div className="inspector-controls">
              {!editingRoom && (
                <button
                  className="icon-button header-tool-btn"
                  title="Rename room"
                  onClick={() => setEditingRoom({ clusterId: selectedRoom.cluster_id, name: selectedRoom.name, summary: selectedRoom.summary })}
                >
                  <Pencil size={15} />
                </button>
              )}
              <div className="inspector-pager">
                <button className="icon-button" onClick={() => previousInspectorRoom && selectRoom(previousInspectorRoom)} disabled={!previousInspectorRoom} title="Previous room"><ChevronLeft size={16} /></button>
                <span>{selectedRoomIndex + 1} / {rooms.length}</span>
                <button className="icon-button" onClick={() => nextInspectorRoom && selectRoom(nextInspectorRoom)} disabled={!nextInspectorRoom} title="Next room"><ChevronRight size={16} /></button>
              </div>
              <button
                className="icon-button modal-integrated-close"
                onClick={() => { window.speechSynthesis?.cancel(); setSelectedRoom(null); setEditingRoom(null); }}
                title="Close dialog"
                aria-label="Close"
              >
                <X size={18} />
              </button>
            </div>
          </div>
          {editingRoom && editingRoom.clusterId === selectedRoom.cluster_id ? (
            <div className="room-edit-form">
              <label className="field"><span>Room name</span><input value={editingRoom.name} onChange={(e) => setEditingRoom({ ...editingRoom, name: e.target.value })} maxLength={200} autoFocus /></label>
              <label className="field"><span>Summary</span><textarea value={editingRoom.summary} onChange={(e) => setEditingRoom({ ...editingRoom, summary: e.target.value })} maxLength={2000} rows={3} /></label>
              <div className="room-edit-actions">
                <button className="button secondary" onClick={() => setEditingRoom(null)} disabled={savingRoom}><X size={14} />Cancel</button>
                <button className="button primary" onClick={() => void saveRoomEdits()} disabled={savingRoom || !editingRoom.name.trim()}><Check size={14} />{savingRoom ? "Saving..." : "Save"}</button>
              </div>
            </div>
          ) : (
            <>
              <h2>{selectedRoom.name}</h2>
              <p className="room-summary">{selectedRoom.summary}</p>
            </>
          )}
          <div className="room-keywords">{selectedRoom.keywords.slice(0, 6).map((keyword) => <span key={keyword}>{keyword}</span>)}</div>
          {selectedRoom.video_url
            ? <video className="room-hero" src={generatedUrl(selectedRoom.video_url) ?? undefined} controls autoPlay loop muted playsInline />
            : <Image className="room-hero" src={selectedRoom.image_url} alt={`Mnemonic for ${selectedRoom.name}`} width={768} height={512} unoptimized referrerPolicy="no-referrer" />}
          <div className="room-meta"><span>{selectedRoom.chunk_count} chunks</span><span>{selectedRoom.sources.length} cited pages</span><span>{Math.round(selectedRoom.coherence * 100)}% semantic coherence</span></div>
          <div className="room-page-index">{selectedRoom.page_index.map((entry) => <div key={`${entry.document_id ?? ""}-${entry.filename}`}><strong>{entry.filename}</strong><span>{formatPages(entry.pages)}</span><small>{entry.chunk_count} chunks</small></div>)}</div>
          <div className="room-sources">
            {selectedRoom.sources.map((source, index) => (
              <article key={`${source.document_id ?? ""}-${source.filename}-${source.page_num}`}>
                <header><strong>Source {index + 1} · {source.filename}</strong><span>p.{source.page_num} · {source.chunk_count} {source.chunk_count === 1 ? "chunk" : "chunks"}</span></header>
                <p>{source.preview}</p>
                <button className="evidence-link" onClick={() => void openEvidence(selectedRoom, source)}><FileSearch size={14} />View evidence · page {source.page_num}</button>
              </article>
            ))}
          </div>
          <div className="room-export-row">
            <span><Download size={14} />Room download</span>
            {roomExportFormats.map((item) => <button key={item.format} onClick={() => void downloadRoom(selectedRoom, item.format)} disabled={Boolean(downloadingRoom)}>{downloadingRoom === item.format ? "Preparing…" : item.label}</button>)}
          </div>
          <div className="room-actions">
            <button className="button secondary" onClick={() => narrate(selectedRoom)}><Headphones size={16} />Listen to room</button>
            <button className="button secondary" onClick={() => { travelToRoom(selectedRoom, "board", false); setSelectedRoom(null); }}><Eye size={16} />Inspect board</button>
            <button className="button secondary" onClick={() => { travelToRoom(selectedRoom, "entrance", false); setSelectedRoom(null); }}><RotateCcw size={16} />Return to entrance</button>
            {roomAudio?.roomId === selectedRoom.id && <audio src={generatedUrl(roomAudio.url) ?? undefined} controls />}
            <button className="button secondary" onClick={() => generateVideo(selectedRoom)} disabled={generatingVideo}><Video size={16} />{generatingVideo ? "Generating Video..." : "Generate Video Briefing"}</button>
            <button className="button primary" onClick={() => askRoom(selectedRoom)}><MessageSquareText size={16} />Ask about this room</button>
          </div>
        </>}
      </Modal>

      <Modal
        open={Boolean(evidence)}
        onClose={() => { evidenceRequest.current += 1; setEvidence(null); setEvidenceContent(null); setEvidenceExpanded(false); }}
        className={`source-evidence-modal ${evidenceExpanded ? "expanded" : ""}`}
      >
        {evidence && <>
          <div className="evidence-modal-topline">
            <div><p className="eyebrow">SOURCE EVIDENCE · {evidence.room.name}</p><h2>{evidence.source.filename}</h2></div>
            <button className="icon-button" onClick={() => setEvidenceExpanded((expanded) => !expanded)} title={evidenceExpanded ? "Exit full view" : "Full-screen evidence"}>{evidenceExpanded ? <Minimize2 size={18} /> : <Maximize2 size={18} />}</button>
          </div>
          <div className="evidence-page-bar"><span>PAGE {evidence.source.page_num}</span><small>Relic source · {evidence.source.chunk_count} indexed {evidence.source.chunk_count === 1 ? "chunk" : "chunks"}</small></div>
          {evidenceLoading ? <Spinner label="Loading exact indexed evidence" /> : evidenceContent ? <div className="evidence-chunks">
            {evidenceContent.chunks.filter((chunk) => chunk.page_num === evidence.source.page_num).map((chunk, index) => <article key={chunk.chunk_id}><header><span>PAGE {chunk.page_num}</span><small>Evidence {index + 1}</small></header><p>{chunk.text}</p></article>)}
            {!evidenceContent.chunks.some((chunk) => chunk.page_num === evidence.source.page_num) && <article><header><span>INDEXED EXCERPT</span></header><p>{evidence.source.preview}</p></article>}
          </div> : <article className="evidence-fallback"><p>{evidence.source.preview}</p></article>}
        </>}
      </Modal>
    </main>
  );
}


function formatRoomPages(room: PalaceRoom) {
  if (!room.page_index.length) return `${room.chunk_count} chunks`;
  if (room.page_index.length === 1) {
    const entry = room.page_index[0];
    return `${entry.filename} · ${formatPages(entry.pages)}`;
  }
  const pageCount = room.page_index.reduce((total, entry) => total + entry.pages.length, 0);
  return `${room.page_index.length} sources · ${pageCount} indexed pages`;
}

function formatPages(pages: number[]) {
  if (!pages.length) return "No pages";
  const ranges: string[] = [];
  let start = pages[0];
  let previous = pages[0];
  for (const page of pages.slice(1)) {
    if (page === previous + 1) {
      previous = page;
      continue;
    }
    ranges.push(start === previous ? `p.${start}` : `pp.${start}–${previous}`);
    start = previous = page;
  }
  ranges.push(start === previous ? `p.${start}` : `pp.${start}–${previous}`);
  return ranges.join(", ");
}

declare global {
  interface Window { webkitAudioContext?: typeof AudioContext }
}

function stopAmbient(
  ref: React.MutableRefObject<{ context: AudioContext; nodes: AudioNode[] } | null>,
  setAmbient: (active: boolean) => void,
) {
  ref.current?.nodes.forEach((node) => {
    try { (node as OscillatorNode).stop?.(); } catch { /* already stopped */ }
    try { node.disconnect(); } catch { /* disconnected */ }
  });
  ref.current?.context.close().catch(() => {});
  ref.current = null;
  setAmbient(false);
}
