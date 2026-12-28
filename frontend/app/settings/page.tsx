"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowLeft, Bot, Database, Headphones, KeyRound, Save, Settings2, TestTube2 } from "lucide-react";
import { api, type AppSettings } from "@/lib/api";
import { Spinner } from "@/components/ui/Spinner";
import { useToast } from "@/components/ui/ToastProvider";

type Provider = AppSettings["ai_provider"];
const providers: { id: Provider; name: string; model: keyof AppSettings; configured: keyof AppSettings; hint: keyof AppSettings }[] = [
  { id: "gemini", name: "Google Gemini", model: "gemini_model", configured: "gemini_key_configured", hint: "gemini_key_hint" },
  { id: "openrouter", name: "OpenRouter", model: "openrouter_model", configured: "openrouter_key_configured", hint: "openrouter_key_hint" },
  { id: "openai", name: "OpenAI", model: "openai_model", configured: "openai_key_configured", hint: "openai_key_hint" },
  { id: "anthropic", name: "Anthropic Claude", model: "anthropic_model", configured: "anthropic_key_configured", hint: "anthropic_key_hint" },
  { id: "xai", name: "xAI Grok", model: "xai_model", configured: "xai_key_configured", hint: "xai_key_hint" },
];

export default function SettingsPage() {
  const toast = useToast();
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [keys, setKeys] = useState<Record<string, string>>({});
  const [loadError, setLoadError] = useState("");
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState("");

  const load = useCallback(() => {
    api.getSettings().then(setSettings).catch((error) => setLoadError(error instanceof Error ? error.message : "Could not load settings"));
  }, []);

  useEffect(() => { load(); }, [load]);

  const active = useMemo(() => providers.find((provider) => provider.id === settings?.ai_provider), [settings?.ai_provider]);
  if (!settings) return <main className="settings-page">{loadError
    ? <div className="settings-hero" role="alert"><h1>Settings unavailable</h1><p>{loadError}</p><button className="button primary" type="button" onClick={() => { setLoadError(""); load(); }}>Retry</button> <Link className="button secondary" href="/"><ArrowLeft size={16} />Back to palaces</Link></div>
    : <Spinner label="Loading local settings" />}</main>;

  function patch<K extends keyof AppSettings>(field: K, value: AppSettings[K]) {
    setTestResult("");
    setSettings((current) => current ? { ...current, [field]: value } : current);
  }

  async function save(silent = false) {
    const current = settings;
    if (!current) return null;
    setSaving(true);
    try {
      const payload: Record<string, unknown> = {
        ai_provider: current.ai_provider,
        gemini_model: current.gemini_model,
        openrouter_model: current.openrouter_model,
        openai_model: current.openai_model,
        anthropic_model: current.anthropic_model,
        xai_model: current.xai_model,
        max_upload_bytes: current.max_upload_bytes,
        whisper_model: current.whisper_model,
        youtube_cookies_browser: current.youtube_cookies_browser,
        youtube_cookie_file: current.youtube_cookie_file,
        youtube_user_agent: current.youtube_user_agent,
        youtube_proxy: current.youtube_proxy,
        preload_embedding_model: current.preload_embedding_model,
        preload_whisper_model: current.preload_whisper_model,
        room_video_provider: current.room_video_provider ?? "none",
        tts_provider: current.tts_provider,
        audio_script_provider: current.audio_script_provider,
        audio_voice_a: current.audio_voice_a,
        audio_voice_b: current.audio_voice_b,
        kokoro_voice_a: current.kokoro_voice_a,
        kokoro_voice_b: current.kokoro_voice_b,
        kokoro_lang_code: current.kokoro_lang_code,
        demo_cache_enabled: current.demo_cache_enabled,
        log_level: current.log_level,
        log_timezone: current.log_timezone,
        log_file: current.log_file,
        log_max_bytes: current.log_max_bytes,
        log_backup_count: current.log_backup_count,
        database_path: current.database_path,
        chroma_persist_dir: current.chroma_persist_dir,
        upload_dir: current.upload_dir,
        audio_output_dir: current.audio_output_dir,
        demo_cache_path: current.demo_cache_path,
        cors_origins: current.cors_origins,
      };
      Object.entries(keys).forEach(([key, value]) => value.trim() && (payload[key] = value.trim()));
      const updated = await api.updateSettings(payload);
      // A restart stays pending even when a later save changes nothing that needs one.
      setSettings({ ...updated, restart_required: Array.from(new Set([...current.restart_required, ...updated.restart_required])) });
      setKeys({});
      if (!silent) toast(updated.restart_required.length ? "Settings saved; restart required for some changes" : "Settings saved", "success");
      return updated;
    } catch (error) {
      toast(error instanceof Error ? error.message : "Could not save settings", "error");
      throw error;
    } finally {
      setSaving(false);
    }
  }

  async function testProvider() {
    setTesting(true);
    setTestResult("");
    try {
      await save(true);
      const result = await api.testProvider();
      setTestResult(`${result.provider} · ${result.model} — ${result.message}`);
    } catch (error) {
      setTestResult(error instanceof Error ? error.message : "Provider test failed");
    } finally {
      setTesting(false);
    }
  }

  return (
    <main className="settings-page">
      <nav className="topbar full-bleed"><Link className="wordmark" href="/"><strong>Memory Palace</strong><small>Spatial, source-aware learning</small></Link><Link className="button secondary" href="/"><ArrowLeft size={16} />Back to palaces</Link></nav>
      <header className="settings-hero"><p className="eyebrow">LOCAL CONFIGURATION</p><h1>Settings</h1><p>Choose providers, models, storage, transcription, audio, and diagnostic behavior. Secrets stay on the FastAPI server.</p></header>
      {settings.restart_required.length > 0 && <div className="restart-banner"><Settings2 /><div><strong>Restart required</strong><p>{settings.restart_required.join(", ")}</p></div></div>}

      <form className="settings-workspace" onSubmit={(event) => { event.preventDefault(); save().catch(() => {}); /* save() already showed the error */ }}>
        <SettingsSection icon={<KeyRound />} eyebrow="AI PROVIDER" title="Models & credentials" copy="Choose one provider for grounded chat, general AI, artifacts, and generated scripts.">
          <label className="field full">Active provider<select size={providers.length + 1} value={settings.ai_provider} onChange={(event) => patch("ai_provider", event.target.value as Provider)}>{providers.map((provider) => <option value={provider.id} key={provider.id}>{provider.name}</option>)}<option value="codex">Local Codex (ChatGPT sign-in)</option></select></label>
          {settings.ai_provider === "codex" && <div className="provider-card">
            <header><strong>Codex · ChatGPT sign-in</strong></header>
            <p className="field full">Sign in separately with the Codex CLI. Prompts and relevant source excerpts go to OpenAI. Each request uses a fresh read-only session without tools.</p>
            <button className="button secondary" type="button" onClick={testProvider} disabled={testing || saving}><TestTube2 size={16} />{testing ? "Testing…" : "Test selected provider"}</button>
            <p role="status">{testResult}</p>
          </div>}
          {active && <div className="provider-card">
            <header><strong>{active.name}</strong><span className={settings[active.configured] ? "configured" : "missing"}>{settings[active.configured] ? "Key configured" : "Key missing"}</span></header>
            <label className="field full">API key<input type="password" autoComplete="new-password" value={keys[`${active.id}_api_key`] ?? ""} onChange={(event) => setKeys((current) => ({ ...current, [`${active.id}_api_key`]: event.target.value }))} placeholder={settings[active.configured] ? `Keep ${String(settings[active.hint] ?? "configured key")} or enter a replacement` : `Paste your ${active.name} API key`} /><small>Existing keys are masked and never returned to the browser.</small></label>
            <label className="field full">Model<input value={String(settings[active.model])} onChange={(event) => patch(active.model, event.target.value as never)} placeholder="Model name" spellCheck={false} /><small>Type the model ID exactly as {active.name} lists it.</small></label>
            <button className="button secondary" type="button" onClick={testProvider} disabled={testing || saving}><TestTube2 size={16} />{testing ? "Testing…" : "Test selected provider"}</button>
            <p role="status">{testResult}</p>
          </div>}
        </SettingsSection>

        <SettingsSection icon={<Bot />} eyebrow="INGESTION" title="Models & uploads" copy="Control local model startup, upload limits, and YouTube access.">
          <NumberField label="Maximum upload size (MB)" value={Math.round(settings.max_upload_bytes / 1048576)} onChange={(value) => patch("max_upload_bytes", value * 1048576)} />
          <TextField label="Whisper model" value={settings.whisper_model} onChange={(value) => patch("whisper_model", value)} />
          <label className="field">YouTube cookies browser<select value={settings.youtube_cookies_browser} onChange={(event) => patch("youtube_cookies_browser", event.target.value)}><option value="">None</option><option>firefox</option><option>edge</option><option>chrome</option><option>brave</option></select><small>Use browser cookies when YouTube returns HTTP 403.</small></label>
          <TextField label="YouTube cookies.txt" value={settings.youtube_cookie_file} onChange={(value) => patch("youtube_cookie_file", value)} />
          <TextField full label="YouTube user-agent" value={settings.youtube_user_agent} onChange={(value) => patch("youtube_user_agent", value)} />
          <Toggle label="Preload MiniLM" copy="Faster first ingestion; slower startup." checked={settings.preload_embedding_model} onChange={(value) => patch("preload_embedding_model", value)} />
          <Toggle label="Preload Whisper" copy="Uses more memory at startup." checked={settings.preload_whisper_model} onChange={(value) => patch("preload_whisper_model", value)} />
        </SettingsSection>

        <SettingsSection icon={<Headphones />} eyebrow="AUDIO & MEDIA" title="Local & online voices and video" copy="Choose edge-tts, optional Kokoro-82M speech, and room video briefing mode.">
          <label className="field">TTS provider<select value={settings.tts_provider} onChange={(event) => patch("tts_provider", event.target.value as AppSettings["tts_provider"])}><option value="edge">edge-tts (online)</option><option value="kokoro">Kokoro-82M (local)</option><option value="auto">Auto</option></select></label>
          <label className="field">Script provider<select value={settings.audio_script_provider} onChange={(event) => patch("audio_script_provider", event.target.value as AppSettings["audio_script_provider"])}><option value="auto">AI, then local fallback</option><option value="gemini">Selected AI provider only</option><option value="local">Local extractive</option></select></label>
          <label className="field full">Room video briefing mode<select value={settings.room_video_provider} onChange={(event) => patch("room_video_provider", event.target.value as AppSettings["room_video_provider"])}><option value="none">Disabled (Static mnemonic artwork on room whiteboard)</option><option value="slidecast">Animated Slide-Cast (Local FFmpeg + TTS narration of page_index & citations)</option><option value="api">AI Motion Video (Cinematic AI video generation API)</option></select><small>Choose how room index & evidence video briefings are generated.</small></label>
          <TextField label="edge-tts Alex" value={settings.audio_voice_a} onChange={(value) => patch("audio_voice_a", value)} />
          <TextField label="edge-tts Jordan" value={settings.audio_voice_b} onChange={(value) => patch("audio_voice_b", value)} />
          <TextField label="Kokoro Alex" value={settings.kokoro_voice_a} onChange={(value) => patch("kokoro_voice_a", value)} />
          <TextField label="Kokoro Jordan" value={settings.kokoro_voice_b} onChange={(value) => patch("kokoro_voice_b", value)} />
        </SettingsSection>

        <SettingsSection icon={<Database />} eyebrow="ADVANCED" title="Storage & observability" copy="Path changes require a FastAPI restart.">
          <TextField full label="SQLite database" value={settings.database_path} onChange={(value) => patch("database_path", value)} />
          <TextField full label="ChromaDB directory" value={settings.chroma_persist_dir} onChange={(value) => patch("chroma_persist_dir", value)} />
          <TextField full label="Upload directory" value={settings.upload_dir} onChange={(value) => patch("upload_dir", value)} />
          <TextField full label="Audio directory" value={settings.audio_output_dir} onChange={(value) => patch("audio_output_dir", value)} />
          <label className="field">Log level<select value={settings.log_level} onChange={(event) => patch("log_level", event.target.value)}>{["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"].map((level) => <option key={level}>{level}</option>)}</select></label>
          <TextField label="Log timezone" value={settings.log_timezone} onChange={(value) => patch("log_timezone", value)} />
          <Toggle label="Emergency demo cache" copy="Use only during a planned offline demo." checked={settings.demo_cache_enabled} onChange={(value) => patch("demo_cache_enabled", value)} />
        </SettingsSection>

        <div className="settings-save"><p>Changes are written to the local <code>.env</code>.</p><button className="button primary" disabled={saving}><Save size={16} />{saving ? "Saving…" : "Save settings"}</button></div>
      </form>
    </main>
  );
}

function SettingsSection({ icon, eyebrow, title, copy, children }: { icon: React.ReactNode; eyebrow: string; title: string; copy: string; children: React.ReactNode }) {
  return <section className="settings-section"><header>{icon}<div><p>{eyebrow}</p><h2>{title}</h2><span>{copy}</span></div></header><div className="settings-fields">{children}</div></section>;
}
function TextField({ label, value, onChange, full = false }: { label: string; value: string; onChange: (value: string) => void; full?: boolean }) {
  return <label className={`field ${full ? "full" : ""}`}>{label}<input value={value} onChange={(event) => onChange(event.target.value)} /></label>;
}
function NumberField({ label, value, onChange }: { label: string; value: number; onChange: (value: number) => void }) {
  return <label className="field">{label}<input type="number" min={1} value={value} onChange={(event) => onChange(Number(event.target.value))} /></label>;
}
function Toggle({ label, copy, checked, onChange }: { label: string; copy: string; checked: boolean; onChange: (value: boolean) => void }) {
  return <label className="toggle"><input type="checkbox" checked={checked} onChange={(event) => onChange(event.target.checked)} /><span /><div><strong>{label}</strong><small>{copy}</small></div></label>;
}
