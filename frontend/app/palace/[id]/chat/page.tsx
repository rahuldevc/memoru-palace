"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useParams } from "next/navigation";
import {
  Bot,
  Check,
  Clipboard,
  History,
  MessageSquareText,
  Plus,
  Send,
  Sparkles,
  User,
} from "lucide-react";
import { api, ApiError, streamChat, type ChatMessage, type Citation } from "@/lib/api";
import { Modal } from "@/components/ui/Modal";
import { useToast } from "@/components/ui/ToastProvider";
import { useAppStore } from "@/store/useAppStore";

export default function ChatPage() {
  const vaultId = Number(useParams<{ id: string }>().id);
  const toast = useToast();
  const {
    documents,
    chatMessages,
    chatSessions,
    chatSessionId,
    grounded,
    chatDraft,
    enterChatVault,
    setChatMessages,
    addChatMessage,
    patchChatMessage,
    setChatSessions,
    setChatSessionId,
    setGrounded,
    setChatDraft,
    startNewChat,
  } = useAppStore();
  const [sending, setSending] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [citation, setCitation] = useState<Citation | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const ready = (documents[vaultId] ?? []).filter((doc) => doc.status === "ready").length;

  useEffect(() => { enterChatVault(vaultId); }, [enterChatVault, vaultId]);
  const refreshSessions = useCallback(() => {
    api.listChatSessions(vaultId)
      .then((sessions) => {
        // The store is shared, so another palace may be open by now.
        if (useAppStore.getState().chatVaultId === vaultId) setChatSessions(sessions);
      })
      .catch(() => {});
  }, [setChatSessions, vaultId]);
  useEffect(() => { refreshSessions(); }, [refreshSessions]);
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth" }); }, [chatMessages]);

  // Stay inside the API's limits: 50 items of 1 to 20,000 characters each.
  const historyPayload = useMemo(
    () => chatMessages
      .filter((message) => !message.failed && !message.streaming && message.content)
      .slice(-50)
      // The second step drops half a surrogate pair left behind by the cut.
      .map(({ role, content }) => ({ role, content: content.slice(0, 20_000).replace(/[\uD800-\uDBFF]$/, "") })),
    [chatMessages],
  );

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    const query = chatDraft.trim();
    if (!query || sending || (grounded && !ready)) return;
    const userMessage = makeMessage("user", query, grounded);
    const assistant = makeMessage("assistant", "", grounded, true);
    addChatMessage(userMessage);
    addChatMessage(assistant);
    setChatDraft("");
    setSending(true);
    // False once the user has switched palace or conversation while this was pending.
    const stillOpen = () => {
      const state = useAppStore.getState();
      return state.chatVaultId === vaultId && state.chatMessages.some((message) => message.id === assistant.id);
    };
    try {
      const done = await streamChat(
        vaultId,
        { query, chat_history: historyPayload, session_id: chatSessionId, grounded },
        (token) => {
          const current = useAppStore.getState().chatMessages.find((message) => message.id === assistant.id);
          patchChatMessage(assistant.id, { content: `${current?.content ?? ""}${token}` });
        },
      );
      patchChatMessage(assistant.id, {
        content: done.answer,
        citations: done.citations,
        grounded: done.grounded,
        streaming: false,
      });
      if (stillOpen()) setChatSessionId(done.session_id);
      refreshSessions();
    } catch (error) {
      // Keep the session the backend already opened, so a retry continues it.
      if (error instanceof ApiError && error.sessionId !== null) {
        if (stillOpen()) setChatSessionId(error.sessionId);
        refreshSessions();
      }
      patchChatMessage(assistant.id, {
        content: error instanceof Error ? error.message : "Could not generate an answer",
        failed: true,
        streaming: false,
      });
    } finally {
      setSending(false);
    }
  }

  async function restoreSession(sessionId: number) {
    try {
      const detail = await api.getChatSession(vaultId, sessionId);
      if (useAppStore.getState().chatVaultId !== vaultId) return;
      setChatSessionId(sessionId);
      setChatMessages(detail.messages.map((message) => ({
        id: String(message.id),
        role: message.role,
        content: message.content,
        citations: message.citations,
        grounded: message.grounded,
        // SQLite stamps datetime('now') in UTC with no zone marker, which the
        // browser would otherwise read as local time and show hours adrift from the
        // live messages beside it.
        createdAt: `${message.created_at}Z`,
      })));
      const lastAssistant = [...detail.messages].reverse().find((message) => message.role === "assistant");
      if (lastAssistant) setGrounded(lastAssistant.grounded);
      setHistoryOpen(false);
      toast("Conversation restored", "success");
    } catch (error) {
      toast(error instanceof Error ? error.message : "Could not restore chat", "error");
    }
  }

  async function copyAnswer(text: string) {
    try {
      // navigator.clipboard is undefined outside HTTPS and localhost.
      await navigator.clipboard.writeText(text);
      toast("Answer copied", "success");
    } catch {
      toast("Could not copy. Select the text and copy it manually.", "error");
    }
  }

  function evidenceLabel(message: ChatMessage) {
    if (!message.grounded) return message.content.startsWith("Open the source") ? "Workspace guidance" : "General AI · not source-grounded";
    if (!message.citations.length) return message.content.trim() === "Not found in source documents." ? "Grounded refusal" : "Source-grounded answer";
    const sources = new Set(message.citations.map((item) => item.filename)).size;
    const pages = new Set(message.citations.map((item) => `${item.filename}:${item.page_num}`)).size;
    return `${sources} ${sources === 1 ? "source" : "sources"} · ${pages} ${pages === 1 ? "page" : "pages"} cited`;
  }

  return (
    <main className="chat-page page-enter">
      <header className="page-header chat-page-header">
        <div><p className="eyebrow">GROUNDED CONVERSATION</p><h1>Ask your sources</h1><p>Use traceable palace evidence or switch to general AI knowledge when needed.</p></div>
        <div className="header-actions"><span className="source-count"><i />{ready} ready {ready === 1 ? "source" : "sources"}</span><button className="button secondary" onClick={() => setHistoryOpen(true)}><History size={16} />History{chatSessions.length > 0 && <b>{chatSessions.length}</b>}</button><button className="button secondary" onClick={startNewChat} disabled={!chatMessages.length}><Plus size={16} />New chat</button></div>
      </header>

      <section className="chat-panel">
        <div className="messages">
          {!chatMessages.length && <div className="chat-empty"><Sparkles /><h2>Ask your first question</h2><p>Request a definition, comparison, key finding, or overview from your material.</p><div>{["What are the key concepts?", "Summarize the main argument", "What is not covered?"].map((prompt) => <button onClick={() => setChatDraft(prompt)} key={prompt}>{prompt}</button>)}</div></div>}
          {chatMessages.map((message) => (
            <article className={`message ${message.role} ${message.grounded ? "grounded" : "general"} ${message.failed ? "failed" : ""}`} key={message.id}>
              <span className="avatar">{message.role === "user" ? <User /> : message.grounded ? <Sparkles /> : <Bot />}</span>
              <div><header><strong>{message.role === "user" ? "You" : "Memory Palace"}</strong><time>{new Date(message.createdAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</time></header><div className="message-copy">{message.streaming && !message.content ? <span className="typing"><i /><i /><i /></span> : renderCitations(message.content, message.citations, setCitation)}</div>{message.role === "assistant" && !message.streaming && <footer><span>{evidenceLabel(message)}</span><button onClick={() => copyAnswer(message.content)}><Clipboard size={14} />Copy</button></footer>}</div>
            </article>
          ))}
          <div ref={endRef} />
        </div>

        <div className="composer-wrap">
          {grounded && !ready && <p className="composer-notice">Add at least one ready source or switch to General AI.</p>}
          <form className={`composer ${grounded ? "grounded" : "general"}`} onSubmit={submit}>
            <textarea rows={1} maxLength={4000} value={chatDraft} onChange={(event) => setChatDraft(event.target.value)} placeholder={grounded ? "Ask a focused question about your sources…" : "Ask anything using general AI knowledge…"} disabled={sending || (grounded && !ready)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); event.currentTarget.form?.requestSubmit(); } }} />
            <div className="composer-bottom"><label className="mode-toggle"><input type="checkbox" checked={grounded} onChange={(event) => setGrounded(event.target.checked)} /><span /><strong>{grounded ? "Sources only" : "General AI"}</strong></label><small>{chatDraft.length} / 4000</small></div>
            <button className="send-button" disabled={!chatDraft.trim() || sending || (grounded && !ready)}><Send size={18} /></button>
          </form>
          <p className="composer-help"><span>Enter to send · Shift + Enter for a new line</span><span>{grounded ? "Unsupported claims are refused" : "General AI answers are not verified against your sources"}</span></p>
        </div>
      </section>

      <Modal open={historyOpen} onClose={() => setHistoryOpen(false)} className="history-modal">
        <p className="eyebrow">PALACE CONVERSATIONS</p><h2>Chat history</h2><p>Previous conversations stay available after starting a new chat.</p><div className="session-list">{chatSessions.length ? chatSessions.map((session) => <button className={chatSessionId === session.id ? "active" : ""} onClick={() => restoreSession(session.id)} key={session.id}><MessageSquareText size={18} /><div><strong>{session.title}</strong><small>{session.message_count} messages · {new Date(`${session.updated_at}Z`).toLocaleString()}</small></div><span>→</span></button>) : <div className="history-empty"><MessageSquareText /><strong>No saved conversations</strong><p>Your first completed chat will appear here.</p></div>}</div>
      </Modal>

      <Modal open={Boolean(citation)} onClose={() => setCitation(null)} className="citation-modal">
        {citation && <><p className="eyebrow">SOURCE EVIDENCE</p><h2>{citation.filename}</h2><div className="page-pill">PAGE {citation.page_num}</div><blockquote>{citation.chunk_text}</blockquote><p>This is the raw indexed chunk used to ground the answer.</p></>}
      </Modal>
    </main>
  );
}

function makeMessage(role: "user" | "assistant", content: string, grounded: boolean, streaming = false): ChatMessage {
  // Not crypto.randomUUID: it is missing when the app is opened over a LAN address.
  const id = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  return { id, role, content, citations: [], grounded, createdAt: new Date().toISOString(), streaming };
}

function renderCitations(text: string, citations: Citation[], select: (citation: Citation) => void) {
  const pattern = /(\[(?:[^\[\]]|\[[^\[\]]*\])+?,\s*p\.\d+\])/g;
  return text.split(pattern).map((part, index) => {
    const citation = citations.find((item) => part === `[${item.filename}, p.${item.page_num}]`);
    return citation ? <button className="citation-chip" onClick={() => select(citation)} key={`${part}-${index}`}><Check size={13} />{citation.filename} · p.{citation.page_num}</button> : part;
  });
}
