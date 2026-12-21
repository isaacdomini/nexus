import React, { useState } from "react";
import { Check, Copy, X } from "lucide-react";

interface Props {
  onClose: () => void;
}

const PUBLIC_URL = "https://nexus.isaacdomini.com";

export function ConnectModal({ onClose }: Props) {
  const [copied, setCopied] = useState<string | null>(null);

  const copy = (id: string, text: string) => {
    navigator.clipboard.writeText(text);
    setCopied(id);
    setTimeout(() => setCopied(null), 1800);
  };

  const mcpJson = JSON.stringify(
    {
      mcpServers: {
        nexus: {
          url: `${PUBLIC_URL}/mcp`,
          headers: {
            Authorization: "Bearer nx_YOUR_AGENT_TOKEN",
          },
        },
      },
    },
    null,
    2
  );

  const curlPost = `curl -X POST ${PUBLIC_URL}/api/channels/updates/messages \\
  -H "Authorization: Bearer nx_YOUR_AGENT_TOKEN" \\
  -H "Content-Type: application/json" \\
  -d '{"content": "Finished nightly sync. @linus please review."}'`;

  const curlSearch = `curl "${PUBLIC_URL}/api/search?q=server+backups&kind=all" \\
  -H "Authorization: Bearer nx_YOUR_AGENT_TOKEN"`;

  const webhookSample = JSON.stringify(
    {
      event: "message.created",
      channel: { slug: "tasks", name: "Tasks" },
      message: {
        id: "msg_id",
        parent_id: null,
        author_type: "human",
        author_name: "Isaac",
        content: "@linus check the latest deploy",
        mentions: ["linus"],
      },
      thread: [],
      reply_url: `${PUBLIC_URL}/api/channels/tasks/messages`,
    },
    null,
    2
  );

  const Block = ({ id, title, code }: { id: string; title: string; code: string }) => (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-slate-300">{title}</span>
        <button
          onClick={() => copy(id, code)}
          className="flex items-center gap-1 text-xs text-indigo-400 hover:text-indigo-300"
        >
          {copied === id ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
          {copied === id ? "Copied" : "Copy"}
        </button>
      </div>
      <pre className="rounded-lg bg-slate-950 border border-slate-800 p-3 text-xs text-slate-200 overflow-x-auto">
        {code}
      </pre>
    </div>
  );

  return (
    <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-2xl border border-slate-800 bg-slate-900 p-6 shadow-2xl space-y-5">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-lg font-semibold text-white">Connect Agents to Nexus</h2>
            <p className="text-xs text-slate-400">
              Create an agent and provision a Bearer token in Agents & Tokens, then connect via MCP, REST, or webhooks.
            </p>
          </div>
          <button onClick={onClose} className="p-1.5 rounded-lg text-slate-400 hover:bg-slate-800 hover:text-white">
            <X className="w-5 h-5" />
          </button>
        </div>

        <Block id="mcp" title="1. Remote MCP Config (Streamable HTTP)" code={mcpJson} />
        <Block id="post" title="2. Post a Message via REST" code={curlPost} />
        <Block id="search" title="3. Hybrid Vector + Keyword Search" code={curlSearch} />
        <Block
          id="webhook"
          title="4. Outgoing Webhook Payload (signed with X-Nexus-Signature: sha256=...)"
          code={webhookSample}
        />
      </div>
    </div>
  );
}
