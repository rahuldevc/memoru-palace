"use client";

import { useEffect, useRef, useState } from "react";
import { useParams } from "next/navigation";
import { Headphones, Pause, Play, RefreshCw } from "lucide-react";
import { api, ApiError, generatedUrl, type AudioJob } from "@/lib/api";
import { useToast } from "@/components/ui/ToastProvider";
import { useAppStore } from "@/store/useAppStore";

export default function AudioPage() {
  const vaultId = Number(useParams<{ id: string }>().id);
  const toast = useToast();
  const ready = (useAppStore((state) => state.documents[vaultId]) ?? []).some((doc) => doc.status === "ready");
  const [jobs, setJobs] = useState<AudioJob[]>([]);
  const [selected, setSelected] = useState<AudioJob | null>(null);
  const [error, setError] = useState("");
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [position, setPosition] = useState(0);
  const [duration, setDuration] = useState(0);
  const audioRef = useRef<HTMLAudioElement>(null);

  useEffect(() => {
    api.listAudio(vaultId)
      .then((items) => {
        setJobs(items);
        setSelected(items[0] ?? null);
      })
      .catch((cause) => setError(cause.message));
  }, [vaultId]);

  useEffect(() => {
    if (selected?.status !== "generating") return;
    const id = selected.job_id;
    let cancelled = false;
    let failed = false;
    const timer = window.setInterval(async () => {
      try {
        const next = await api.getAudio(vaultId, id);
        if (failed) {
          failed = false;
          setError("");
        }
        setJobs((items) => [next, ...items.filter((item) => item.job_id !== id)]);
        // A response that lands late must not pull the view back from another job.
        setSelected((current) => current?.job_id !== id || signature(current) === signature(next) ? current : next);
        if (next.status !== "generating") {
          window.clearInterval(timer);
          toast(next.status === "ready" ? "Audio overview is ready" : "Audio generation failed", next.status === "ready" ? "success" : "error");
        }
      } catch (cause) {
        if (cancelled) return;
        setError(cause instanceof Error ? cause.message : "Audio polling failed");
        // Only a missing job is final; anything else is retried on the next tick.
        if (cause instanceof ApiError && cause.status === 404) window.clearInterval(timer);
        else failed = true;
      }
    }, 2000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
      if (failed) setError("");
    };
  }, [selected, toast, vaultId]);

  async function generate() {
    setError("");
    try {
      const job = await api.createAudio(vaultId);
      setJobs((items) => [job, ...items.filter((item) => item.job_id !== job.job_id)]);
      setSelected(job);
      toast(job.status === "ready" ? "Ready-to-play overview loaded" : "Audio generation started; it continues while you visit other pages.", "success");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Audio generation failed");
    }
  }

  const audioUrl = generatedUrl(selected?.url ?? null);
  const browserNarration = Boolean(selected?.status === "ready" && !audioUrl && selected?.script.length);

  function togglePlayback() {
    if (!selected) return;
    if (!browserNarration) {
      if (audioRef.current?.paused) void audioRef.current.play();
      else audioRef.current?.pause();
      return;
    }
    if (!window.speechSynthesis) {
      toast("Browser narration is unavailable in this browser.", "error");
      return;
    }
    if (playing) {
      window.speechSynthesis.cancel();
      setPlaying(false);
      return;
    }
    const utterance = new SpeechSynthesisUtterance(
      selected.script.map((line) => `${line.speaker === "A" ? "Alex" : "Jordan"}. ${line.text}`).join(" "),
    );
    utterance.rate = speed;
    utterance.pitch = 0.95;
    utterance.onend = () => setPlaying(false);
    utterance.onerror = () => setPlaying(false);
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(utterance);
    setPlaying(true);
  }

  function setPlaybackSpeed(value: number) {
    setSpeed(value);
    if (audioRef.current) audioRef.current.playbackRate = value;
  }

  return (
    <main className="workspace-page audio-page page-enter">
      <header className="page-header">
        <div>
          <p className="eyebrow">DUAL-HOST OVERVIEW</p>
          <h1>Audio overview</h1>
          <p>Turn the most relevant source material into a conversation between Alex and Jordan.</p>
        </div>
        <button className="button primary" onClick={generate} disabled={!ready || selected?.status === "generating"}>
          <Headphones size={17} />{selected?.status === "generating" ? "Generating…" : "Generate overview"}
        </button>
      </header>
      {error && <div className="error-banner">{error}</div>}
      <section className="audio-layout">
        <aside>
          <header><span>PAST OVERVIEWS</span><b>{jobs.length}</b></header>
          {jobs.length ? jobs.map((job) => (
            <button className={selected?.job_id === job.job_id ? "active" : ""} onClick={() => setSelected(job)} key={job.job_id}>
              <strong>Audio overview</strong><small>{job.status} · {new Date(`${job.created_at}Z`).toLocaleString()}</small>
            </button>
          )) : <p>Generated audio will appear here.</p>}
        </aside>
        <div className="audio-stage">
          {!selected ? <div className="panel-empty"><Headphones /><h3>No audio overview yet</h3><p>Generate a source-grounded, dual-voice discussion.</p></div>
            : selected.status === "generating" ? <div className="generation-state"><span className="audio-pulse"><Headphones /></span><h2>Producing your overview</h2><p>Writing the dialogue, synthesizing voices, and stitching the final MP3.</p><div className="generation-steps"><span>1 · Script</span><span>2 · Voices</span><span>3 · Stitch</span></div></div>
              : selected.status === "error" ? <div className="panel-empty error"><RefreshCw /><h3>Audio generation failed</h3><p>{selected.error_message}</p></div>
                : <>
                  <article className="audio-player">
                    <header>
                      <span><Headphones /></span>
                      <div>
                        <small>MEMORY PALACE AUDIO</small>
                        <h2>Source Overview</h2>
                        <p>Alex & Jordan · {selected.script.length} dialogue lines{browserNarration ? " · browser voice ready" : ""}</p>
                      </div>
                    </header>
                    {audioUrl && <audio
                      ref={audioRef}
                      src={audioUrl}
                      onLoadStart={() => { setPosition(0); setDuration(0); setPlaying(false); }}
                      onDurationChange={({ currentTarget }) => setDuration(Number.isFinite(currentTarget.duration) ? currentTarget.duration : 0)}
                      onLoadedMetadata={({ currentTarget }) => { currentTarget.playbackRate = speed; }}
                      onTimeUpdate={({ currentTarget }) => setPosition(currentTarget.currentTime)}
                      onPlay={() => setPlaying(true)}
                      onPause={() => setPlaying(false)}
                    />}
                    <div className="audio-controls">
                      <button onClick={togglePlayback} aria-label={playing ? "Pause overview" : "Play overview"}>{playing ? <Pause /> : <Play />}</button>
                      {browserNarration ? <p className="browser-narration-note">Uses your browser&apos;s installed voice for this ready-made overview.</p>
                        : <div>
                          <input type="range" aria-label="Playback position" min={0} max={duration} step="any"
                            disabled={!duration} value={position}
                            onChange={(event) => {
                              const seconds = event.currentTarget.valueAsNumber;
                              if (audioRef.current) audioRef.current.currentTime = seconds;
                              setPosition(seconds);
                            }} />
                          <p>{formatTime(position)} / {formatTime(duration)}</p>
                        </div>}
                    </div>
                    <div className="speed-row"><span>Speed</span>{[0.75, 1, 1.25, 1.5].map((value) => <button className={speed === value ? "active" : ""} onClick={() => setPlaybackSpeed(value)} key={value}>{value}×</button>)}</div>
                  </article>
                  <article className="transcript"><header><span>TRANSCRIPT</span><b>{selected.script.length}</b></header>{selected.script.map((line, index) => <div key={index}><span>{line.speaker === "A" ? "ALEX" : "JORDAN"}</span><p>{line.text}</p></div>)}</article>
                </>}
        </div>
      </section>
    </main>
  );
}

function formatTime(seconds: number) {
  return `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;
}

function signature(job: AudioJob | null) {
  return job ? JSON.stringify([job.job_id, job.status, job.url, job.error_message, job.script.length]) : "none";
}
