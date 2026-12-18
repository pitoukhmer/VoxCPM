import { AudioLines, Lock, Pencil, Plus, Trash2, Upload } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api, errorText, useJob, type SavedVoice } from "../lib/api";
import { usePrefs } from "../lib/prefs";
import { Badge, Button, cx, inputClass, Label, Modal, Notice, PageTitle, Segmented, useToast } from "../lib/ui";
import { Humming, Player, Voiceprint } from "../lib/voice";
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
  const [locking, setLocking] = useState<SavedVoice | null>(null);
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
                <span className="flex shrink-0 flex-col items-end gap-1">
                  {!v.editable && <Badge>{t("Shared", "រួមគ្នា")}</Badge>}
                  {(v.locked ?? v.cloned) ? <Badge tone="ok">{t("Locked", "បានចាក់សោ")}</Badge>
                    : v.editable && <Badge>{t("Not locked", "មិនទាន់ចាក់សោ")}</Badge>}
                </span>
              </div>
              {v.editable && v.cloned && v.transcript === "" && <p className="text-[13px] text-muted">{t("Add what is said in the recording (Edit) to make every line sound more like it.", "បន្ថែមអ្វីដែលបាននិយាយក្នុងការថត (កែ) ដើម្បីឱ្យបន្ទាត់នីមួយៗស្ដាប់ទៅដូចវាជាងមុន។")}</p>}
              {!v.cloned && v.locked && <Player src={`/api/studio/voices/${v.id}/anchor/audio`} seconds={0} label={v.name} />}
              {v.editable && !v.cloned && v.instruction.trim() && (
                <Button variant={v.locked ? "ghost" : "soft"} size="sm" className="self-start" onClick={() => setLocking(v)}><Lock />{v.locked ? t("Make a new take", "បង្កើតសំឡេងសាកល្បងថ្មី") : t("Lock voice", "ចាក់សោសំឡេង")}</Button>
              )}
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
      {locking && <LockVoice voice={locking} onClose={() => setLocking(null)} onKept={async () => { await reloadVoices(); setLocking(null); toast(t("Voice locked", "បានចាក់សោសំឡេង")); }} />}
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
  const [transcript, setTranscript] = useState("");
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
      form.set("reference_text", transcript.trim());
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
              <span className="text-[13px] text-muted">{t("5 to 15 seconds, one person, no music. WAV, MP3, FLAC or OGG.", "៥ ទៅ ១៥ វិនាទី មនុស្សម្នាក់ គ្មានតន្ត្រី។ WAV, MP3, FLAC ឬ OGG។")}</span>
              <input type="file" accept=".wav,.mp3,.flac,.ogg" className="sr-only" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setTranscript(""); }} />
            </label>
            <div><Label htmlFor="vtranscript" hint={t("Optional, word for word", "មិនចាំបាច់ ពាក្យម្ដងមួយៗ")}>{t("What is said in the recording", "អ្វីដែលបាននិយាយក្នុងការថត")}</Label>
              <textarea id="vtranscript" rows={2} maxLength={2000} value={transcript} onChange={(e) => setTranscript(e.target.value)} className={inputClass} />
              <p className="mt-1 text-[13px] text-muted">{t("With the exact words, every line sounds more like the recording.", "ពេលមានពាក្យត្រឹមត្រូវ គ្រប់ឃ្លានឹងស្តាប់ទៅដូចការថតជាងមុន។")}</p></div>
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
  const [form, setForm] = useState({ name: voice.name, description: voice.description, instruction: voice.instruction, transcript: voice.transcript ?? "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const save = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      // A recorded voice takes its sound from the recording; style is chosen per line in Speech.
      const { transcript, instruction, ...rest } = form;
      await api(`/api/studio/voices/${voice.id}`, { method: "PATCH", json: voice.cloned ? { ...rest, transcript } : { ...rest, instruction } });
      await onDone();
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  };
  return (
    <Modal title={t("Edit voice", "កែសំឡេង")} onClose={onClose}>
      <form onSubmit={save} className="space-y-4">
        <div><Label htmlFor="ename">{t("Name", "ឈ្មោះ")}</Label><input id="ename" autoComplete="off" required maxLength={80} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className={inputClass} /></div>
        <div><Label htmlFor="edesc">{t("Note", "កំណត់ចំណាំ")}</Label><input id="edesc" autoComplete="off" maxLength={300} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} className={inputClass} /></div>
        {voice.cloned ? (
          <div><Label htmlFor="etrans" hint={t("Word for word", "ពាក្យម្ដងមួយៗ")}>{t("What is said in the recording", "អ្វីដែលបាននិយាយក្នុងការថត")}</Label>
            <textarea id="etrans" autoComplete="off" rows={3} maxLength={2000} value={form.transcript} onChange={(e) => setForm({ ...form, transcript: e.target.value })} className={inputClass} />
            {voice.transcript_source === "auto" && form.transcript === voice.transcript && <p className="mt-1 text-[13px] text-muted">{t("Filled in automatically. Check it against the recording: a wrong transcript makes the voice worse.", "បានបំពេញដោយស្វ័យប្រវត្តិ។ សូមផ្ទៀងផ្ទាត់ជាមួយការថត៖ អត្ថបទខុសធ្វើឱ្យសំឡេងកាន់តែអាក្រក់។")}</p>}
          </div>
        ) : (
          <div><Label htmlFor="einst" hint={t("In English works best", "ជាភាសាអង់គ្លេសល្អបំផុត")}>{t("How it should sound", "របៀបនិយាយ")}</Label><textarea id="einst" autoComplete="off" rows={3} maxLength={500} value={form.instruction} onChange={(e) => setForm({ ...form, instruction: e.target.value })} className={inputClass} />
            {voice.locked && form.instruction !== voice.instruction && <p className="mt-1 text-[13px] text-muted">{t("A new description unlocks the voice. Lock it again with a new take.", "ការពិពណ៌នាថ្មីនឹងដោះសោសំឡេង។ សូមចាក់សោវាម្ដងទៀតជាមួយសំឡេងសាកល្បងថ្មី។")}</p>}
          </div>
        )}
        {error != null && <Notice tone="bad">{errorText(error, t)}</Notice>}
        <Button type="submit" busy={busy} disabled={!form.name.trim()} className="w-full">{t("Save voice", "រក្សាទុកសំឡេង")}</Button>
      </form>
    </Modal>
  );
}

/** Listen to takes of a described voice and keep one, so every line starts from it. */
function LockVoice({ voice, onClose, onKept }: { voice: SavedVoice; onClose: () => void; onKept: () => Promise<void> }) {
  const { t } = usePrefs();
  const [language, setLanguage] = useState<"km" | "en">("km");
  const [seed, setSeed] = useState<number | null>(voice.take?.seed ?? null);
  const [keeping, setKeeping] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const { job, error: jobError, busy, run, cancel } = useJob<{ seed: number; seconds: number }>("/api/studio/jobs");

  const make = async () => {
    setError(null);
    const made = await run(`/api/studio/voices/${voice.id}/take`, { language });
    if (made) setSeed(made.seed);
  };
  const keep = async () => {
    setKeeping(true);
    setError(null);
    try {
      await api(`/api/studio/voices/${voice.id}/take/keep`, { method: "POST" });
      await onKept();
    } catch (e) {
      setError(e);
      setKeeping(false);
    }
  };

  return (
    <Modal title={t(`Lock ${voice.name}`, `ចាក់សោ ${voice.name}`)} onClose={() => { if (busy) cancel(); onClose(); }}>
      <div className="space-y-5">
        <p className="text-[15px]">{t("A voice from a description is invented again on every line, so it can drift. Make a take, listen, and keep the one you like. Every line then starts from that take.",
          "សំឡេងពីការពិពណ៌នាត្រូវបានបង្កើតឡើងវិញរាល់បន្ទាត់ ដូច្នេះវាអាចប្រែប្រួល។ សូមបង្កើតសំឡេងសាកល្បង ស្ដាប់ ហើយរក្សាទុកមួយដែលអ្នកចូលចិត្ត។ បន្ទាប់មកបន្ទាត់នីមួយៗនឹងចាប់ផ្ដើមពីសំឡេងនោះ។")}</p>
        <Segmented label={t("Language of the take", "ភាសានៃសំឡេងសាកល្បង")} value={language} onChange={(v) => { if (!busy) setLanguage(v); }}
          options={[{ id: "km", label: "ខ្មែរ" }, { id: "en", label: "English" }]} />
        {busy && <div role="status" className="flex items-center gap-3 text-sm"><Humming />{job?.status === "queued" && job.ahead ? t(`Waiting for ${job.ahead} other request(s)…`, `កំពុងរង់ចាំសំណើ ${job.ahead} ផ្សេងទៀត…`) : t("Making a take…", "កំពុងបង្កើតសំឡេងសាកល្បង…")}</div>}
        {seed != null && !busy && <Player src={`/api/studio/voices/${voice.id}/take/audio?take=${seed}`} seconds={0} label={t("Latest take", "សំឡេងសាកល្បងចុងក្រោយ")} autoPlay={job?.status === "completed"} />}
        {(jobError != null || error != null) && <Notice tone="bad">{errorText(jobError ?? error, t)}</Notice>}
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant={seed != null ? "ghost" : "primary"} busy={busy} disabled={keeping} onClick={make}>{seed != null ? t("Try another take", "សាកល្បងម្ដងទៀត") : t("Make a take", "បង្កើតសំឡេងសាកល្បង")}</Button>
          {seed != null && <Button busy={keeping} disabled={busy} onClick={keep}><Lock />{t("Keep this take", "រក្សាទុកសំឡេងនេះ")}</Button>}
        </div>
      </div>
    </Modal>
  );
}
