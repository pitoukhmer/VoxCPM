import { Download, Pause, Play } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { cx, buttonClass } from "./ui";
import { usePrefs } from "./prefs";
import type { HistoryItem } from "./api";

function hash(text: string) {
  let h = 2166136261;
  for (const c of text) h = Math.imul(h ^ c.codePointAt(0)!, 16777619);
  return h >>> 0;
}

const TINTS = ["#6B46C1", "#C2255C", "#0B7285", "#1C66C9", "#47536B", "#2B7A3D"];
// Ready-made voices get fixed tints, so neighbours in the list and the default cast never look alike.
const PRESET_TINTS: Record<string, number> = {
  "warm-woman": 1, "corporate-woman": 3, "calm-woman": 5, "anchor-woman": 0, "deep-man": 4,
  "young-man": 2, "gentle-man": 0, "anchor-man": 3, "elder-man": 5, "young-girl": 1,
};

/** Every voice gets its own small mark, drawn from its id, so it is easy to spot in a list. */
export function Voiceprint({ id, size = 40 }: { id: string; size?: number }) {
  const h = hash(id);
  return (
    <svg width={size} height={size} viewBox="0 0 40 40" aria-hidden className="shrink-0">
      <rect width="40" height="40" rx="12" fill={TINTS[PRESET_TINTS[id.replace(/^preset:/, "")] ?? h % TINTS.length]} />
      {[0, 1, 2, 3, 4].map((i) => {
        const tall = 7 + ((h >>> (i * 4 + 4)) & 15) * 1.05;
        return <rect key={i} x={8.5 + i * 5} y={20 - tall / 2} width="3" height={tall} rx="1.5" fill="#fff" />;
      })}
    </svg>
  );
}

export function Logo({ name }: { name: string }) {
  return (
    <span className="flex items-center gap-2.5 whitespace-nowrap text-[17px] font-bold tracking-tight text-ink">
      <img src="/favicon.svg" alt="" width={30} height={30} />{name}
    </span>
  );
}

export const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

const BARS = 64;

// Only one sound plays at a time across the page.
let playing: HTMLAudioElement | null = null;

async function readPeaks(src: string): Promise<number[]> {
  const buf = await (await fetch(src)).arrayBuffer();
  const ctx = new OfflineAudioContext(1, 1, 8000);
  const data = (await ctx.decodeAudioData(buf)).getChannelData(0);
  const step = Math.max(1, Math.floor(data.length / BARS));
  const peaks = Array.from({ length: BARS }, (_, i) => {
    let max = 0;
    for (let j = i * step; j < (i + 1) * step && j < data.length; j += 4) max = Math.max(max, Math.abs(data[j]));
    return max;
  });
  const top = Math.max(...peaks, 0.01);
  return peaks.map((p) => p / top);
}

export function Player({ src, seconds, label, autoPlay }: { src: string; seconds: number; label: string; autoPlay?: boolean }) {
  const { t } = usePrefs();
  const audio = useRef<HTMLAudioElement>(null);
  const [on, setOn] = useState(false);
  const [at, setAt] = useState(0);
  const [length, setLength] = useState(seconds);
  const [failed, setFailed] = useState(false);
  const [peaks, setPeaks] = useState<number[] | null>(null);
  // Long lists (History, Voices) must not download every file: only load once someone presses play.
  const [wanted, setWanted] = useState(!!autoPlay);

  useEffect(() => {
    setAt(0);
    setPeaks(null);
    setFailed(false);
    setLength(seconds);
  }, [src, seconds]);

  useEffect(() => {
    if (!wanted) return;
    let live = true;
    // Decoding a very long file only to draw it would be slow on a phone.
    if (seconds < 240) readPeaks(src).then((p) => live && setPeaks(p)).catch(() => undefined);
    return () => {
      live = false;
    };
  }, [src, seconds, wanted]);

  const toggle = () => {
    setWanted(true);
    const a = audio.current!;
    if (!a.paused) return a.pause();
    if (playing && playing !== a) playing.pause();
    playing = a;
    void a.play().catch((e) => e.name !== "AbortError" && e.name !== "NotAllowedError" && setFailed(true));
  };

  const bars = useMemo(() => peaks ?? Array.from({ length: BARS }, () => 0.18), [peaks]);
  const part = length ? at / length : 0;

  return (
    <div className="flex min-w-0 flex-1 items-center gap-3">
      <audio ref={audio} src={src} preload={wanted ? "metadata" : "none"} autoPlay={autoPlay}
        onPlay={(e) => { if (playing && playing !== e.currentTarget) playing.pause(); playing = e.currentTarget; setOn(true); }}
        onPause={() => setOn(false)} onEnded={() => setAt(0)} onError={() => setFailed(true)}
        onTimeUpdate={(e) => setAt(e.currentTarget.currentTime)}
        onLoadedMetadata={(e) => Number.isFinite(e.currentTarget.duration) && setLength(e.currentTarget.duration)} />
      <button type="button" onClick={toggle} disabled={failed} aria-label={`${on ? t("Pause", "ផ្អាក") : t("Play", "ចាក់")}: ${label}`}
        className="grid size-11 shrink-0 place-items-center rounded-full bg-brand text-white transition hover:bg-brand-hover disabled:opacity-40">
        {on ? <Pause className="size-5 fill-current" /> : <Play className="ml-0.5 size-5 fill-current" />}
      </button>
      {failed ? <p className="text-sm text-bad">{t("This audio could not be played.", "មិនអាចចាក់សំឡេងនេះបានទេ។")}</p> : (
        <>
          <div className="relative h-10 min-w-0 flex-1 rounded-md has-focus-visible:outline-2 has-focus-visible:outline-brand">
            <div aria-hidden className="flex h-full items-center gap-[2px]">
              {bars.map((b, i) => (
                <span key={i} className={cx("flex-1 rounded-full transition-[height]", i / BARS < part ? "bg-brand" : "bg-muted/35")}
                  style={{ height: `${Math.max(9, b * 100)}%` }} />
              ))}
            </div>
            <input type="range" min={0} max={length || 1} step={0.1} value={at} aria-label={t("Position", "ទីតាំង")}
              aria-valuetext={clock(at)} className="absolute inset-0 w-full cursor-pointer opacity-0"
              onChange={(e) => { const v = Number(e.target.value); audio.current!.currentTime = v; setAt(v); }} />
          </div>
          <span className="w-11 shrink-0 text-right font-mono text-xs tabular-nums text-muted">{on || at ? clock(at) : length ? clock(length) : ""}</span>
        </>
      )}
    </div>
  );
}

export function Downloads({ item }: { item: HistoryItem }) {
  const { t } = usePrefs();
  const formats = ["mp3", "wav", ...(item.subtitles || item.kind === "script" ? ["srt"] : [])];
  return (
    <div className="flex flex-wrap gap-2">
      {formats.map((f) => (
        <a key={f} href={`/api/studio/audio/${item.id}?format=${f}&download=true`} className={buttonClass("plain", "sm")}
          aria-label={`${t("Download", "ទាញយក")} ${f.toUpperCase()}`}>
          <Download />{f.toUpperCase()}
        </a>
      ))}
    </div>
  );
}

/** Shown while the engine is working. */
export const Humming = () => (
  <span aria-hidden className="hum flex h-6 items-center gap-1">
    {[14, 22, 10, 24, 16].map((h, i) => (
      <span key={i} className="w-1 rounded-full bg-brand" style={{ height: h, animationDelay: `${i * 0.12}s` }} />
    ))}
  </span>
);
