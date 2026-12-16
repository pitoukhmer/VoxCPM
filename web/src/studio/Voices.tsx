import { AudioLines, Pencil, Plus, Trash2, Upload } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api, errorText, type SavedVoice } from "../lib/api";
import { usePrefs } from "../lib/prefs";
import { Badge, Button, cx, inputClass, Label, Modal, Notice, PageTitle, Segmented, useToast } from "../lib/ui";
import { Player, Voiceprint } from "../lib/voice";
import { useStudio } from "./Studio";
import { useVoices } from "./VoicePicker";

export function Voices() {
  const { t } = usePrefs();
  const { voices, reloadVoices } = useStudio();
  const ready = useVoices().filter((v) => !v.mine);
  const toast = useToast();
  const go = useNavigate();
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<SavedVoice | null>(null);
  const [removing, setRemoving] = useState<SavedVoice | null>(null);
  const use = (id: string) => go(`/studio?voice=${encodeURIComponent(id)}`);

  const remove = async () => {
    const v = removing!;
    setRemoving(null);
    try {
      await api(`/api/profiles/${v.id}`, { method: "DELETE" });
      await reloadVoices();
      toast(t("Voice deleted", "បានលុបសំឡេង"));
    } catch (e) {
      toast(errorText(e, t), "bad");
    }
  };

  return (
    <>
      <PageTitle title={t("Voices", "អ្នកនិយាយ")} action={<Button onClick={() => setAdding(true)}><Plus />{t("Add a voice", "បន្ថែមសំឡេង")}</Button>} />
      <h2 className="mb-3 text-lg">{t("Saved voices", "សំឡេងដែលបានរក្សាទុក")}</h2>
      {voices.length ? (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {voices.map((v) => (
            <article key={v.id} className="flex flex-col gap-4 rounded-3xl bg-surface p-4">
              <div className="flex items-start gap-3">
                <Voiceprint id={v.id} size={46} />
                <div className="min-w-0 flex-1">
                  <h3 className="truncate text-base">{v.name}</h3>
                  <p className="line-clamp-2 text-[13px] text-muted">{v.description || v.instruction || t("From a recording", "ពីសំឡេងថត")}</p>
                </div>
                {!v.editable && <Badge>{t("Shared", "រួមគ្នា")}</Badge>}
              </div>
              {v.cloned && <Player src={`/api/profiles/${v.id}/audio`} seconds={0} label={v.name} />}
              <div className="mt-auto flex items-center gap-1">
                <Button variant="soft" size="sm" onClick={() => use(v.id)}><AudioLines />{t("Use voice", "ប្រើសំឡេង")}</Button>
                {v.editable && <>
                  <Button variant="ghost" size="icon" className="ml-auto" onClick={() => setEditing(v)} aria-label={`${t("Edit", "កែ")} ${v.name}`}><Pencil /></Button>
                  <Button variant="ghost" size="icon" onClick={() => setRemoving(v)} aria-label={`${t("Delete", "លុប")} ${v.name}`}><Trash2 /></Button>
                </>}
              </div>
            </article>
          ))}
        </div>
      ) : <p className="rounded-3xl bg-surface p-6 text-[15px]">{t("None yet. Add a voice from a recording, or describe one in words.", "មិនទាន់មានទេ។ បន្ថែមសំឡេងពីការថត ឬពិពណ៌នាដោយពាក្យ។")}</p>}

      <h2 className="mb-3 mt-10 text-lg">{t("Ready-made voices", "សំឡេងរួចរាល់")}</h2>
      <div className="grid gap-1 rounded-3xl bg-surface p-2 sm:grid-cols-2">
        {ready.map((v) => (
          <button key={v.id} type="button" onClick={() => use(v.id)} className="flex items-center gap-3 rounded-2xl p-2.5 text-left transition hover:bg-well">
            <Voiceprint id={v.id} size={42} />
            <span className="min-w-0"><span className="block font-semibold text-ink">{v.name}</span><span className="block truncate text-[13px] text-muted">{v.note}</span></span>
          </button>
        ))}
      </div>

      {adding && <AddVoice onClose={() => setAdding(false)} onDone={async () => { await reloadVoices(); setAdding(false); toast(t("Voice saved", "បានរក្សាទុកសំឡេង")); }} />}
      {editing && <EditVoice voice={editing} onClose={() => setEditing(null)} onDone={async () => { await reloadVoices(); setEditing(null); toast(t("Voice saved", "បានរក្សាទុកសំឡេង")); }} />}
      {removing && (
        <Modal title={t(`Delete ${removing.name}?`, `លុប ${removing.name}?`)} onClose={() => setRemoving(null)}>
          <p>{t("The voice and its recording are removed for good. Audio you already made stays in History.", "សំឡេង និងការថតរបស់វានឹងត្រូវលុបជារៀងរហូត។ សំឡេងដែលបានបង្កើតរួចនៅតែមានក្នុងប្រវត្តិ។")}</p>
          <div className="mt-6 flex justify-end gap-2"><Button variant="ghost" onClick={() => setRemoving(null)}>{t("Keep voice", "រក្សាទុក")}</Button><Button variant="danger" onClick={remove}>{t("Delete voice", "លុបសំឡេង")}</Button></div>
        </Modal>
      )}
    </>
  );
}

function AddVoice({ onClose, onDone }: { onClose: () => void; onDone: () => Promise<void> }) {
  const { t } = usePrefs();
  const [from, setFrom] = useState<"recording" | "words">("recording");
  const [name, setName] = useState("");
  const [words, setWords] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const ready = name.trim() && (from === "words" ? words.trim() : file && consent);

  const save = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const form = new FormData();
    form.set("name", name.trim());
    form.set("control_instruction", words.trim());
    if (from === "recording" && file) {
      form.set("reference_audio", file);
      form.set("consent", String(consent));
    }
    try {
      await api("/api/profiles", { form });
      await onDone();
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  };

  return (
    <Modal title={t("Add a voice", "បន្ថែមសំឡេង")} onClose={onClose}>
      <form onSubmit={save} className="space-y-5">
        <Segmented label={t("Make it from", "បង្កើតពី")} value={from} onChange={setFrom}
          options={[{ id: "recording", label: t("From a recording", "ពីសំឡេងថត") }, { id: "words", label: t("From a description", "ពីការពិពណ៌នា") }]} />
        <div><Label htmlFor="vname">{t("Name", "ឈ្មោះ")}</Label><input id="vname" required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} className={inputClass} /></div>
        {from === "recording" ? (
          <>
            <label className={cx("flex cursor-pointer flex-col items-center gap-2 rounded-2xl border-2 border-dashed px-4 py-8 text-center transition hover:border-brand has-focus-visible:border-brand", file && "border-brand bg-soft")}>
              <Upload aria-hidden className="size-6 text-soft-ink" />
              <span className="break-all font-semibold text-ink">{file?.name ?? t("Choose a recording", "ជ្រើសរើសសំឡេងថត")}</span>
              <span className="text-[13px] text-muted">{t("5 to 15 seconds, one person, no music. WAV, MP3, M4A, FLAC or OGG.", "៥ ទៅ ១៥ វិនាទី មនុស្សម្នាក់ គ្មានតន្ត្រី។ WAV, MP3, M4A, FLAC ឬ OGG។")}</span>
              <input type="file" accept=".wav,.mp3,.m4a,.flac,.ogg" className="sr-only" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            </label>
            <label className="flex gap-3 text-[15px]">
              <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-1 size-5 shrink-0 accent-[var(--brand)]" />
              {t("This is my voice, or the speaker has agreed that I may use it.", "នេះជាសំឡេងរបស់ខ្ញុំ ឬម្ចាស់សំឡេងបានយល់ព្រមឱ្យខ្ញុំប្រើ។")}
            </label>
          </>
        ) : (
          <div><Label htmlFor="vwords" hint={t("In English works best", "ជាភាសាអង់គ្លេសល្អបំផុត")}>{t("What does it sound like?", "តើវាមានសំឡេងដូចម្ដេច?")}</Label>
            <textarea id="vwords" rows={3} maxLength={500} value={words} onChange={(e) => setWords(e.target.value)} className={inputClass} placeholder="A cheerful market seller in her forties, speaking quickly" /></div>
        )}
        {error != null && <Notice tone="bad">{errorText(error, t)}</Notice>}
        <Button type="submit" busy={busy} disabled={!ready} className="w-full">{t("Save voice", "រក្សាទុកសំឡេង")}</Button>
      </form>
    </Modal>
  );
}

function EditVoice({ voice, onClose, onDone }: { voice: SavedVoice; onClose: () => void; onDone: () => Promise<void> }) {
  const { t } = usePrefs();
  const [form, setForm] = useState({ name: voice.name, description: voice.description, instruction: voice.instruction });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const save = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api(`/api/studio/voices/${voice.id}`, { method: "PATCH", json: form });
      await onDone();
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  };
  return (
    <Modal title={t("Edit voice", "កែសំឡេង")} onClose={onClose}>
      <form onSubmit={save} className="space-y-4">
        <div><Label htmlFor="ename">{t("Name", "ឈ្មោះ")}</Label><input id="ename" required maxLength={80} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className={inputClass} /></div>
        <div><Label htmlFor="edesc">{t("Note", "កំណត់ចំណាំ")}</Label><input id="edesc" maxLength={300} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} className={inputClass} /></div>
        <div><Label htmlFor="einst" hint={t("In English works best", "ជាភាសាអង់គ្លេសល្អបំផុត")}>{t("How it should sound", "របៀបនិយាយ")}</Label><textarea id="einst" rows={3} maxLength={500} value={form.instruction} onChange={(e) => setForm({ ...form, instruction: e.target.value })} className={inputClass} /></div>
        {error != null && <Notice tone="bad">{errorText(error, t)}</Notice>}
        <Button type="submit" busy={busy} disabled={!form.name.trim()} className="w-full">{t("Save voice", "រក្សាទុកសំឡេង")}</Button>
      </form>
    </Modal>
  );
}
