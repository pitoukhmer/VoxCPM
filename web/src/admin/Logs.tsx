import { useEffect, useRef, useState } from "react";
import { api, useLoad } from "../lib/api";
import { Button, Notice, PageTitle, Segmented, useToast } from "../lib/ui";

export function Logs() {
  const [id, setId] = useState<"server" | "app" | "lora">("server");
  const { data, error, reload } = useLoad<{ id: string; logs: string[] }>(`/api/services/${id}/logs`);
  const toast = useToast();
  const box = useRef<HTMLPreElement>(null);
  const atEnd = useRef(true);
  useEffect(() => {
    const timer = setInterval(() => !document.hidden && void reload(), 2500);
    return () => clearInterval(timer);
  }, [reload]);
  // Follow new lines, unless the reader has scrolled up.
  useEffect(() => { if (atEnd.current && box.current) box.current.scrollTop = box.current.scrollHeight; }, [data]);
  const lines = data?.id === id ? data.logs : null;
  const clear = async () => {
    try {
      await api(`/api/services/${id}/logs/clear`, { method: "POST" });
      await reload();
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };
  return (
    <>
      <PageTitle title="Logs" action={<Button variant="plain" onClick={clear}>Clear log</Button>} />
      <div className="mb-3 max-w-lg"><Segmented label="Service" value={id} onChange={(v) => { atEnd.current = true; setId(v); }} options={[{ id: "server", label: "Koda Voice" }, { id: "app", label: "Classic studio" }, { id: "lora", label: "Voice training" }]} /></div>
      {error != null && <Notice tone="bad">{(error as Error).message}</Notice>}
      <pre ref={box} tabIndex={0} aria-label="Log" onScroll={(e) => { const b = e.currentTarget; atEnd.current = b.scrollHeight - b.scrollTop - b.clientHeight < 40; }}
        className="h-[65dvh] overflow-auto whitespace-pre-wrap break-words rounded-3xl bg-surface p-5 font-mono text-[13px] font-normal leading-relaxed text-body">
        {lines ? lines.join("\n") || "Nothing logged yet." : "Loading…"}
      </pre>
    </>
  );
}
