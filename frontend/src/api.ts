import type {
  Agent,
  AgentToken,
  AgentTokenCreated,
  AppSettings,
  AuthMe,
  Channel,
  Memory,
  Message,
  SearchHit,
  Thread,
  WebhookDelivery,
} from "./types";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    ...init,
  });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      if (data?.detail) msg = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
    } catch {
      // ignore non-JSON error
    }
    throw new Error(msg);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export const api = {
  me: () => req<AuthMe>("/api/auth/me"),
  login: (password: string) =>
    req<AuthMe>("/api/auth/login", { method: "POST", body: JSON.stringify({ password }) }),
  logout: () => req<{ ok: boolean }>("/api/auth/logout", { method: "POST" }),

  listChannels: () => req<Channel[]>("/api/channels"),
  createChannel: (body: { slug: string; name: string; description: string }) =>
    req<Channel>("/api/channels", { method: "POST", body: JSON.stringify(body) }),
  deleteChannel: (slug: string) => req<void>(`/api/channels/${encodeURIComponent(slug)}`, { method: "DELETE" }),

  listMessages: (slug: string, limit = 80) =>
    req<Message[]>(`/api/channels/${encodeURIComponent(slug)}/messages?limit=${limit}`),
  postMessage: (slug: string, body: { content: string; parent_id?: string | null }) =>
    req<Message>(`/api/channels/${encodeURIComponent(slug)}/messages`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getThread: (messageId: string) => req<Thread>(`/api/messages/${encodeURIComponent(messageId)}/thread`),

  listMemories: (namespace?: string) => {
    const qs = namespace ? `?namespace=${encodeURIComponent(namespace)}` : "";
    return req<Memory[]>(`/api/memories${qs}`);
  },
  createMemory: (body: {
    title: string;
    content: string;
    namespace?: string;
    tags?: string[];
    source_message_id?: string;
  }) => req<Memory>("/api/memories", { method: "POST", body: JSON.stringify(body) }),
  updateMemory: (id: string, body: Partial<{ title: string; content: string; namespace: string; tags: string[] }>) =>
    req<Memory>(`/api/memories/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteMemory: (id: string) => req<void>(`/api/memories/${encodeURIComponent(id)}`, { method: "DELETE" }),

  search: (params: { q: string; kind: "all" | "memories" | "messages"; namespace?: string; tags?: string; limit?: number }) => {
    const sp = new URLSearchParams({ q: params.q, kind: params.kind, limit: String(params.limit ?? 20) });
    if (params.namespace) sp.set("namespace", params.namespace);
    if (params.tags) sp.set("tags", params.tags);
    return req<{ query: string; results: SearchHit[] }>(`/api/search?${sp.toString()}`);
  },

  listAgents: () => req<Agent[]>("/api/agents"),
  createAgent: (body: {
    handle: string;
    name: string;
    provider: string;
    description?: string;
    webhook_url?: string | null;
    webhook_secret?: string | null;
    subscribed_channels?: string[];
  }) => req<Agent>("/api/agents", { method: "POST", body: JSON.stringify(body) }),
  updateAgent: (
    id: string,
    body: Partial<{
      name: string;
      provider: string;
      description: string;
      webhook_url: string | null;
      webhook_secret: string | null;
      subscribed_channels: string[];
    }>
  ) => req<Agent>(`/api/agents/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteAgent: (id: string) => req<void>(`/api/agents/${encodeURIComponent(id)}`, { method: "DELETE" }),

  listTokens: (agentId: string) => req<AgentToken[]>(`/api/agents/${encodeURIComponent(agentId)}/tokens`),
  createToken: (agentId: string, body: { name: string; scopes: string[] }) =>
    req<AgentTokenCreated>(`/api/agents/${encodeURIComponent(agentId)}/tokens`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  revokeToken: (tokenId: string) => req<void>(`/api/tokens/${encodeURIComponent(tokenId)}`, { method: "DELETE" }),

  getSettings: () => req<AppSettings>("/api/settings"),
  updateSettings: (body: Partial<AppSettings>) =>
    req<AppSettings>("/api/settings", { method: "PATCH", body: JSON.stringify(body) }),

  listWebhookDeliveries: () => req<WebhookDelivery[]>("/api/webhooks/deliveries?limit=40"),
};
