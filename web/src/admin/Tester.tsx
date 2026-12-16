import { FlaskConical } from "lucide-react";
import { useEffect, useState } from "react";
import { api, useLoad } from "../lib/api";
import { ApiSamples } from "../lib/ApiSamples";
import { Button, Card, inputClass, Label, Notice, PageTitle, Select } from "../lib/ui";
import { Player } from "../lib/voice";
import type { Key } from "./Customers";

export function Tester() {
  const keys = useLoad<{ keys: Key[] }>("/api/keys").data?.keys.filter((k) => k.is_active) ?? [];
  const voices = useLoad<{ voices: { id: string; name: string }[] }>("/api/voices").data?.voices ?? [];
  const status = useLoad<{ services: { id: string; port: number }[] }>("/api/status").data;
  const [base, setBase] = useState("http://localhost:8000");
  const [key, setKey] = useState("");
  const [voice, setVoice] = useState("");
  const [text, setText] = useState("សួស្តី! Welcome to Koda Voice.");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [sound, setSound] = useState("");
  const port = status?.services.find((s) => s.id === "server")?.port;
  useEffect(() => { if (port) setBase(`http://localhost:${port}`); }, [port]);
  useEffect(() => () => { if (sound) URL.revokeObjectURL(sound); }, [sound]);

  const test = async () => {
    setBusy(true);
    setError("");
    try {
      const secret = key ? (await api<{ key: string }>(`/api/keys/${key}/reveal`)).key : "";
      const res = await fetch(`${base}/api/tts`, {
        method: "POST", headers: { "Content-Type": "application/json", ...(secret && { "X-API-Key": secret }) },
        body: JSON.stringify({ text, ...(voice && { voice }) }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(`${res.status}: ${body?.error?.message ?? (typeof body?.detail === "string" ? body.detail : body?.detail?.message) ?? "Request failed"}`);
      }
      setSound(URL.createObjectURL(await res.blob()));
    } catch (e) {
      setError(e instanceof TypeError ? `Nothing answered at ${base}. Start Koda Voice on the Services page.` : (e as Error).message);
    }
    setBusy(false);
  };
  return (
    <>
      <PageTitle title="API test">Send one real request, the same way a customer's app would.</PageTitle>
      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-2">
        <Card className="space-y-4">
          <div><Label htmlFor="b">Server address</Label><input id="b" value={base} onChange={(e) => setBase(e.target.value.replace(/\/$/, ""))} className={`${inputClass} font-mono`} /></div>
          <div><Label htmlFor="k">Customer</Label><Select id="k" value={key} onChange={(e) => setKey(e.target.value)}><option value="">No key</option>{keys.map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}</Select></div>
          <div><Label htmlFor="v">Voice</Label><Select id="v" value={voice} onChange={(e) => setVoice(e.target.value)}><option value="">Default</option>{voices.map((v) => <option key={v.id} value={v.name}>{v.name}</option>)}</Select></div>
          <div><Label htmlFor="t">Text</Label><textarea id="t" rows={3} value={text} onChange={(e) => setText(e.target.value)} className={inputClass} /></div>
          <Button busy={busy} disabled={!text.trim()} onClick={test}>{!busy && <FlaskConical />}Send request</Button>
          {error && <Notice tone="bad">{error}</Notice>}
          {sound && <Player src={sound} seconds={0} label="Test result" autoPlay />}
        </Card>
        <Card><h2 className="mb-4 text-lg">Code to share</h2><ApiSamples base={base} voice={voice || undefined} /></Card>
      </div>
    </>
  );
}
