import { ExternalLink, Play, RotateCw, Square } from "lucide-react";
import { useEffect, useState } from "react";
import { api, useLoad } from "../lib/api";
import { Badge, Button, buttonClass, Card, CopyButton, inputClass, Label, Modal, Notice, PageTitle, Select, useToast } from "../lib/ui";

type Service = {
  id: string; name: string; description: string; status: "RUNNING" | "STARTING" | "STOPPED"; pid: number | null; port: number; device: string;
  uptime_seconds: number; url: string; docs_url: string | null; public_url: string | null; memory_mb: number;
};
type Status = {
  services: Service[]; public_url: string | null;
  system: { device_name?: string; system_memory_used_gb?: number; system_memory_total_gb?: number; system_memory_percent?: number };
};

const uptime = (s: number) => (s < 60 ? `${s}s` : s < 3600 ? `${Math.floor(s / 60)} min` : `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`);

export function Services() {
  const { data, error, reload } = useLoad<Status>("/api/status");
  const toast = useToast();
  const [stopAll, setStopAll] = useState(false);
  const [busy, setBusy] = useState("");
  useEffect(() => {
    const timer = setInterval(() => !document.hidden && void reload(), 2500);
    return () => clearInterval(timer);
  }, [reload]);

  const act = async (label: string, path: string, json: unknown = {}) => {
    setBusy(path);
    try {
      const r = await api<{ results?: Record<string, string> }>(path, { json });
      const failed = Object.values(r.results ?? {}).find((x) => x.startsWith("error"));
      toast(failed ?? label, failed ? "bad" : "ok");
    } catch (e) {
      toast((e as Error).message, "bad");
    }
    await reload();
    setBusy("");
  };
  const running = data?.services.filter((s) => s.status !== "STOPPED") ?? [];

  return (
    <>
      <PageTitle title="Services" action={
        <div className="flex gap-2">
          <Button variant="plain" disabled={!running.length} onClick={() => setStopAll(true)}>Stop all</Button>
          <Button variant="soft" busy={busy === "/api/start-all"} onClick={() => act("Starting everything", "/api/start-all")}>Start all</Button>
        </div>}>
        {data && <>{data.system.device_name}{data.system.system_memory_total_gb ? `, ${data.system.system_memory_used_gb} of ${data.system.system_memory_total_gb} GB memory in use` : ""}</>}
      </PageTitle>
      {error != null && <div className="mb-4"><Notice tone="bad">The admin hub is not answering. Check that it is still running.</Notice></div>}
      {data?.public_url && running.some((s) => s.id === "server") && (
        <Card className="mb-4 flex flex-wrap items-center gap-3">
          <div className="min-w-0 flex-1"><h2 className="text-base">Public link is on</h2><a href={data.public_url} target="_blank" rel="noreferrer" className="break-all font-mono text-sm text-soft-ink underline">{data.public_url}</a></div>
          <CopyButton text={data.public_url} label="Copy link" />
        </Card>
      )}
      <div className="space-y-3">{data?.services.map((s) => <ServiceCard key={s.id} s={s} act={act} busy={busy} />)}</div>
      {stopAll && (
        <Modal title="Stop all services?" onClose={() => setStopAll(false)}>
          <p>Customers cannot use the studio or API until you start Koda Voice again. Audio being made right now is lost.</p>
          <div className="mt-6 flex justify-end gap-2"><Button variant="ghost" onClick={() => setStopAll(false)}>Keep running</Button>
            <Button variant="danger" onClick={() => { setStopAll(false); void act("All services stopped", "/api/stop-all"); }}>Stop all</Button></div>
        </Modal>
      )}
    </>
  );
}

function ServiceCard({ s, act, busy }: { s: Service; act: (label: string, path: string, json?: unknown) => Promise<void>; busy: string }) {
  const [port, setPort] = useState(String(s.port));
  const [device, setDevice] = useState(s.device);
  const off = s.status === "STOPPED";
  const path = (a: string) => `/api/services/${s.id}/${a}`;
  return (
    <Card>
      <div className="flex flex-wrap items-start gap-x-6 gap-y-4">
        <div className="min-w-60 flex-1">
          <div className="flex items-center gap-3"><h2 className="text-lg">{s.name}</h2>
            <Badge tone={s.status === "RUNNING" ? "ok" : off ? "quiet" : "brand"}>{s.status === "RUNNING" ? "Running" : off ? "Stopped" : "Starting"}</Badge></div>
          <p className="mt-1 text-[15px]">{s.description}</p>
          {!off && <p className="mt-2 font-mono text-[13px] text-muted">port {s.port}, up {uptime(s.uptime_seconds)}{s.memory_mb ? `, ${(s.memory_mb / 1024).toFixed(1)} GB` : ""}</p>}
        </div>
        <div className="flex flex-wrap items-end gap-2">
          {off ? (
            <>
              {s.id === "server" && <div className="w-40"><Label htmlFor="dev">Runs on</Label><Select id="dev" value={device} onChange={(e) => setDevice(e.target.value)}>
                <option value="auto">Automatic</option><option value="mps">Apple chip</option><option value="cuda">NVIDIA GPU</option><option value="cpu">Processor only</option></Select></div>}
              <div className="w-24"><Label htmlFor={`port-${s.id}`}>Port</Label><input id={`port-${s.id}`} inputMode="numeric" value={port} onChange={(e) => setPort(e.target.value.replace(/\D/g, ""))} className={`${inputClass} font-mono`} /></div>
              <Button busy={busy === path("start")} disabled={!port} onClick={() => act(`Starting ${s.name}`, path("start"), { port: Number(port), device })}><Play />Start</Button>
            </>
          ) : (
            <>
              {s.status === "RUNNING" && <a href={s.url} target="_blank" rel="noreferrer" className={buttonClass("soft")}><ExternalLink />Open</a>}
              <Button variant="plain" busy={busy === path("restart")} onClick={() => act(`Restarting ${s.name}`, path("restart"))}><RotateCw />Restart</Button>
              <Button variant="danger" busy={busy === path("stop")} onClick={() => act(`${s.name} stopped`, path("stop"))}><Square />Stop</Button>
            </>
          )}
        </div>
      </div>
      {s.status === "STARTING" && <p className="mt-4 border-t pt-4 text-sm">Loading the voice model. This usually takes under a minute; the Logs page shows progress.</p>}
    </Card>
  );
}
