import { useState, type FormEvent } from "react";
import { api, useLoad, type Site } from "../lib/api";
import { Button, Card, inputClass, Label, Notice, PageTitle, Toggle, useToast } from "../lib/ui";

type Form = Pick<Site, "name" | "contact_url" | "contact_label" | "demo_enabled" | "prices">;

export function Website() {
  const { data, error } = useLoad<Form>("/api/site");
  return (
    <>
      <PageTitle title="Website">Changes show on the public site straight away.</PageTitle>
      {error != null && <Notice tone="bad">{(error as Error).message}</Notice>}
      {data && <SiteForm start={data} />}
    </>
  );
}

function SiteForm({ start }: { start: Form }) {
  const [form, setForm] = useState(start);
  const [saved, setSaved] = useState(start);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();
  const set = (p: Partial<Form>) => setForm({ ...form, ...p });
  const save = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const next = await api<Form>("/api/site", { json: form });
      setForm(next);
      setSaved(next);
      toast("Website saved");
    } catch (err) {
      setError((err as Error).message);
    }
    setBusy(false);
  };
  return (
    <form onSubmit={save} className="max-w-2xl space-y-4">
      {!saved.contact_url && <Notice>Add a contact link. Until then, the "Get access" buttons only lead to the sign-in page.</Notice>}
      <Card className="space-y-5">
        <div><Label htmlFor="n">Product name</Label><input id="n" required maxLength={40} value={form.name} onChange={(e) => set({ name: e.target.value })} className={inputClass} /></div>
        <div><Label htmlFor="cu" hint="Telegram, Messenger, mailto: or tel:">Contact link</Label><input id="cu" maxLength={300} value={form.contact_url} onChange={(e) => set({ contact_url: e.target.value.trim() })} className={inputClass} placeholder="https://t.me/yourname" /></div>
        <div><Label htmlFor="cl">Contact link text</Label><input id="cl" maxLength={40} value={form.contact_label} onChange={(e) => set({ contact_label: e.target.value })} className={inputClass} placeholder="Chat on Telegram" /></div>
      </Card>
      <Card>
        <h2 className="text-lg">Prices</h2>
        <p className="mb-4 text-sm">Write them as customers should see them, such as "$9 / month". Empty shows "Ask for price".</p>
        <div className="grid gap-4 sm:grid-cols-3">
          {(["starter", "creator", "business"] as const).map((p) => (
            <div key={p}><Label htmlFor={p}>{p[0].toUpperCase() + p.slice(1)}</Label><input id={p} maxLength={30} value={form.prices[p]} onChange={(e) => set({ prices: { ...form.prices, [p]: e.target.value } })} className={inputClass} /></div>
          ))}
        </div>
      </Card>
      <Card className="flex items-center justify-between gap-5">
        <div><h2 className="text-lg">Free demo on the home page</h2><p className="text-sm">Visitors can try 5 short recordings an hour each, 60 an hour in total. It uses your computer's or server's power.</p></div>
        <Toggle label="Free demo on the home page" checked={form.demo_enabled} onChange={(v) => set({ demo_enabled: v })} />
      </Card>
      {error && <Notice tone="bad">{error}</Notice>}
      <Button type="submit" busy={busy} disabled={JSON.stringify(form) === JSON.stringify(saved)}>Save website</Button>
    </form>
  );
}
