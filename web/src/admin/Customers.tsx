import { KeyRound, Plus, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { api, useLoad } from "../lib/api";
import { Button, CopyButton, Empty, inputClass, Label, Modal, Notice, PageTitle, Segmented, Select, Toggle, useToast } from "../lib/ui";

type Totals = { generations: number; characters: number; seconds: number };
export type Key = {
  id: string; name: string; key: string; masked_key: string; created_at: string; last_used_at: string | null;
  is_active: boolean; role: "customer" | "admin"; usage?: { month: Totals; total: Totals };
};

export function Customers() {
  const { data, error, reload } = useLoad<{ keys: Key[] }>("/api/keys");
  const toast = useToast();
  const [adding, setAdding] = useState(false);
  const [shown, setShown] = useState<{ name: string; key: string } | null>(null);
  const [removing, setRemoving] = useState<Key | null>(null);
  const attempt = async (work: () => Promise<unknown>, done?: string) => {
    try {
      await work();
      if (done) toast(done);
    } catch (e) {
      toast((e as Error).message, "bad");
    }
    await reload();
  };
  const add = <Button onClick={() => setAdding(true)}><Plus />Add customer</Button>;

  return (
    <>
      <PageTitle title="Customers" action={data?.keys.length ? add : undefined}>Each customer signs in with their own access key. Usage is for this month.</PageTitle>
      {error != null && <Notice tone="bad">{(error as Error).message}</Notice>}
      {data && !data.keys.length && <Empty icon={<KeyRound />} title="Add your first customer" action={add}>Until a key exists, anyone who can open the studio can use it.</Empty>}
      {!!data?.keys.length && (
        <div className="relative overflow-x-auto rounded-3xl bg-surface p-2">
          <table className="w-full min-w-[54rem] text-left text-[15px]">
            <thead className="text-[13px] text-muted"><tr>
              {["Name", "Access key", "Role", "Minutes", "Characters", "Last used", "On", ""].map((h, i) => <th key={i} className={`px-3 py-3 font-semibold ${i === 3 || i === 4 ? "text-right" : ""}`}>{h || <span className="sr-only">Delete</span>}</th>)}
            </tr></thead>
            <tbody className="divide-y">
              {data.keys.map((k) => (
                <tr key={k.id} className={k.is_active ? "" : "text-muted"}>
                  <td className="max-w-56 truncate px-3 py-3 font-semibold text-ink">{k.name}</td>
                  <td className="px-3 py-3"><Button variant="ghost" size="sm" className="font-mono" aria-label={`Show key for ${k.name}`} onClick={() => attempt(async () => setShown(await api(`/api/keys/${k.id}/reveal`)))}>{k.masked_key.replace("vox_live_", "")}</Button></td>
                  <td className="px-3 py-3"><Select aria-label={`Role for ${k.name}`} value={k.role} className="w-32" onChange={(e) => attempt(() => api(`/api/keys/${k.id}/role`, { json: { role: e.target.value } }), "Role changed")}><option value="customer">Customer</option><option value="admin">Admin</option></Select></td>
                  <td className="px-3 py-3 text-right font-mono tabular-nums">{((k.usage?.month.seconds ?? 0) / 60).toFixed(1)}</td>
                  <td className="px-3 py-3 text-right font-mono tabular-nums">{(k.usage?.month.characters ?? 0).toLocaleString()}</td>
                  <td className="whitespace-nowrap px-3 py-3 text-sm">{k.last_used_at?.slice(0, 16) ?? "Never"}</td>
                  <td className="px-3 py-3"><Toggle checked={k.is_active} label={`Access for ${k.name}`} onChange={() => attempt(() => api(`/api/keys/${k.id}/toggle`, { method: "POST" }), k.is_active ? `${k.name} can no longer sign in` : `${k.name} can sign in again`)} /></td>
                  <td className="px-3 py-3"><Button variant="ghost" size="icon" aria-label={`Delete ${k.name}`} onClick={() => setRemoving(k)}><Trash2 /></Button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="mt-4 text-sm text-muted">Customers see their own work and shared voices. Admins see every voice and project, and can manage keys.</p>
      {adding && <AddCustomer onClose={() => setAdding(false)} onDone={async (k) => { setAdding(false); setShown(k); await reload(); }} />}
      {shown && (
        <Modal title={`Access key for ${shown.name}`} onClose={() => setShown(null)}>
          <p>Send this privately. Anyone who has it can open this customer's studio.</p>
          <div className="mt-4 flex items-center gap-2 rounded-2xl bg-well p-3"><code className="min-w-0 flex-1 break-all font-mono text-sm text-ink">{shown.key}</code><CopyButton text={shown.key} /></div>
        </Modal>
      )}
      {removing && (
        <Modal title={`Delete ${removing.name}?`} onClose={() => setRemoving(null)}>
          <p>Their access key stops working for good, and their private voices and projects can no longer be opened by them. To pause someone, switch them off instead.</p>
          <div className="mt-6 flex justify-end gap-2"><Button variant="ghost" onClick={() => setRemoving(null)}>Keep customer</Button>
            <Button variant="danger" onClick={() => { const k = removing; setRemoving(null); void attempt(() => api(`/api/keys/${k.id}`, { method: "DELETE" }), "Customer deleted"); }}>Delete customer</Button></div>
        </Modal>
      )}
    </>
  );
}

function AddCustomer({ onClose, onDone }: { onClose: () => void; onDone: (k: { name: string; key: string }) => void }) {
  const [name, setName] = useState("");
  const [role, setRole] = useState<"customer" | "admin">("customer");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const save = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      onDone((await api<{ key: Key }>("/api/keys", { json: { name, role } })).key);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  };
  return (
    <Modal title="Add customer" onClose={onClose}>
      <form onSubmit={save} className="space-y-5">
        <div><Label htmlFor="cname">Name</Label><input id="cname" autoFocus required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} className={inputClass} placeholder="Shop or person" /></div>
        <Segmented label="Role" value={role} onChange={setRole} options={[{ id: "customer", label: "Customer" }, { id: "admin", label: "Admin (you or staff)" }]} />
        {error && <Notice tone="bad">{error}</Notice>}
        <Button type="submit" busy={busy} disabled={!name.trim()} className="w-full">Create access key</Button>
      </form>
    </Modal>
  );
}
