import { AudioLines, Languages, Square } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, errorText, useJob, type HistoryItem } from "../lib/api";
import { usePrefs } from "../lib/prefs";
import { Button, Card, cx, inputClass, Label, Notice, PageTitle, Segmented, Select, useToast } from "../lib/ui";
import { Downloads, Humming, Player } from "../lib/voice";
import { useData } from "../lib/data";
import { VoicePicker } from "./VoicePicker";

const DRAFT = "koda-voice-text";
export type Quality = "fast" | "balanced" | "best";

export function QualityPick({ value, onChange }: { value: Quality; onChange: (q: Quality) => void }) {
  const { t } = usePrefs();
  return (
    <div>
      <Label hint={t("Better takes longer", "កាន់តែល្អ កាន់តែយូរ")}>{t("Quality", "គុណភាព")}</Label>
      <Segmented label={t("Quality", "គុណភាព")} value={value} onChange={onChange}
        options={[{ id: "fast", label: t("Fast", "លឿន") }, { id: "balanced", label: t("Standard", "ស្តង់ដារ") }, { id: "best", label: t("Best", "ល្អបំផុត") }]} />
    </div>
  );
}

export function Speech() {
  const { t, lang } = usePrefs();
  const { site, catalog } = useData();
  const toast = useToast();
  const [params] = useSearchParams();
  const [text, setText] = useState(() => localStorage.getItem(DRAFT) ?? "");
  const [voice, setVoice] = useState(params.get("voice") ?? "warm-woman");
  const [style, setStyle] = useState("neutral");
  const [note, setNote] = useState("");
  const [quality, setQuality] = useState<Quality>("balanced");
  const [target, setTarget] = useState("km");
  const [translating, setTranslating] = useState(false);
  const { job, busy, run, error, cancel } = useJob<HistoryItem>("/api/studio/jobs", "koda-speech-job");
  const result = job?.status === "completed" ? job.result : null;
  const max = site.max_text_length;
  const over = text.length > max;

  useEffect(() => localStorage.setItem(DRAFT, text), [text]);

  const translate = async () => {
    setTranslating(true);
    try {
      setText((await api<{ text: string }>("/api/studio/translate", { json: { text, target } })).text);
    } catch (e) {
      toast(errorText(e, t), "bad");
    } finally {
      setTranslating(false);
    }
  };

  return (
    <>
      <PageTitle title={t("Make speech", "បង្កើតសំឡេង")} />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="flex min-w-0 flex-col gap-4">
          <section className="flex flex-col rounded-3xl bg-surface focus-within:ring-2 focus-within:ring-brand/40">
            <label htmlFor="speech-text" className="sr-only">{t("Text to speak", "អត្ថបទដែលត្រូវអាន")}</label>
            <textarea id="speech-text" value={text} onChange={(e) => setText(e.target.value)} rows={10}
              placeholder={t("Write or paste what you want to hear.", "សរសេរ ឬបិទភ្ជាប់អត្ថបទដែលអ្នកចង់ស្ដាប់។")}
              className="min-h-52 w-full resize-y max-sm:h-56 bg-transparent px-5 pt-5 text-lg leading-relaxed text-ink outline-none placeholder:text-muted sm:px-7 sm:pt-6" />
            <div className="flex flex-wrap items-center justify-between gap-3 px-4 pb-4 sm:px-5">
              <div className="flex items-center gap-2">
                <Select aria-label={t("Translate to", "បកប្រែទៅ")} value={target} onChange={(e) => setTarget(e.target.value)} className="w-36">
                  {catalog.languages.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
                </Select>
                <Button variant="ghost" busy={translating} disabled={!text.trim() || over} onClick={translate}
                  title={t("Uses Google Translate", "ប្រើ Google Translate")}>
                  {!translating && <Languages />}{t("Translate", "បកប្រែ")}
                </Button>
              </div>
              <span className={cx("font-mono text-xs tabular-nums", over ? "font-bold text-bad" : "text-muted")}>{text.length.toLocaleString()} / {max.toLocaleString()}</span>
            </div>
          </section>

          <div aria-live="polite">
            {busy && (
              <Card className="flex items-center gap-4">
                <Humming />
                <p className="flex-1 text-[15px]">{job?.status === "queued" && job.ahead > 0
                  ? t(`Waiting. ${job.ahead} ahead of you.`, `កំពុងរង់ចាំ។ មាន ${job.ahead} នៅមុខអ្នក។`)
                  : t("Making your audio. You can leave this page; it will be in History.", "កំពុងបង្កើតសំឡេង។ អ្នកអាចចាកចេញពីទំព័រនេះ សំឡេងនឹងនៅក្នុងប្រវត្តិ។")}</p>
              </Card>
            )}
            {!busy && error != null && <Notice tone="bad">{errorText(error, t)}</Notice>}
            {!busy && result && (
              <Card className="rise space-y-4">
                <Player src={`/api/studio/audio/${result.id}`} seconds={result.seconds} label={result.title} autoPlay />
                <Downloads item={result} />
              </Card>
            )}
          </div>
        </div>

        <Card className="h-fit space-y-5">
          <div><Label>{t("Voice", "សំឡេង")}</Label><VoicePicker label={t("Voice", "សំឡេង")} value={voice} onChange={setVoice} /></div>
          <div>
            <Label htmlFor="style">{t("Style", "របៀបនិយាយ")}</Label>
            <Select id="style" value={style} onChange={(e) => setStyle(e.target.value)}>
              {catalog.styles.map((s) => <option key={s.id} value={s.id}>{lang === "km" ? s.name_km : s.name}</option>)}
            </Select>
          </div>
          <div>
            <Label htmlFor="note" hint={t("Optional, in English", "មិនចាំបាច់ ជាភាសាអង់គ្លេស")}>{t("Direction", "ការណែនាំ")}</Label>
            <input id="note" value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} className={inputClass} placeholder="slightly tired, smiling" />
          </div>
          <QualityPick value={quality} onChange={setQuality} />
          {busy
            ? <Button variant="danger" size="lg" className="w-full" onClick={cancel}><Square />{t("Stop", "បញ្ឈប់")}</Button>
            : <Button size="lg" className="w-full" disabled={!text.trim() || over} onClick={() => run("/api/studio/speech", { text, voice, style, instruction: note, quality })}>
                <AudioLines />{t("Generate speech", "បង្កើតសំឡេង")}
              </Button>}
        </Card>
      </div>
    </>
  );
}
