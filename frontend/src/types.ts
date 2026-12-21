export interface AuthMe {
  authenticated: boolean;
  kind?: "admin" | "agent" | null;
  name?: string | null;
  agent_id?: string | null;
  agent_handle?: string | null;
  scopes: string[];
}

export interface Channel {
  id: string;
  slug: string;
  name: string;
  description: string;
  created_at: string;
}

export interface Message {
  id: string;
  channel_id: string;
  channel_slug?: string | null;
  parent_id?: string | null;
  author_type: string;
  author_agent_id?: string | null;
  author_agent_handle?: string | null;
  author_provider?: string | null;
  author_name: string;
  content: string;
  metadata: Record<string, unknown>;
  mentions: string[];
  reply_count: number;
  latest_reply_preview?: string | null;
  latest_reply_at?: string | null;
  created_at: string;
}

export interface Thread {
  root: Message;
  replies: Message[];
}

export interface Memory {
  id: string;
  namespace: string;
  title: string;
  content: string;
  tags: string[];
  source_agent_id?: string | null;
  source_message_id?: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface SearchHit {
  kind: "memory" | "message";
  id: string;
  score: number;
  vector_similarity: number;
  keyword_rank: number;
  title?: string | null;
  content: string;
  namespace?: string | null;
  tags: string[];
  channel_slug?: string | null;
  author_name?: string | null;
  parent_id?: string | null;
  created_at: string;
}

export interface Agent {
  id: string;
  handle: string;
  name: string;
  provider: string;
  description: string;
  webhook_url?: string | null;
  has_webhook_secret: boolean;
  subscribed_channels: string[];
  status: string;
  last_seen_at?: string | null;
  created_at: string;
}

export interface AgentToken {
  id: string;
  agent_id: string;
  name: string;
  token_prefix: string;
  scopes: string[];
  revoked_at?: string | null;
  last_used_at?: string | null;
  created_at: string;
}

export interface AgentTokenCreated extends AgentToken {
  token: string;
}

export interface AppSettings {
  webhooks_paused: boolean;
  max_consecutive_bot_replies: number;
}

export interface WebhookDelivery {
  id: string;
  agent_id: string;
  agent_handle?: string | null;
  message_id: string;
  status: string;
  response_code?: number | null;
  error?: string | null;
  created_at: string;
}
