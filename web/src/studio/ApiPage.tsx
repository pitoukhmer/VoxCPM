import { Link } from "react-router-dom";
import { useLoad } from "../lib/api";
import { usePrefs } from "../lib/prefs";
import { Card, PageTitle } from "../lib/ui";
import { ApiSamples } from "../lib/ApiSamples";
import { useStudio } from "./Studio";

type Totals = { generations: number; characters: number; seconds: number };

export function ApiPage() {
  const { t } = usePrefs();
  const { session, voices } = useStudio();
  const { data } = useLoad<{ total: Totals; month: Totals; limits: { monthly_seconds: number; used_seconds: number } }>("/api/studio/usage");
  const cells = (x?: Totals) => [x?.generations.toLocaleString(), x?.characters.toLocaleString(), x && (x.seconds / 60).toFixed(1)];
  return (
    <>
      <PageTitle title={t("API and usage", "API និងការប្រើប្រាស់")} />
      <div className="space-y-4">
        <Card className="overflow-x-auto">
          <table className="w-full min-w-md text-left text-[15px]">
            <thead className="text-[13px] text-muted"><tr>
              <th className="pb-2 font-semibold"><span className="sr-only">{t("Period", "រយៈពេល")}</span></th>
              {[t("Recordings", "ចំនួនសំឡេង"), t("Characters", "តួអក្សរ"), t("Minutes of audio", "នាទីសំឡេង")].map((h) => <th key={h} className="pb-2 text-right font-semibold">{h}</th>)}
            </tr></thead>
            <tbody className="divide-y">
              {([[t("This month", "ខែនេះ"), data?.month], [t("All time", "ទាំងអស់"), data?.total]] as const).map(([label, x]) => (
                <tr key={label}><th className="py-3 font-semibold text-ink">{label}</th>
                  {cells(x).map((c, i) => <td key={i} className="py-3 text-right font-mono tabular-nums text-ink">{c ?? "…"}</td>)}</tr>
              ))}
            </tbody>
          </table>
          {!!data?.limits.monthly_seconds && (
            <p className="mt-3 border-t pt-3 text-[15px]">
              {t(`Monthly limit: ${(data.limits.used_seconds / 60).toFixed(1)} of ${(data.limits.monthly_seconds / 60).toFixed(0)} minutes used.`,
                `កំណត់ប្រចាំខែ៖ បានប្រើ ${(data.limits.used_seconds / 60).toFixed(1)} ក្នុងចំណោម ${(data.limits.monthly_seconds / 60).toFixed(0)} នាទី។`)}
            </p>
          )}
        </Card>
        <Card>
          <h2 className="text-lg">{t("Use your voices from code", "ប្រើសំឡេងរបស់អ្នកពីកូដ")}</h2>
          <p className="mb-5 mt-1 text-[15px]">
            {session.open ? t("No access key is needed on this computer yet.", "មិនទាន់ត្រូវការសោចូលនៅលើកុំព្យូទ័រនេះទេ។")
              : <>{t("Your access key is also your API key:", "សោចូលរបស់អ្នកក៏ជាសោ API ដែរ៖")} <span className="font-mono text-sm text-ink">{session.masked_key}</span></>}{" "}
            <Link to="/developers" className="font-semibold text-soft-ink underline underline-offset-4">{t("Read the guide", "អានការណែនាំ")}</Link>
          </p>
          <ApiSamples voice={voices[0]?.name} />
        </Card>
      </div>
    </>
  );
}
