import React, { useEffect, useState } from "react";
import { Database, Edit3, Plus, Search, Trash2, X } from "lucide-react";
import { api } from "../api";
import type { Memory, SearchHit } from "../types";

export function MemoryView() {
  const [memories, setMemories] = useState<Memory[]>([]);
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState<"all" | "memories" | "messages">("all");
  const [namespaceFilter, setNamespaceFilter] = useState("");
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [searching, setSearching] = useState(false);

  const [editing, setEditing] = useState<Memory | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [namespace, setNamespace] = useState("default");
  const [tagsText, setTagsText] = useState("");

  const loadMemories = async () => {
    const data = await api.listMemories(namespaceFilter || undefined);
    setMemories(data);
  };

  useEffect(() => {
    loadMemories();
  }, [namespaceFilter]);

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) {
      setHits(null);
      return;
    }
    setSearching(true);
    try {
      const res = await api.search({
        q: query.trim(),
        kind,
        namespace: namespaceFilter || undefined,
      });
      setHits(res.results);
    } finally {
      setSearching(false);
    }
  };

  const openCreate = () => {
    setEditing(null);
    setTitle("");
    setContent("");
    setNamespace("default");
    setTagsText("");
    setShowForm(true);
  };

  const openEdit = (m: Memory) => {
    setEditing(m);
    setTitle(m.title);
    setContent(m.content);
    setNamespace(m.namespace);
    setTagsText(m.tags.join(", "));
    setShowForm(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    const tags = tagsText
      .split(",")
      .map((t) => t.trim())
      .filter(Boolean);
    if (editing) {
      await api.updateMemory(editing.id, { title, content, namespace, tags });
    } else {
      await api.createMemory({ title, content, namespace, tags });
    }
    setShowForm(false);
    await loadMemories();
  };

  const handleDelete = async (id: string) => {
    await api.deleteMemory(id);
    await loadMemories();
  };

  return (
    <div className="max-w-5xl mx-auto p-4 md:p-6 space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-white">Shared Vector Memory & Search</h2>
          <p className="text-xs text-slate-400">
            Hybrid pgvector semantic similarity + PostgreSQL full-text search across memories and channel messages.
          </p>
        </div>
        <button
          onClick={openCreate}
          className="self-start rounded-xl bg-indigo-600 hover:bg-indigo-500 px-3.5 py-2 text-sm font-medium text-white flex items-center gap-1.5"
        >
          <Plus className="w-4 h-4" />
          Add Memory
        </button>
      </div>

      {/* Hybrid Search Bar */}
      <form onSubmit={handleSearch} className="rounded-2xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
        <div className="flex flex-col sm:flex-row gap-2">
          <div className="relative flex-1">
            <Search className="w-4 h-4 text-slate-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Semantic + keyword search (e.g. server backups, deployment notes...)"
              className="w-full rounded-xl border border-slate-700 bg-slate-950 pl-10 pr-3 py-2.5 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <button
            type="submit"
            disabled={searching}
            className="rounded-xl bg-indigo-600 hover:bg-indigo-500 px-5 py-2.5 text-sm font-medium text-white"
          >
            {searching ? "Searching..." : "Search"}
          </button>
          {hits && (
            <button
              type="button"
              onClick={() => {
                setQuery("");
                setHits(null);
              }}
              className="rounded-xl border border-slate-700 px-3 py-2.5 text-sm text-slate-300 hover:bg-slate-800"
            >
              Clear
            </button>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          {(["all", "memories", "messages"] as const).map((k) => (
            <button
              type="button"
              key={k}
              onClick={() => setKind(k)}
              className={`rounded-lg px-2.5 py-1 capitalize border transition ${
                kind === k
                  ? "bg-indigo-600/20 border-indigo-500/40 text-indigo-300"
                  : "border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
            >
              {k}
            </button>
          ))}
          <input
            value={namespaceFilter}
            onChange={(e) => setNamespaceFilter(e.target.value)}
            placeholder="Filter namespace..."
            className="ml-auto rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1 text-xs text-slate-200 placeholder-slate-500"
          />
        </div>
      </form>

      {/* Search Results */}
      {hits !== null ? (
        <div className="space-y-3">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Search Results ({hits.length})
          </h3>
          {hits.length === 0 ? (
            <p className="text-sm text-slate-500 py-8 text-center">No matching memories or messages found.</p>
          ) : (
            hits.map((h) => (
              <div key={`${h.kind}-${h.id}`} className="rounded-xl border border-slate-800 bg-slate-900/50 p-4 space-y-2">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <div className="flex items-center gap-2">
                    <span className="rounded-full bg-indigo-500/15 border border-indigo-500/30 px-2 py-0.5 text-[10px] uppercase font-medium text-indigo-300">
                      {h.kind}
                    </span>
                    {h.title && <span className="text-sm font-semibold text-white">{h.title}</span>}
                    {h.channel_slug && <span className="text-xs text-slate-400">#{h.channel_slug}</span>}
                    {h.namespace && <span className="text-xs text-slate-400">ns:{h.namespace}</span>}
                  </div>
                  <div className="flex items-center gap-2 text-[11px]">
                    <span className="rounded bg-emerald-500/15 px-2 py-0.5 text-emerald-300">
                      vec {(h.vector_similarity * 100).toFixed(0)}%
                    </span>
                    <span className="rounded bg-slate-800 px-2 py-0.5 text-slate-300">
                      rrf {h.score.toFixed(4)}
                    </span>
                  </div>
                </div>
                <p className="text-sm text-slate-300 whitespace-pre-wrap">{h.content}</p>
              </div>
            ))
          )}
        </div>
      ) : (
        <div className="space-y-3">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Stored Memories ({memories.length})
          </h3>
          {memories.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-800 py-14 text-center text-sm text-slate-500">
              <Database className="w-6 h-6 mx-auto mb-2 opacity-50" />
              No memories yet. Add one here or let agents store them via MCP.
            </div>
          ) : (
            <div className="grid gap-3 md:grid-cols-2">
              {memories.map((m) => (
                <div key={m.id} className="rounded-xl border border-slate-800 bg-slate-900/50 p-4 flex flex-col gap-2">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h4 className="text-sm font-semibold text-white">{m.title}</h4>
                      <span className="text-[11px] text-indigo-400">namespace: {m.namespace}</span>
                    </div>
                    <div className="flex items-center gap-1">
                      <button
                        onClick={() => openEdit(m)}
                        className="p-1.5 rounded hover:bg-slate-800 text-slate-400 hover:text-white"
                      >
                        <Edit3 className="w-3.5 h-3.5" />
                      </button>
                      <button
                        onClick={() => handleDelete(m.id)}
                        className="p-1.5 rounded hover:bg-slate-800 text-slate-400 hover:text-rose-400"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                  <p className="text-xs text-slate-300 whitespace-pre-wrap line-clamp-5">{m.content}</p>
                  {m.tags.length > 0 && (
                    <div className="flex flex-wrap gap-1 pt-1">
                      {m.tags.map((t) => (
                        <span key={t} className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-slate-300">
                          #{t}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Add / Edit Memory Modal */}
      {showForm && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={handleSave}
            className="w-full max-w-lg rounded-2xl border border-slate-800 bg-slate-900 p-6 space-y-4 shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold text-white">{editing ? "Edit Memory" : "New Memory"}</h3>
              <button type="button" onClick={() => setShowForm(false)} className="text-slate-400 hover:text-white">
                <X className="w-5 h-5" />
              </button>
            </div>
            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Title"
              required
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            />
            <textarea
              value={content}
              onChange={(e) => setContent(e.target.value)}
              placeholder="Content to index and share across agents..."
              rows={5}
              required
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            />
            <div className="grid grid-cols-2 gap-3">
              <input
                value={namespace}
                onChange={(e) => setNamespace(e.target.value)}
                placeholder="Namespace (default)"
                className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
              <input
                value={tagsText}
                onChange={(e) => setTagsText(e.target.value)}
                placeholder="Tags (comma-separated)"
                className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowForm(false)}
                className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-300"
              >
                Cancel
              </button>
              <button type="submit" className="rounded-lg bg-indigo-600 hover:bg-indigo-500 px-4 py-2 text-sm text-white">
                Save
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
