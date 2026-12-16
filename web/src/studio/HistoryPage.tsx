import { AudioLines, Clapperboard, History as Icon, Trash2 } from "lucide-react";
import { Link } from "react-router-dom";
import { api, errorText, useLoad, type HistoryItem } from "../lib/api";
import { usePrefs } from "../lib/prefs";
import { Badge, Button, buttonClass, Empty, Notice, PageTitle, useToast } from "../lib/ui";
import { Downloads, Player } from "../lib/voice";

export function HistoryPage() {
  const { t, lang } = usePrefs();
  const toast = useToast();
  const { data, setData, error } = useLoad<{ items: HistoryItem[]; keep_hours: number }>("/api/studio/history");
  const remove = async (id: string) => {
    try {
      await api(`/api/studio/history/${id}`, { method: "DELETE" });
      setData((d) => d && { ...d, items: d.items.filter((i) => i.id !== id) });
    } catch (e) {
      toast(errorText(e, t), "bad");
    }
  };
  const days = Math.round((data?.keep_hours ?? 72) / 24);
  const when = new Intl.DateTimeFormat(lang === "km" ? "km-KH" : "en-GB", { dateStyle: "medium", timeStyle: "short" });
  return (
    <>
      <PageTitle title={t("History", "ប្រវត្តិ")}>
        {data && data.keep_hours > 0 && t(`Audio is kept for ${days} days. Download anything you want to keep.`, `សំឡេងត្រូវរក្សាទុក ${days} ថ្ងៃ។ សូមទាញយកអ្វីដែលអ្នកចង់រក្សា។`)}
      </PageTitle>
      {error != null && <Notice tone="bad">{errorText(error, t)}</Notice>}
      {data && !data.items.length && <Empty icon={<Icon />} title={t("Nothing here yet", "មិនទាន់មានអ្វីទេ")} action={<Link to="/studio" className={buttonClass()}>{t("Make speech", "បង្កើតសំឡេង")}</Link>}>{t("Audio you make appears here.", "សំឡេងដែលអ្នកបង្កើតនឹងបង្ហាញនៅទីនេះ។")}</Empty>}
      <ul className="space-y-3">
        {data?.items.map((i) => (
          <li key={i.id} className="rounded-3xl bg-surface p-4 sm:p-5">
            <div className="flex items-start gap-3">
              <span className="mt-0.5 text-muted">{i.kind === "script" ? <Clapperboard className="size-5" /> : <AudioLines className="size-5" />}</span>
              <div className="min-w-0 flex-1">
                <p className="line-clamp-2 font-semibold text-ink">{i.title}</p>
                <p className="mt-0.5 text-[13px] text-muted">{[i.voice, when.format(i.created_at * 1000), i.source === "api" && "API"].filter(Boolean).join(" · ")}</p>
              </div>
              <Button variant="ghost" size="icon" onClick={() => remove(i.id)} aria-label={`${t("Delete", "លុប")}: ${i.title.slice(0, 40)}`}><Trash2 /></Button>
            </div>
            <div className="mt-3 flex flex-col gap-3 sm:flex-row sm:items-center">
              {i.available ? <><Player src={`/api/studio/audio/${i.id}`} seconds={i.seconds} label={i.title} /><Downloads item={i} /></> : <Badge>{t("Audio expired", "សំឡេងផុតកំណត់")}</Badge>}
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}
