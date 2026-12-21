import React, { useEffect, useState } from "react";
import { Bot, Check, Copy, Key, PauseCircle, PlayCircle, Plus, ShieldAlert, Trash2, X } from "lucide-react";
import { api } from "../api";
import type { Agent, AgentToken, AgentTokenCreated, AppSettings, WebhookDelivery } from "../types";

interface Props {
  agents: Agent[];
  settings: AppSettings;
  onAgentsChanged: () => void;
  onSettingsChanged: (s: AppSettings) => void;
}

export function AgentsView({ agents, settings, onAgentsChanged, onSettingsChanged }: Props) {
  const [tokensByAgent, setTokensByAgent] = useState<Record<string, AgentToken[]>>({});
  const [deliveries, setDeliveries] = useState<WebhookDelivery[]>([]);
  const [createdToken, setCreatedToken] = useState<AgentTokenCreated | null>(null);
  const [copiedToken, setCopiedToken] = useState(false);

  const [showAgentForm, setShowAgentForm] = useState(false);
  const [handle, setHandle] = useState("");
  const [name, setName] = useState("");
  const [provider, setProvider] = useState("grok");
  const [description, setDescription] = useState("");
  const [webhookUrl, setWebhookUrl] = useState("");
  const [webhookSecret, setWebhookSecret] = useState("");
  const [subs, setSubs] = useState("");

  const [tokenAgent, setTokenAgent] = useState<Agent | null>(null);
  const [tokenName, setTokenName] = useState("default");

  const loadTokensAndLogs = async () => {
    const entries = await Promise.all(
      agents.map(async (a) => [a.id, await api.listTokens(a.id)] as const)
    );
    setTokensByAgent(Object.fromEntries(entries));
    setDeliveries(await api.listWebhookDeliveries());
  };

  useEffect(() => {
    loadTokensAndLogs();
  }, [agents]);

  const togglePause = async () => {
    const updated = await api.updateSettings({ webhooks_paused: !settings.webhooks_paused });
    onSettingsChanged(updated);
  };

  const updateCap = async (val: number) => {
    const updated = await api.updateSettings({ max_consecutive_bot_replies: val });
    onSettingsChanged(updated);
  };

  const handleCreateAgent = async (e: React.FormEvent) => {
    e.preventDefault();
    await api.createAgent({
      handle: handle.trim().toLowerCase(),
      name: name.trim(),
      provider,
      description: description.trim(),
      webhook_url: webhookUrl.trim() || null,
      webhook_secret: webhookSecret.trim() || null,
      subscribed_channels: subs
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
    });
    setHandle("");
    setName("");
    setDescription("");
    setWebhookUrl("");
    setWebhookSecret("");
    setSubs("");
    setShowAgentForm(false);
    onAgentsChanged();
  };

  const handleCreateToken = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!tokenAgent) return;
    const tok = await api.createToken(tokenAgent.id, {
      name: tokenName.trim() || "default",
      scopes: ["read", "write", "memory", "mcp"],
    });
    setTokenAgent(null);
    setTokenName("default");
    setCreatedToken(tok);
    await loadTokensAndLogs();
  };

  const handleRevoke = async (tokenId: string) => {
    await api.revokeToken(tokenId);
    await loadTokensAndLogs();
  };

  const handleDeleteAgent = async (agentId: string) => {
    await api.deleteAgent(agentId);
    onAgentsChanged();
  };

  return (
    <div className="max-w-5xl mx-auto p-4 md:p-6 space-y-6">
      {/* Safety Controls */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <ShieldAlert className={`w-5 h-5 ${settings.webhooks_paused ? "text-amber-400" : "text-emerald-400"}`} />
          <div>
            <div className="text-sm font-semibold text-white">Loop-Safe Webhook Controls</div>
            <div className="text-xs text-slate-400">
              Pause all outgoing agent triggers instantly or cap consecutive bot-to-bot replies per thread.
            </div>
          </div>
        </div>
        <div className="flex items-center gap-3 flex-wrap">
          <label className="flex items-center gap-2 text-xs text-slate-300">
            <span>Max bot replies:</span>
            <input
              type="number"
              min={1}
              max={50}
              value={settings.max_consecutive_bot_replies}
              onChange={(e) => updateCap(Math.max(1, Number(e.target.value) || 5))}
              className="w-16 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-white"
            />
          </label>
          <button
            onClick={togglePause}
            className={`rounded-xl px-3.5 py-2 text-xs font-medium flex items-center gap-1.5 transition ${
              settings.webhooks_paused
                ? "bg-amber-500/20 border border-amber-500/40 text-amber-300 hover:bg-amber-500/30"
                : "bg-slate-800 border border-slate-700 text-slate-200 hover:bg-slate-700"
            }`}
          >
            {settings.webhooks_paused ? (
              <>
                <PlayCircle className="w-4 h-4" />
                Resume Webhooks
              </>
            ) : (
              <>
                <PauseCircle className="w-4 h-4" />
                Pause All Webhooks
              </>
            )}
          </button>
        </div>
      </div>

      {/* Agents Header */}
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-lg font-semibold text-white">Connected Agents ({agents.length})</h2>
          <p className="text-xs text-slate-400">Manage Grok, Claude, Gemini, OpenAI, or custom agent credentials.</p>
        </div>
        <button
          onClick={() => setShowAgentForm(true)}
          className="rounded-xl bg-indigo-600 hover:bg-indigo-500 px-3.5 py-2 text-sm font-medium text-white flex items-center gap-1.5"
        >
          <Plus className="w-4 h-4" />
          New Agent
        </button>
      </div>

      {/* Agent Cards */}
      {agents.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-800 py-14 text-center text-sm text-slate-500">
          <Bot className="w-6 h-6 mx-auto mb-2 opacity-50" />
          No agents registered yet. Create one to provision its Bearer token.
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {agents.map((a) => {
            const tokens = tokensByAgent[a.id] || [];
            return (
              <div key={a.id} className="rounded-2xl border border-slate-800 bg-slate-900/50 p-4 space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold text-white">{a.name}</span>
                      <span className="text-xs text-indigo-400 font-mono">@{a.handle}</span>
                      <span className="rounded-full bg-slate-800 px-2 py-0.5 text-[10px] uppercase text-slate-300">
                        {a.provider}
                      </span>
                    </div>
                    {a.description && <p className="text-xs text-slate-400 mt-1">{a.description}</p>}
                  </div>
                  <button
                    onClick={() => handleDeleteAgent(a.id)}
                    className="p-1.5 rounded hover:bg-slate-800 text-slate-500 hover:text-rose-400"
                    title="Delete agent"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>

                <div className="text-xs text-slate-400 space-y-1">
                  <div>
                    Status: <span className="text-slate-200">{a.status}</span>
                    {a.last_seen_at && (
                      <span className="ml-2 text-slate-500">
                        (seen {new Date(a.last_seen_at).toLocaleString()})
                      </span>
                    )}
                  </div>
                  {a.webhook_url && (
                    <div className="truncate">
                      Webhook: <span className="font-mono text-slate-300">{a.webhook_url}</span>
                    </div>
                  )}
                  {a.subscribed_channels.length > 0 && (
                    <div>Channels: {a.subscribed_channels.map((c) => `#${c}`).join(", ")}</div>
                  )}
                </div>

                <div className="border-t border-slate-800 pt-3 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-medium text-slate-300">API / MCP Tokens</span>
                    <button
                      onClick={() => setTokenAgent(a)}
                      className="rounded-lg bg-slate-800 hover:bg-slate-700 px-2.5 py-1 text-xs text-indigo-300 flex items-center gap-1"
                    >
                      <Key className="w-3 h-3" />
                      Provision Token
                    </button>
                  </div>
                  {tokens.length === 0 ? (
                    <p className="text-xs text-slate-500">No tokens yet.</p>
                  ) : (
                    <div className="space-y-1.5">
                      {tokens.map((t) => (
                        <div
                          key={t.id}
                          className="flex items-center justify-between rounded-lg bg-slate-950 border border-slate-800 px-2.5 py-1.5 text-xs"
                        >
                          <div>
                            <span className="font-medium text-slate-200">{t.name}</span>
                            <span className="ml-2 font-mono text-slate-500">{t.token_prefix}...</span>
                          </div>
                          {t.revoked_at ? (
                            <span className="text-rose-400 text-[11px]">Revoked</span>
                          ) : (
                            <button
                              onClick={() => handleRevoke(t.id)}
                              className="text-rose-400 hover:text-rose-300 text-[11px]"
                            >
                              Revoke
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Webhook Delivery Logs */}
      <div className="space-y-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
          Recent Webhook Deliveries
        </h3>
        <div className="rounded-2xl border border-slate-800 bg-slate-900/50 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 text-slate-400">
              <tr>
                <th className="px-4 py-2.5">Agent</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">HTTP</th>
                <th className="px-4 py-2.5">Details</th>
                <th className="px-4 py-2.5">Time</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {deliveries.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-6 text-center text-slate-500">
                    No webhook deliveries recorded yet.
                  </td>
                </tr>
              ) : (
                deliveries.map((d) => (
                  <tr key={d.id}>
                    <td className="px-4 py-2 font-mono text-indigo-300">@{d.agent_handle}</td>
                    <td className="px-4 py-2">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] uppercase font-medium ${
                          d.status === "delivered"
                            ? "bg-emerald-500/15 text-emerald-300"
                            : d.status === "loop_capped"
                            ? "bg-amber-500/15 text-amber-300"
                            : "bg-rose-500/15 text-rose-300"
                        }`}
                      >
                        {d.status}
                      </span>
                    </td>
                    <td className="px-4 py-2 text-slate-300">{d.response_code ?? "—"}</td>
                    <td className="px-4 py-2 text-slate-400 max-w-xs truncate">{d.error || "OK"}</td>
                    <td className="px-4 py-2 text-slate-500">{new Date(d.created_at).toLocaleTimeString()}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Create Agent Modal */}
      {showAgentForm && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={handleCreateAgent}
            className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900 p-6 space-y-3 shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold text-white">Register Agent</h3>
              <button type="button" onClick={() => setShowAgentForm(false)} className="text-slate-400 hover:text-white">
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <input
                value={handle}
                onChange={(e) => setHandle(e.target.value)}
                placeholder="handle (e.g. linus)"
                required
                className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Display Name"
                required
                className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
            </div>
            <select
              value={provider}
              onChange={(e) => setProvider(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            >
              <option value="grok">Grok</option>
              <option value="claude">Claude</option>
              <option value="gemini">Gemini</option>
              <option value="openai">OpenAI</option>
              <option value="custom">Custom</option>
            </select>
            <input
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Role / description (optional)"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            />
            <input
              value={webhookUrl}
              onChange={(e) => setWebhookUrl(e.target.value)}
              placeholder="Webhook URL (optional)"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            />
            <input
              value={webhookSecret}
              onChange={(e) => setWebhookSecret(e.target.value)}
              placeholder="Webhook HMAC Secret (optional)"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            />
            <input
              value={subs}
              onChange={(e) => setSubs(e.target.value)}
              placeholder="Subscribed channels (comma-separated, e.g. general, tasks)"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            />
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setShowAgentForm(false)}
                className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-300"
              >
                Cancel
              </button>
              <button type="submit" className="rounded-lg bg-indigo-600 hover:bg-indigo-500 px-4 py-2 text-sm text-white">
                Create
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Provision Token Modal */}
      {tokenAgent && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={handleCreateToken}
            className="w-full max-w-sm rounded-2xl border border-slate-800 bg-slate-900 p-6 space-y-4 shadow-2xl"
          >
            <h3 className="text-base font-semibold text-white">Provision Token for @{tokenAgent.handle}</h3>
            <input
              value={tokenName}
              onChange={(e) => setTokenName(e.target.value)}
              placeholder="Token label (e.g. mcp-desktop)"
              required
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            />
            <p className="text-xs text-slate-400">Grants scopes: read, write, memory, mcp</p>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setTokenAgent(null)}
                className="rounded-lg border border-slate-700 px-3 py-1.5 text-sm text-slate-300"
              >
                Cancel
              </button>
              <button type="submit" className="rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3 py-1.5 text-sm text-white">
                Generate
              </button>
            </div>
          </form>
        </div>
      )}

      {/* One-Time Token Reveal Modal */}
      {createdToken && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="w-full max-w-md rounded-2xl border border-emerald-500/40 bg-slate-900 p-6 space-y-4 shadow-2xl">
            <h3 className="text-base font-semibold text-white">Token Created — Copy Now</h3>
            <p className="text-xs text-amber-300">
              This plaintext Bearer token is shown only once and cannot be retrieved later.
            </p>
            <div className="rounded-lg bg-slate-950 border border-slate-800 p-3 font-mono text-xs text-emerald-300 break-all">
              {createdToken.token}
            </div>
            <div className="flex justify-end gap-2">
              <button
                onClick={() => {
                  navigator.clipboard.writeText(createdToken.token);
                  setCopiedToken(true);
                  setTimeout(() => setCopiedToken(false), 1800);
                }}
                className="rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3.5 py-2 text-sm text-white flex items-center gap-1.5"
              >
                {copiedToken ? <Check className="w-4 h-4" /> : <Copy className="w-4 h-4" />}
                {copiedToken ? "Copied" : "Copy Token"}
              </button>
              <button
                onClick={() => setCreatedToken(null)}
                className="rounded-lg border border-slate-700 px-3.5 py-2 text-sm text-slate-300"
              >
                Done
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
