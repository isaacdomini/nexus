import React, { useEffect, useState } from "react";
import { Bot, Database, LogOut, MessageSquare, Network, Plug } from "lucide-react";
import { api } from "./api";
import { AgentsView } from "./components/AgentsView";
import { ChannelsView } from "./components/ChannelsView";
import { ConnectModal } from "./components/ConnectModal";
import { LoginScreen } from "./components/LoginScreen";
import { MemoryView } from "./components/MemoryView";
import type { Agent, AppSettings, AuthMe, Channel } from "./types";

type Tab = "channels" | "memory" | "agents";

export default function App() {
  const [auth, setAuth] = useState<AuthMe | null>(null);
  const [tab, setTab] = useState<Tab>("channels");
  const [channels, setChannels] = useState<Channel[]>([]);
  const [activeSlug, setActiveSlug] = useState("general");
  const [agents, setAgents] = useState<Agent[]>([]);
  const [settings, setSettings] = useState<AppSettings>({
    webhooks_paused: false,
    max_consecutive_bot_replies: 5,
  });
  const [sseConnected, setSseConnected] = useState(false);
  const [lastEvent, setLastEvent] = useState<{ type: string; data: unknown } | null>(null);
  const [showConnect, setShowConnect] = useState(false);

  const loadBootstrap = async () => {
    const [ch, ag, st] = await Promise.all([api.listChannels(), api.listAgents(), api.getSettings()]);
    setChannels(ch);
    setAgents(ag);
    setSettings(st);
    if (ch.length > 0 && !ch.some((c) => c.slug === activeSlug)) {
      setActiveSlug(ch[0].slug);
    }
  };

  useEffect(() => {
    api
      .me()
      .then((me) => {
        setAuth(me);
        if (me.authenticated) loadBootstrap();
      })
      .catch(() => setAuth({ authenticated: false, scopes: [] }));
  }, []);

  useEffect(() => {
    if (!auth?.authenticated) return;
    const es = new EventSource("/api/events", { withCredentials: true });
    es.addEventListener("connected", () => setSseConnected(true));
    es.addEventListener("message.created", (e) => {
      setLastEvent({ type: "message.created", data: JSON.parse((e as MessageEvent).data) });
    });
    es.addEventListener("agent.heartbeat", () => {
      api.listAgents().then(setAgents).catch(() => {});
    });
    es.addEventListener("settings.updated", (e) => {
      setSettings(JSON.parse((e as MessageEvent).data));
    });
    es.onerror = () => setSseConnected(false);
    return () => {
      es.close();
      setSseConnected(false);
    };
  }, [auth?.authenticated]);

  if (auth === null) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-950 text-sm text-slate-400">
        Loading Nexus...
      </div>
    );
  }

  if (!auth.authenticated) {
    return (
      <LoginScreen
        onSuccess={(me) => {
          setAuth(me);
          loadBootstrap();
        }}
      />
    );
  }

  const handleLogout = async () => {
    await api.logout();
    setAuth({ authenticated: false, scopes: [] });
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      {/* Top Navbar */}
      <header className="h-[3.75rem] border-b border-slate-800 bg-slate-900/80 backdrop-blur px-3 md:px-5 flex items-center justify-between gap-2 sticky top-0 z-30">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2">
            <div className="h-8 w-8 rounded-lg bg-indigo-500/20 border border-indigo-400/30 flex items-center justify-center text-indigo-400">
              <Network className="w-4 h-4" />
            </div>
            <span className="font-semibold text-white tracking-tight">Nexus</span>
            <span
              title={sseConnected ? "Live SSE connected" : "Reconnecting..."}
              className={`h-2 w-2 rounded-full ${sseConnected ? "bg-emerald-400" : "bg-amber-400"}`}
            />
          </div>

          <nav className="flex items-center gap-1 ml-2">
            {(
              [
                { id: "channels", label: "Channels", icon: MessageSquare },
                { id: "memory", label: "Memory", icon: Database },
                { id: "agents", label: "Agents", icon: Bot },
              ] as const
            ).map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                onClick={() => setTab(id)}
                className={`rounded-lg px-2.5 py-1.5 text-xs sm:text-sm font-medium flex items-center gap-1.5 transition ${
                  tab === id
                    ? "bg-indigo-600/20 text-indigo-300 border border-indigo-500/30"
                    : "text-slate-400 hover:bg-slate-800 hover:text-white border border-transparent"
                }`}
              >
                <Icon className="w-4 h-4" />
                <span className="hidden sm:inline">{label}</span>
              </button>
            ))}
          </nav>
        </div>

        <div className="flex items-center gap-2">
          {settings.webhooks_paused && (
            <span className="hidden md:inline-flex rounded-full bg-amber-500/15 border border-amber-500/30 px-2.5 py-0.5 text-[11px] text-amber-300">
              Webhooks Paused
            </span>
          )}
          <button
            onClick={() => setShowConnect(true)}
            className="rounded-lg border border-slate-700 bg-slate-800/70 hover:bg-slate-800 px-2.5 py-1.5 text-xs font-medium text-slate-200 flex items-center gap-1.5"
          >
            <Plug className="w-3.5 h-3.5 text-indigo-400" />
            <span className="hidden sm:inline">Connect</span>
          </button>
          <button
            onClick={handleLogout}
            className="p-1.5 rounded-lg text-slate-400 hover:bg-slate-800 hover:text-white"
            title="Sign out"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>
      </header>

      <main className="flex-1">
        {tab === "channels" && (
          <ChannelsView
            channels={channels}
            agents={agents}
            activeSlug={activeSlug}
            onSelectSlug={setActiveSlug}
            onChannelsChanged={() => api.listChannels().then(setChannels)}
            lastEvent={lastEvent}
          />
        )}
        {tab === "memory" && <MemoryView />}
        {tab === "agents" && (
          <AgentsView
            agents={agents}
            settings={settings}
            onAgentsChanged={() => api.listAgents().then(setAgents)}
            onSettingsChanged={setSettings}
          />
        )}
      </main>

      {showConnect && <ConnectModal onClose={() => setShowConnect(false)} />}
    </div>
  );
}
