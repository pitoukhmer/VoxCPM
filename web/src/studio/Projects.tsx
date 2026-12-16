import { FileText, FolderOpen, Plus, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, errorText, useLoad, type Project } from "../lib/api";
import { usePrefs } from "../lib/prefs";
import { Button, buttonClass, Empty, inputClass, Label, Modal, Notice, PageTitle, useToast } from "../lib/ui";

export function Projects() {
  const { t } = usePrefs();
  const toast = useToast();
  const { data, error, reload } = useLoad<{ projects: Project[] }>("/api/studio/projects");
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<Project | null>(null);
  const remove = async () => {
    const p = removing!;
    setRemoving(null);
    try {
      await api(`/api/studio/projects/${p.id}`, { method: "DELETE" });
      await reload();
      toast(t("Project deleted", "បានលុបគម្រោង"));
    } catch (e) {
      toast(errorText(e, t), "bad");
    }
  };
  const add = <Button onClick={() => setAdding(true)}><Plus />{t("New project", "គម្រោងថ្មី")}</Button>;
  return (
    <>
      <PageTitle title={t("Projects", "គម្រោង")} action={data?.projects.length ? add : undefined}>
        {t("A project keeps scripts together and remembers which voice plays each character.", "គម្រោងរក្សាទុករឿងរួមគ្នា និងចងចាំសំឡេងរបស់តួអង្គម្នាក់ៗ។")}
      </PageTitle>
      {error != null && <Notice tone="bad">{errorText(error, t)}</Notice>}
      {data && !data.projects.length && <Empty icon={<FolderOpen />} title={t("Start your first project", "ចាប់ផ្ដើមគម្រោងដំបូង")} action={add}>{t("One for each film, book or client works well.", "មួយសម្រាប់រឿង សៀវភៅ ឬអតិថិជនម្នាក់ៗ។")}</Empty>}
      <div className="grid gap-3 sm:grid-cols-2">
        {data?.projects.map((p) => (
          <article key={p.id} className="flex flex-col rounded-3xl bg-surface p-5">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0"><h2 className="truncate text-lg">{p.name}</h2>
                <p className="text-[13px] text-muted">{p.description || t(`${Object.keys(p.cast).length} characters`, `តួអង្គ ${Object.keys(p.cast).length}`)}</p></div>
              <Button variant="ghost" size="icon" onClick={() => setRemoving(p)} aria-label={`${t("Delete", "លុប")} ${p.name}`}><Trash2 /></Button>
            </div>
            <ul className="my-4 space-y-1">
              {p.drafts.map((d) => (
                <li key={d}><Link to={`/studio/script?project=${p.id}&draft=${encodeURIComponent(d)}`} className="flex min-h-11 items-center gap-2.5 rounded-xl px-2 text-[15px] font-semibold text-ink transition hover:bg-well">
                  <FileText aria-hidden className="size-4 shrink-0 text-muted" /><span className="truncate">{d.replace(/_/g, " ")}</span></Link></li>
              ))}
              {!p.drafts.length && <li className="px-2 text-sm">{t("No saved scripts yet.", "មិនទាន់មានរឿងទេ។")}</li>}
            </ul>
            <Link to={`/studio/script?project=${p.id}`} className={buttonClass("soft", "sm", "mt-auto self-start")}>{t("Open in script studio", "បើកក្នុងស្ទូឌីយោរឿង")}</Link>
          </article>
        ))}
      </div>
      {adding && <AddProject onClose={() => setAdding(false)} onDone={async () => { await reload(); setAdding(false); }} />}
      {removing && (
        <Modal title={t(`Delete ${removing.name}?`, `លុប ${removing.name}?`)} onClose={() => setRemoving(null)}>
          <p>{t(`Its ${removing.drafts.length} saved scripts are removed for good. Your voices are not affected.`, `រឿងដែលបានរក្សាទុកចំនួន ${removing.drafts.length} នឹងត្រូវលុបជារៀងរហូត។ សំឡេងរបស់អ្នកមិនប៉ះពាល់ទេ។`)}</p>
          <div className="mt-6 flex justify-end gap-2"><Button variant="ghost" onClick={() => setRemoving(null)}>{t("Keep project", "រក្សាទុក")}</Button><Button variant="danger" onClick={remove}>{t("Delete project", "លុបគម្រោង")}</Button></div>
        </Modal>
      )}
    </>
  );
}

function AddProject({ onClose, onDone }: { onClose: () => void; onDone: () => Promise<void> }) {
  const { t } = usePrefs();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const save = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api("/api/studio/projects", { json: { name, description } });
      await onDone();
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  };
  return (
    <Modal title={t("New project", "គម្រោងថ្មី")} onClose={onClose}>
      <form onSubmit={save} className="space-y-4">
        <div><Label htmlFor="np">{t("Name", "ឈ្មោះ")}</Label><input id="np" autoFocus required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} className={inputClass} /></div>
        <div><Label htmlFor="nd" hint={t("Optional", "មិនចាំបាច់")}>{t("Note", "កំណត់ចំណាំ")}</Label><input id="nd" maxLength={300} value={description} onChange={(e) => setDescription(e.target.value)} className={inputClass} /></div>
        {error != null && <Notice tone="bad">{errorText(error, t)}</Notice>}
        <Button type="submit" busy={busy} disabled={!name.trim()} className="w-full">{t("Create project", "បង្កើតគម្រោង")}</Button>
      </form>
    </Modal>
  );
}
