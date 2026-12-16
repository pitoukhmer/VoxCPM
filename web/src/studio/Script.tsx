import { Clapperboard, Save, Square, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, errorText, useJob, useLoad, type HistoryItem, type Project } from "../lib/api";
import { usePrefs } from "../lib/prefs";
import { Button, Card, inputClass, Label, Modal, Notice, PageTitle, Select, useToast } from "../lib/ui";
import { Downloads, Humming, Player } from "../lib/voice";
import { useData } from "../lib/data";
import { QualityPick, type Quality } from "./Speech";
import { VoicePicker } from "./VoicePicker";

type Saved = { script: string; cast: Record<string, string>; theme: string; title: string };
const DRAFT = "koda-voice-script";
const EXAMPLE = `# ឈុតទី ១: នៅផ្ទះ
[ដារ៉ា] ម៉ែ! ខ្ញុំឃើញផ្កាយមួយធ្លាក់ចុះមក។
[ម្ដាយ] អញ្ចឹងកូនត្រូវបន់ឆាប់ៗ មុនវាបាត់។
[ដារ៉ា] ខ្ញុំបន់រួចហើយ ប៉ុន្តែប្រាប់ម៉ែមិនបានទេ។`;

function loadDraft(): Saved {
  try {
    return { script: "", cast: {}, theme: "default", title: "", ...JSON.parse(localStorage.getItem(DRAFT) || "{}") };
  } catch {
    return { script: "", cast: {}, theme: "default", title: "" };
  }
}

export function Script() {
  const { t } = usePrefs();
  const { catalog } = useData();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const [{ script, cast, theme, title }, setWork] = useState(loadDraft);
  const patch = (p: Partial<Saved>) => setWork((w) => ({ ...w, ...p }));
  const [quality, setQuality] = useState<Quality>("balanced");
  const [found, setFound] = useState<{ characters: { name: string; lines: number }[]; lines: number }>({ characters: [], lines: 0 });
  const [parseError, setParseError] = useState<unknown>(null);
  const [saving, setSaving] = useState(false);
  const projects = useLoad<{ projects: Project[] }>("/api/studio/projects");
  const project = projects.data?.projects.find((p) => p.id === params.get("project"));
  const { job, busy, run, error, cancel } = useJob<HistoryItem>("/api/studio/jobs", "koda-script-job");
  const result = job?.status === "completed" ? job.result : null;

  useEffect(() => localStorage.setItem(DRAFT, JSON.stringify({ script, cast, theme, title })), [script, cast, theme, title]);

  useEffect(() => {
    let live = true;
    const timer = setTimeout(async () => {
      try {
        const r = await api("/api/studio/script/parse", { json: { script, theme } });
        if (live) { setFound(r); setParseError(null); }
      } catch (e) {
        if (live) setParseError(e);
      }
    }, 400);
    return () => { live = false; clearTimeout(timer); };
  }, [script, theme]);

  // Opening a project brings its cast; opening a saved script from the Projects page brings its text too.
  const opened = useRef("");
  const draft = params.get("draft");
  useEffect(() => {
    if (!project || opened.current === `${project.id}/${draft}`) return;
    opened.current = `${project.id}/${draft}`;
    patch({ cast: { ...cast, ...project.cast }, theme: project.theme });
    if (draft) {
      api<{ content: string }>(`/api/studio/projects/${project.id}/drafts/${encodeURIComponent(draft)}`)
        .then((d) => patch({ script: d.content, title: draft }))
        .catch((e) => toast(errorText(e, t), "bad"));
    }
  }, [project, draft]); // eslint-disable-line react-hooks/exhaustive-deps

  const themes: Record<string, string> = {
    default: t("Natural", "ធម្មជាតិ"), drama: t("Drama (longer pauses)", "រឿងភាគ (ឈប់យូរ)"), action: t("Action (short pauses)", "សកម្មភាព (ឈប់ខ្លី)"),
    commercial: t("Advert", "ពាណិជ្ជកម្ម"), children: t("Children's story", "រឿងកុមារ"),
  };
  const missing = found.characters.filter((c) => !cast[c.name]);
  const generate = () => {
    const used = Object.fromEntries(found.characters.map((c) => [c.name, cast[c.name]]));
    if (project) void api(`/api/studio/projects/${project.id}`, { method: "PATCH", json: { cast: { ...project.cast, ...used }, theme } }).catch(() => undefined);
    void run("/api/studio/script", { script, theme, title, quality, cast: used });
  };

  return (
    <>
      <PageTitle title={t("Script studio", "ស្ទូឌីយោរឿង")} action={
        <Button variant="plain" onClick={() => setSaving(true)} disabled={!script.trim()}><Save />{t("Save script", "រក្សាទុករឿង")}</Button>
      }>
        {t("Start each line with the character's name in brackets, like [Dara]. Lines without a name go to the narrator.", "ចាប់ផ្ដើមបន្ទាត់នីមួយៗដោយឈ្មោះតួអង្គក្នុងតង្កៀប ដូចជា [ដារ៉ា]។ បន្ទាត់គ្មានឈ្មោះនឹងអានដោយអ្នកនិទាន។")}
      </PageTitle>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_21rem]">
        <div className="flex min-w-0 flex-col gap-4">
          <section className="rounded-3xl bg-surface focus-within:ring-2 focus-within:ring-brand/40">
            <label htmlFor="script" className="sr-only">{t("Script", "អត្ថបទរឿង")}</label>
            <textarea id="script" rows={16} value={script} onChange={(e) => patch({ script: e.target.value })} placeholder={EXAMPLE}
              className="min-h-72 w-full resize-y max-sm:h-80 bg-transparent p-5 text-[16px] leading-loose text-ink outline-none placeholder:text-muted/80 sm:p-7" />
            <div className="flex items-center justify-between px-5 pb-4">
              {script.trim()
                ? <Button variant="ghost" size="sm" onClick={() => patch({ script: "" })}><Trash2 />{t("Clear", "លុប")}</Button>
                : <Button variant="soft" size="sm" onClick={() => patch({ script: EXAMPLE, cast: { ...cast, "ដារ៉ា": "gentle-man", "ម្ដាយ": "warm-woman" } })}>{t("Use the example", "ប្រើឧទាហរណ៍")}</Button>}
              <span className="text-[13px] text-muted">{t(`${found.lines} ${found.lines === 1 ? "line" : "lines"}`, `${found.lines} បន្ទាត់`)}</span>
            </div>
          </section>
          <div aria-live="polite">
            {busy && (
              <Card>
                <div className="flex items-center gap-4"><Humming />
                  <p className="flex-1 text-[15px]">
                    {job?.status === "queued" && job.ahead > 0 ? t(`Waiting. ${job.ahead} ahead of you.`, `កំពុងរង់ចាំ។ មាន ${job.ahead} នៅមុខអ្នក។`)
                      : t(`Line ${Math.min((job?.done ?? 0) + 1, job?.total ?? 1)} of ${job?.total ?? found.lines}`, `បន្ទាត់ទី ${Math.min((job?.done ?? 0) + 1, job?.total ?? 1)} ក្នុងចំណោម ${job?.total ?? found.lines}`)}
                    {job?.note ? `: ${job.note}` : ""}
                  </p>
                </div>
                <progress className="sr-only" value={job?.done ?? 0} max={job?.total ?? 1} />
                <div aria-hidden className="mt-4 h-2 overflow-hidden rounded-full bg-well"><div className="h-full rounded-full bg-brand transition-all" style={{ width: `${((job?.done ?? 0) / (job?.total || 1)) * 100}%` }} /></div>
              </Card>
            )}
            {!busy && error != null && <Notice tone="bad">{errorText(error, t)}</Notice>}
            {!busy && result && <Card className="rise space-y-4"><Player src={`/api/studio/audio/${result.id}`} seconds={result.seconds} label={result.title} autoPlay /><Downloads item={result} /></Card>}
          </div>
        </div>

        <Card className="h-fit space-y-5">
          <div>
            <Label htmlFor="project">{t("Project", "គម្រោង")}</Label>
            <Select id="project" value={project?.id ?? ""} onChange={(e) => setParams(e.target.value ? { project: e.target.value } : {})}>
              <option value="">{t("No project", "គ្មានគម្រោង")}</option>
              {projects.data?.projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Select>
          </div>
          <div>
            <Label>{t("Cast", "តួអង្គ")}</Label>
            {parseError != null ? <Notice tone="bad">{errorText(parseError, t)}</Notice>
              : !found.characters.length ? <p className="text-sm">{t("Characters appear here as you write.", "តួអង្គនឹងបង្ហាញនៅទីនេះពេលអ្នកសរសេរ។")}</p>
              : <ul className="max-h-[26rem] space-y-3 overflow-y-auto">
                  {found.characters.map((c) => (
                    <li key={c.name}>
                      <p className="mb-1 flex justify-between text-[13px]"><b className="font-semibold text-ink">{c.name}</b><span className="text-muted">{t(`${c.lines} ${c.lines === 1 ? "line" : "lines"}`, `${c.lines} បន្ទាត់`)}</span></p>
                      <VoicePicker label={c.name} value={cast[c.name] ?? ""} onChange={(id) => patch({ cast: { ...cast, [c.name]: id } })} />
                    </li>
                  ))}
                </ul>}
          </div>
          <div>
            <Label htmlFor="pace">{t("Pauses", "ការឈប់សម្រាក")}</Label>
            <Select id="pace" value={theme} onChange={(e) => patch({ theme: e.target.value })}>
              {catalog.themes.map((x) => <option key={x} value={x}>{themes[x] ?? x}</option>)}
            </Select>
          </div>
          <QualityPick value={quality} onChange={setQuality} />
          {busy ? <Button variant="danger" size="lg" className="w-full" onClick={cancel}><Square />{t("Stop", "បញ្ឈប់")}</Button> : (
            <>
              <Button size="lg" className="w-full" disabled={!found.lines || missing.length > 0 || parseError != null} onClick={generate}><Clapperboard />{t("Generate script", "បង្កើតរឿង")}</Button>
              {missing.length > 0 && <p className="text-center text-[13px]">{t(`Choose a voice for ${missing.map((m) => m.name).join(", ")}.`, `ជ្រើសរើសសំឡេងសម្រាប់ ${missing.map((m) => m.name).join(", ")}។`)}</p>}
            </>
          )}
        </Card>
      </div>
      {saving && <SaveModal script={script} cast={Object.fromEntries(found.characters.filter((c) => cast[c.name]).map((c) => [c.name, cast[c.name]]))} theme={theme} title={title}
        projects={projects.data?.projects ?? []} current={project} onClose={() => setSaving(false)}
        onSaved={(pid, name) => { opened.current = `${pid}/null`; patch({ title: name }); setParams({ project: pid }); setSaving(false); void projects.reload(); toast(t("Script saved", "បានរក្សាទុករឿង")); }} />}
    </>
  );
}

function SaveModal({ script, cast, theme, title, projects, current, onClose, onSaved }: {
  script: string; cast: Record<string, string>; theme: string; title: string; projects: Project[]; current?: Project;
  onClose: () => void; onSaved: (projectId: string, name: string) => void;
}) {
  const { t } = usePrefs();
  const [pid, setPid] = useState(current?.id ?? projects[0]?.id ?? "");
  const [newName, setNewName] = useState("");
  const [name, setName] = useState(title);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const chosen = projects.find((p) => p.id === pid);
  const replaces = chosen?.drafts.includes(name.trim());

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const id = pid || (await api<Project>("/api/studio/projects", { json: { name: newName, theme } })).id;
      const saved = await api<{ name: string }>(`/api/studio/projects/${id}/drafts`, { json: { name: name.trim(), content: script } });
      await api(`/api/studio/projects/${id}`, { method: "PATCH", json: { cast: { ...chosen?.cast, ...cast }, theme } });
      onSaved(id, saved.name);
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  };
  return (
    <Modal title={t("Save script", "រក្សាទុករឿង")} onClose={onClose}>
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); void save(); }}>
        <div><Label htmlFor="sname">{t("Script name", "ឈ្មោះរឿង")}</Label>
          <input id="sname" autoFocus required maxLength={60} value={name} onChange={(e) => setName(e.target.value)} className={inputClass} /></div>
        <div><Label htmlFor="sproj">{t("Project", "គម្រោង")}</Label>
          <Select id="sproj" value={pid} onChange={(e) => setPid(e.target.value)}>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            <option value="">{t("New project", "គម្រោងថ្មី")}</option>
          </Select></div>
        {!pid && <div><Label htmlFor="pname">{t("Project name", "ឈ្មោះគម្រោង")}</Label>
          <input id="pname" required maxLength={80} value={newName} onChange={(e) => setNewName(e.target.value)} className={inputClass} /></div>}
        {replaces && <Notice>{t("This replaces the saved script with the same name.", "វានឹងជំនួសរឿងដែលមានឈ្មោះដូចគ្នា។")}</Notice>}
        {error != null && <Notice tone="bad">{errorText(error, t)}</Notice>}
        <Button type="submit" busy={busy} disabled={!name.trim() || (!pid && !newName.trim())} className="w-full">{replaces ? t("Replace script", "ជំនួសរឿង") : t("Save script", "រក្សាទុករឿង")}</Button>
      </form>
      {!projects.length && <p className="mt-4 text-[13px] text-muted"><Link to="/studio/projects" className="underline">{t("About projects", "អំពីគម្រោង")}</Link></p>}
    </Modal>
  );
}
