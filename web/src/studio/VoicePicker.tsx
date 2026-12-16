import { Check, ChevronsUpDown, Search } from "lucide-react";
import { useState } from "react";
import { usePrefs } from "../lib/prefs";
import { cx, inputClass, Modal, Segmented } from "../lib/ui";
import { Voiceprint } from "../lib/voice";
import { useData } from "../lib/data";
import { useStudio } from "./Studio";

export type VoiceInfo = { id: string; name: string; note: string; mine: boolean };

/** Ready-made and saved voices in one list, named in the current language. */
export function useVoices(): VoiceInfo[] {
  const { t, lang } = usePrefs();
  const { catalog } = useData();
  const { voices } = useStudio();
  const gender = { female: t("Woman", "ស្រី"), male: t("Man", "ប្រុស"), child: t("Child", "ក្មេង") };
  return [
    ...catalog.voices.map((v) => ({
      id: v.id, name: lang === "km" ? v.name_km : v.name, mine: false,
      note: `${gender[v.gender]} · ${lang === "km" ? v.use_km : v.use}`,
    })),
    ...voices.map((v) => ({ id: v.id, name: v.name, mine: true, note: v.description || v.instruction || (v.cloned ? t("From a recording", "ពីសំឡេងថត") : "") })),
  ];
}

export function VoicePicker({ value, onChange, label }: { value: string; onChange: (id: string) => void; label: string }) {
  const { t } = usePrefs();
  const all = useVoices();
  const [open, setOpen] = useState(false);
  const current = all.find((v) => v.id === value);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} aria-label={`${label}: ${current?.name ?? t("not chosen", "មិនទាន់ជ្រើស")}`}
        className="flex min-h-14 w-full items-center gap-3 rounded-2xl border bg-surface px-3 py-2 text-left transition hover:border-brand">
        {current ? <Voiceprint id={current.id} size={38} /> : <span className="size-[38px] rounded-xl border-2 border-dashed" />}
        <span className="min-w-0 flex-1">
          <span className={cx("block truncate font-semibold", current ? "text-ink" : "text-muted")}>{current?.name ?? t("Choose a voice", "ជ្រើសរើសសំឡេង")}</span>
          {current?.note && <span className="block truncate text-[13px] text-muted">{current.note}</span>}
        </span>
        <ChevronsUpDown aria-hidden className="size-4 shrink-0 text-muted" />
      </button>
      {open && <PickerModal all={all} value={value} onClose={() => setOpen(false)} onPick={(id) => { onChange(id); setOpen(false); }} />}
    </>
  );
}

function PickerModal({ all, value, onPick, onClose }: { all: VoiceInfo[]; value: string; onPick: (id: string) => void; onClose: () => void }) {
  const { t } = usePrefs();
  const [group, setGroup] = useState<"ready" | "saved">(all.find((v) => v.id === value)?.mine ? "saved" : "ready");
  const [find, setFind] = useState("");
  const word = find.trim().toLowerCase();
  const shown = all.filter((v) => (word ? `${v.name} ${v.note}`.toLowerCase().includes(word) : v.mine === (group === "saved")));
  return (
    <Modal title={t("Choose a voice", "ជ្រើសរើសសំឡេង")} onClose={onClose} wide>
      <div className="flex flex-col gap-3 sm:flex-row">
        <div className="relative flex-1">
          <Search aria-hidden className="absolute left-3.5 top-3.5 size-4 text-muted" />
          <input value={find} onChange={(e) => setFind(e.target.value)} aria-label={t("Search voices", "ស្វែងរកសំឡេង")} placeholder={t("Search voices", "ស្វែងរកសំឡេង")} className={`${inputClass} pl-10`} />
        </div>
        <Segmented label={t("Show", "បង្ហាញ")} value={group} onChange={(g) => { setGroup(g); setFind(""); }}
          options={[{ id: "ready", label: t("Ready-made", "រួចរាល់") }, { id: "saved", label: t("Saved", "បានរក្សាទុក") }]} />
      </div>
      <div className="mt-4 grid min-h-64 content-start gap-1 sm:grid-cols-2">
        {shown.map((v) => (
          <button key={v.id} type="button" onClick={() => onPick(v.id)} aria-pressed={v.id === value}
            className={cx("flex items-center gap-3 rounded-2xl p-2.5 text-left transition", v.id === value ? "bg-soft" : "hover:bg-well")}>
            <Voiceprint id={v.id} size={42} />
            <span className="min-w-0 flex-1">
              <span className="block truncate font-semibold text-ink">{v.name}</span>
              <span className="block truncate text-[13px] text-muted">{v.note}</span>
            </span>
            {v.id === value && <Check aria-hidden className="size-5 shrink-0 text-brand" />}
          </button>
        ))}
        {!shown.length && <p className="py-10 text-center text-sm sm:col-span-2">{word ? t("No voice matches that search.", "រកមិនឃើញសំឡេងទេ។") : t("You have not saved a voice yet. Add one on the Voices page.", "អ្នកមិនទាន់រក្សាទុកសំឡេងទេ។ សូមបន្ថែមនៅទំព័រអ្នកនិយាយ។")}</p>}
      </div>
    </Modal>
  );
}
