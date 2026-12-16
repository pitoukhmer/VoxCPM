import { AudioLines } from "lucide-react";
import { useState } from "react";
import { errorText, useJob } from "../lib/api";
import { usePrefs } from "../lib/prefs";
import { Button, cx, Notice } from "../lib/ui";
import { Humming, Player, Voiceprint } from "../lib/voice";
import { useData } from "../lib/data";

const DEMO_VOICES = ["warm-woman", "deep-man", "calm-woman", "young-man", "young-girl"];

export function Demo() {
  const { t, lang } = usePrefs();
  const { site, catalog } = useData();
  const samples = {
    en: "Welcome! Today we are opening our doors, and the first coffee is on us.",
    km: "សូមស្វាគមន៍! ថ្ងៃនេះហាងយើងបើកដំណើរការ ហើយកាហ្វេកែវដំបូងគឺឥតគិតថ្លៃ។",
  };
  const [typed, setTyped] = useState<string | null>(null);
  const [voice, setVoice] = useState("warm-woman");
  const [made, setMade] = useState<{ file: string; seconds: number } | null>(null);
  const { busy, run, error } = useJob<{ file: string; seconds: number }>("/api/demo");
  const text = typed ?? samples[lang];
  const max = site.demo_max_chars;

  const generate = async () => {
    const result = await run("/api/demo", { text, voice });
    if (result) setMade(result);
  };

  return (
    <div className="rounded-[2rem] bg-surface p-4 text-left shadow-[0_30px_80px_-40px_rgb(60_30_130/0.45)] sm:p-6">
      <label htmlFor="demo-text" className="sr-only">{t("Text to speak", "អត្ថបទដែលត្រូវអាន")}</label>
      <textarea id="demo-text" rows={3} maxLength={max} value={text} onChange={(e) => setTyped(e.target.value)}
        className="w-full resize-none bg-transparent px-2 pt-1 text-lg leading-relaxed text-ink outline-none sm:text-xl sm:leading-relaxed" />
      <p className="px-2 text-right font-mono text-xs text-muted">{text.length}/{max}</p>
      <div className="mt-3 flex flex-col gap-4 border-t pt-4 sm:flex-row sm:items-center sm:justify-between">
        <div role="group" aria-label={t("Voice", "សំឡេង")} className="flex flex-wrap gap-1">
          {catalog.voices.filter((v) => DEMO_VOICES.includes(v.id)).map((v) => (
            <button key={v.id} type="button" aria-pressed={voice === v.id} onClick={() => setVoice(v.id)}
              className={cx("flex min-h-11 items-center gap-2 rounded-full py-1 pl-1.5 pr-3.5 text-sm font-semibold transition",
                voice === v.id ? "bg-soft text-soft-ink" : "text-body hover:bg-well")}>
              <Voiceprint id={v.id} size={30} />{lang === "km" ? v.name_km : v.name}
            </button>
          ))}
        </div>
        <Button onClick={generate} disabled={busy || !text.trim()}>
          <AudioLines />{busy ? t("Making audio…", "កំពុងបង្កើត…") : t("Generate speech", "បង្កើតសំឡេង")}
        </Button>
      </div>
      <div aria-live="polite">
        {busy && (
          <div className="mt-4 flex items-center gap-3 rounded-2xl bg-well px-4 py-3 text-sm">
            <Humming />{t("This can take up to a minute.", "អាចចំណាយពេលរហូតដល់មួយនាទី។")}
          </div>
        )}
        {!busy && error != null && <div className="mt-4"><Notice tone="bad">{errorText(error, t)}</Notice></div>}
        {!busy && made && (
          <div className="rise mt-4 rounded-2xl bg-well px-4 py-3">
            <Player src={`/api/download/${made.file}`} seconds={made.seconds} label={t("Demo", "សាកល្បង")} autoPlay />
          </div>
        )}
        {site.test_mode && <p className="mt-3 px-2 text-[13px] text-muted">{t("Test mode: you will hear a tone, not a voice.", "របៀបសាកល្បង៖ អ្នកនឹងឮសំឡេងសញ្ញា មិនមែនសំឡេងមនុស្សទេ។")}</p>}
      </div>
    </div>
  );
}
