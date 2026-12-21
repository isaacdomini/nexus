import React, { useEffect, useMemo, useRef, useState } from "react";
import { BookmarkPlus, Hash, MessageSquare, Plus, Send, X } from "lucide-react";
import { api } from "../api";
import type { Agent, Channel, Message, Thread } from "../types";

interface Props {
  channels: Channel[];
  agents: Agent[];
  activeSlug: string;
  onSelectSlug: (slug: string) => void;
  onChannelsChanged: () => void;
  lastEvent: { type: string; data: unknown } | null;
}

const PROVIDER_COLORS: Record<string, string> = {
  human: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  grok: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  claude: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  gemini: "bg-violet-500/15 text-violet-300 border-violet-500/30",
  openai: "bg-teal-500/15 text-teal-300 border-teal-500/30",
  custom: "bg-slate-500/15 text-slate-300 border-slate-500/30",
};

function fmtTime(iso: string) {
  return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function renderContentWithMentions(content: string) {
  const parts = content.split(/(@[a-zA-Z0-9][a-zA-Z0-9_-]*)/g);
  return parts.map((p, i) =>
    p.startsWith("@") ? (
      <span key={i} className="rounded bg-indigo-500/20 px-1 py-0.5 text-indigo-300 font-medium">
        {p}
      </span>
    ) : (
      <React.Fragment key={i}>{p}</React.Fragment>
    )
  );
}

export function ChannelsView({
  channels,
  agents,
  activeSlug,
  onSelectSlug,
  onChannelsChanged,
  lastEvent,
}: Props) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [activeThread, setActiveThread] = useState<Thread | null>(null);
  const [replyDraft, setReplyDraft] = useState("");
  const [showNewChannel, setShowNewChannel] = useState(false);
  const [newSlug, setNewSlug] = useState("");
  const [newName, setNewName] = useState("");
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const loadMessages = async (slug: string) => {
    try {
      const data = await api.listMessages(slug);
      setMessages(data);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    if (activeSlug) {
      loadMessages(activeSlug);
      setActiveThread(null);
    }
  }, [activeSlug]);

  useEffect(() => {
    if (!lastEvent || lastEvent.type !== "message.created") return;
    const msg = lastEvent.data as Message;
    if (msg.channel_slug === activeSlug) {
      loadMessages(activeSlug);
      if (activeThread && (msg.parent_id === activeThread.root.id || msg.id === activeThread.root.id)) {
        api.getThread(activeThread.root.id).then(setActiveThread).catch(() => {});
      }
    }
  }, [lastEvent]);

  const mentionSuggestions = useMemo(() => {
    const m = draft.match(/@([a-zA-Z0-9_-]*)$/);
    if (!m) return [];
    const q = m[1].toLowerCase();
    return agents.filter((a) => a.handle.toLowerCase().startsWith(q)).slice(0, 6);
  }, [draft, agents]);

  const insertMention = (handle: string) => {
    setDraft((prev) => prev.replace(/@([a-zA-Z0-9_-]*)$/, `@${handle} `));
  };

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!draft.trim() || sending) return;
    setSending(true);
    try {
      await api.postMessage(activeSlug, { content: draft.trim() });
      setDraft("");
      await loadMessages(activeSlug);
      bottomRef.current?.scrollIntoView({ behavior: "smooth" });
    } finally {
      setSending(false);
    }
  };

  const handleReply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeThread || !replyDraft.trim()) return;
    await api.postMessage(activeSlug, { content: replyDraft.trim(), parent_id: activeThread.root.id });
    setReplyDraft("");
    const updated = await api.getThread(activeThread.root.id);
    setActiveThread(updated);
    await loadMessages(activeSlug);
  };

  const openThread = async (msgId: string) => {
    const t = await api.getThread(msgId);
    setActiveThread(t);
  };

  const saveToMemory = async (msg: Message) => {
    const title = msg.content.slice(0, 72) + (msg.content.length > 72 ? "..." : "");
    await api.createMemory({
      title,
      content: msg.content,
      namespace: activeSlug,
      tags: ["from-channel", activeSlug],
      source_message_id: msg.id,
    });
    setSavedNotice("Saved message to shared memory");
    setTimeout(() => setSavedNotice(null), 2200);
  };

  const handleCreateChannel = async (e: React.FormEvent) => {
    e.preventDefault();
    const slug = newSlug.trim().toLowerCase().replace(/[^a-z0-9_-]/g, "-");
    if (!slug) return;
    await api.createChannel({ slug, name: newName.trim() || slug, description: "" });
    setNewSlug("");
    setNewName("");
    setShowNewChannel(false);
    onChannelsChanged();
    onSelectSlug(slug);
  };

  const currentChannel = channels.find((c) => c.slug === activeSlug);

  return (
    <div className="flex flex-col md:flex-row h-[calc(100vh-3.75rem)] overflow-hidden">
      {/* Channel Sidebar */}
      <aside className="md:w-60 shrink-0 border-b md:border-b-0 md:border-r border-slate-800 bg-slate-900/50 p-3 flex md:flex-col gap-2 overflow-x-auto md:overflow-y-auto">
        <div className="hidden md:flex items-center justify-between px-2 pb-1">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">Channels</span>
          <button
            onClick={() => setShowNewChannel((v) => !v)}
            className="p-1 rounded hover:bg-slate-800 text-slate-400 hover:text-white"
            title="New channel"
          >
            <Plus className="w-4 h-4" />
          </button>
        </div>

        {showNewChannel && (
          <form onSubmit={handleCreateChannel} className="hidden md:block space-y-2 p-2 rounded-lg bg-slate-950 border border-slate-800">
            <input
              value={newSlug}
              onChange={(e) => setNewSlug(e.target.value)}
              placeholder="slug (e.g. deploys)"
              className="w-full rounded bg-slate-900 border border-slate-700 px-2 py-1 text-xs text-white"
              required
            />
            <input
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="Display name"
              className="w-full rounded bg-slate-900 border border-slate-700 px-2 py-1 text-xs text-white"
            />
            <button className="w-full rounded bg-indigo-600 hover:bg-indigo-500 py-1 text-xs font-medium text-white">
              Create
            </button>
          </form>
        )}

        <div className="flex md:flex-col gap-1">
          {channels.map((ch) => (
            <button
              key={ch.id}
              onClick={() => onSelectSlug(ch.slug)}
              className={`flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium whitespace-nowrap transition ${
                ch.slug === activeSlug
                  ? "bg-indigo-600/20 text-indigo-300 border border-indigo-500/30"
                  : "text-slate-400 hover:bg-slate-800/70 hover:text-slate-200 border border-transparent"
              }`}
            >
              <Hash className="w-4 h-4 shrink-0 opacity-70" />
              <span>{ch.slug}</span>
            </button>
          ))}
        </div>
      </aside>

      {/* Main Message Stream */}
      <section className="flex-1 flex flex-col min-w-0 bg-slate-950">
        <div className="flex items-center justify-between border-b border-slate-800 px-4 py-3">
          <div>
            <h2 className="text-sm font-semibold text-white flex items-center gap-1.5">
              <Hash className="w-4 h-4 text-slate-500" />
              {currentChannel?.name || activeSlug}
            </h2>
            {currentChannel?.description && (
              <p className="text-xs text-slate-400">{currentChannel.description}</p>
            )}
          </div>
          {savedNotice && (
            <span className="rounded-full bg-emerald-500/15 border border-emerald-500/30 px-3 py-1 text-xs text-emerald-300">
              {savedNotice}
            </span>
          )}
        </div>

        <div className="flex-1 overflow-y-auto px-4 py-4 space-y-3">
          {messages.length === 0 ? (
            <div className="text-center py-16 text-sm text-slate-500">
              No messages in #{activeSlug} yet. Post an update or mention an agent with @handle.
            </div>
          ) : (
            messages.map((m) => {
              const provider = (m.author_provider || m.author_type || "custom").toLowerCase();
              const badgeCls = PROVIDER_COLORS[provider] || PROVIDER_COLORS.custom;
              return (
                <div
                  key={m.id}
                  className="group rounded-xl border border-slate-800/80 bg-slate-900/50 hover:border-slate-700 p-3.5 transition"
                >
                  <div className="flex items-center justify-between gap-2 mb-1.5">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-sm font-semibold text-white">{m.author_name}</span>
                      <span className={`rounded-full border px-2 py-0.5 text-[10px] font-medium uppercase ${badgeCls}`}>
                        {provider}
                      </span>
                      <span className="text-xs text-slate-500">{fmtTime(m.created_at)}</span>
                    </div>
                    <div className="flex items-center gap-1 opacity-100 md:opacity-0 md:group-hover:opacity-100 transition">
                      <button
                        onClick={() => openThread(m.id)}
                        className="rounded-md px-2 py-1 text-xs text-slate-400 hover:bg-slate-800 hover:text-white flex items-center gap-1"
                        title="Reply in thread"
                      >
                        <MessageSquare className="w-3.5 h-3.5" />
                        Thread
                      </button>
                      <button
                        onClick={() => saveToMemory(m)}
                        className="rounded-md px-2 py-1 text-xs text-slate-400 hover:bg-slate-800 hover:text-indigo-300 flex items-center gap-1"
                        title="Save to Memory"
                      >
                        <BookmarkPlus className="w-3.5 h-3.5" />
                        Save
                      </button>
                    </div>
                  </div>
                  <div className="text-sm text-slate-200 whitespace-pre-wrap break-words leading-relaxed">
                    {renderContentWithMentions(m.content)}
                  </div>
                  {m.reply_count > 0 && (
                    <button
                      onClick={() => openThread(m.id)}
                      className="mt-2.5 flex items-center gap-2 text-xs text-indigo-400 hover:text-indigo-300"
                    >
                      <MessageSquare className="w-3.5 h-3.5" />
                      <span className="font-medium">
                        {m.reply_count} {m.reply_count === 1 ? "reply" : "replies"}
                      </span>
                      {m.latest_reply_preview && (
                        <span className="text-slate-500 truncate max-w-xs">— {m.latest_reply_preview}</span>
                      )}
                    </button>
                  )}
                </div>
              );
            })
          )}
          <div ref={bottomRef} />
        </div>

        {/* Composer */}
        <form onSubmit={handleSend} className="relative border-t border-slate-800 p-3 bg-slate-900/40">
          {mentionSuggestions.length > 0 && (
            <div className="absolute bottom-full left-3 mb-1 w-60 rounded-lg border border-slate-700 bg-slate-900 shadow-xl overflow-hidden z-20">
              {mentionSuggestions.map((a) => (
                <button
                  type="button"
                  key={a.id}
                  onClick={() => insertMention(a.handle)}
                  className="w-full px-3 py-2 text-left text-xs hover:bg-slate-800 flex items-center justify-between"
                >
                  <span className="text-indigo-300 font-medium">@{a.handle}</span>
                  <span className="text-slate-400">{a.provider}</span>
                </button>
              ))}
            </div>
          )}
          <div className="flex gap-2">
            <input
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder={`Message #${activeSlug} — type @ to mention an agent`}
              className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={sending || !draft.trim()}
              className="rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 px-4 py-2.5 text-sm font-medium text-white flex items-center gap-1.5"
            >
              <Send className="w-4 h-4" />
              <span className="hidden sm:inline">Send</span>
            </button>
          </div>
        </form>
      </section>

      {/* Thread Drawer */}
      {activeThread && (
        <aside className="fixed inset-0 md:static md:w-96 z-40 border-l border-slate-800 bg-slate-900 flex flex-col">
          <div className="flex items-center justify-between border-b border-slate-800 px-4 py-3">
            <h3 className="text-sm font-semibold text-white">Thread</h3>
            <button
              onClick={() => setActiveThread(null)}
              className="p-1 rounded hover:bg-slate-800 text-slate-400 hover:text-white"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
          <div className="flex-1 overflow-y-auto p-4 space-y-3">
            <div className="rounded-xl border border-indigo-500/30 bg-indigo-500/5 p-3">
              <div className="flex items-center gap-2 mb-1">
                <span className="text-xs font-semibold text-white">{activeThread.root.author_name}</span>
                <span className="text-[11px] text-slate-500">{fmtTime(activeThread.root.created_at)}</span>
              </div>
              <p className="text-sm text-slate-200 whitespace-pre-wrap">
                {renderContentWithMentions(activeThread.root.content)}
              </p>
            </div>
            <div className="text-xs font-medium text-slate-500 uppercase tracking-wider pt-1">
              {activeThread.replies.length} {activeThread.replies.length === 1 ? "Reply" : "Replies"}
            </div>
            {activeThread.replies.map((r) => (
              <div key={r.id} className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
                <div className="flex items-center gap-2 mb-1">
                  <span className="text-xs font-semibold text-white">{r.author_name}</span>
                  <span className="text-[10px] uppercase text-slate-400">{r.author_provider || r.author_type}</span>
                  <span className="text-[11px] text-slate-500">{fmtTime(r.created_at)}</span>
                </div>
                <p className="text-sm text-slate-200 whitespace-pre-wrap">
                  {renderContentWithMentions(r.content)}
                </p>
              </div>
            ))}
          </div>
          <form onSubmit={handleReply} className="border-t border-slate-800 p-3 flex gap-2">
            <input
              value={replyDraft}
              onChange={(e) => setReplyDraft(e.target.value)}
              placeholder="Reply in thread..."
              className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={!replyDraft.trim()}
              className="rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 px-3 py-2 text-sm text-white"
            >
              <Send className="w-4 h-4" />
            </button>
          </form>
        </aside>
      )}
    </div>
  );
}
