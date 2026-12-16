import { Eye, EyeOff } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, errorText } from "../lib/api";
import { usePrefs } from "../lib/prefs";
import { Button, inputClass, Label, Notice, PrefButtons } from "../lib/ui";
import { Logo } from "../lib/voice";
import { useData } from "../lib/data";
import { AccessLink } from "./Shell";

export function Login() {
  const { t } = usePrefs();
  const { site } = useData();
  const go = useNavigate();
  const [params] = useSearchParams();
  const [key, setKey] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/api/session", { json: { key: key.trim() } });
      const next = params.get("next") ?? "";
      go(next.startsWith("/studio") ? next : "/studio", { replace: true });
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  };

  return (
    <main className="flex min-h-dvh flex-col px-5">
      <div className="mx-auto flex w-full max-w-6xl items-center justify-between py-4">
        <Link to="/"><Logo name={site.name} /></Link><PrefButtons />
      </div>
      <div className="m-auto w-full max-w-md py-10">
        <form onSubmit={submit} className="rounded-[2rem] bg-surface p-6 sm:p-9">
          <h1 className="text-3xl leading-snug tracking-tight">{t("Open your studio", "បើកស្ទូឌីយោរបស់អ្នក")}</h1>
          <p className="mt-2 text-[15px]">{t("Use the access key we sent you.", "ប្រើសោចូលដែលយើងបានផ្ញើជូន។")}</p>
          <div className="mt-7">
            <Label htmlFor="key">{t("Access key", "សោចូល")}</Label>
            <div className="relative">
              <input id="key" name="password" type={show ? "text" : "password"} autoComplete="current-password" autoFocus required spellCheck={false}
                value={key} onChange={(e) => setKey(e.target.value)} placeholder="vox_live_…" className={`${inputClass} pr-12 font-mono`} />
              <button type="button" onClick={() => setShow(!show)} aria-label={show ? t("Hide key", "លាក់សោ") : t("Show key", "បង្ហាញសោ")}
                className="absolute right-0 top-0 grid size-11 place-items-center text-muted hover:text-ink">
                {show ? <EyeOff className="size-5" /> : <Eye className="size-5" />}
              </button>
            </div>
          </div>
          {error != null && <div className="mt-4"><Notice tone="bad">{errorText(error, t)}</Notice></div>}
          <Button type="submit" size="lg" busy={busy} disabled={!key.trim()} className="mt-6 w-full">{t("Open studio", "បើកស្ទូឌីយោ")}</Button>
        </form>
        <p className="mt-6 text-center text-[15px]">
          {t("No key yet?", "មិនទាន់មានសោទេឬ?")}{" "}
          {site.contact_url
            ? <AccessLink className="font-semibold text-soft-ink underline underline-offset-4">{site.contact_label || t("Contact us", "ទាក់ទងមកយើង")}</AccessLink>
            : t("Ask the person who runs this service.", "សូមសួរអ្នកគ្រប់គ្រងសេវាកម្មនេះ។")}
        </p>
      </div>
    </main>
  );
}
