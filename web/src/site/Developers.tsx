import { Link } from "react-router-dom";
import { usePrefs } from "../lib/prefs";
import { ApiSamples } from "../lib/ApiSamples";
import { buttonClass } from "../lib/ui";
import { SiteShell } from "./Shell";

export function Developers() {
  const { t } = usePrefs();
  const endpoints = [
    ["POST", "/api/tts", t("Text in, WAV file back.", "បញ្ជូនអត្ថបទ ទទួលឯកសារ WAV។")],
    ["POST", "/api/generate", t("Text in, file name back. Fetch it from /api/download/{file}.", "បញ្ជូនអត្ថបទ ទទួលឈ្មោះឯកសារ។ ទាញយកពី /api/download/{file}។")],
    ["POST", "/api/generate-script", t("A script with several characters, joined into one WAV.", "អត្ថបទរឿងមានតួអង្គច្រើន បញ្ចូលជា WAV តែមួយ។")],
    ["GET", "/api/profiles", t("The voices your key can use.", "សំឡេងដែលសោរបស់អ្នកអាចប្រើបាន។")],
    ["POST", "/v1/text-to-speech/{voice_id}", t("Same request shape as ElevenLabs, for existing tools. Returns WAV.", "ទម្រង់ដូច ElevenLabs សម្រាប់ឧបករណ៍ដែលមានស្រាប់។ ត្រឡប់ WAV។")],
  ];
  const errors = [
    ["401", t("The key is missing, wrong or turned off.", "គ្មានសោ សោខុស ឬសោត្រូវបានបិទ។")],
    ["404", t("The voice does not exist, or your key cannot use it.", "គ្មានសំឡេងនេះ ឬសោរបស់អ្នកប្រើវាមិនបាន។")],
    ["400", t("The text is empty or too long. The message says which.", "អត្ថបទទទេ ឬវែងពេក។ សារនឹងប្រាប់មូលហេតុ។")],
    ["429", t("Too many requests at once, or your monthly limit is reached. The message says which.", "សំណើច្រើនពេកក្នុងពេលតែមួយ ឬអស់កំណត់ប្រចាំខែ។ សារនឹងប្រាប់មូលហេតុ។")],
    ["502 / 503 / 504", t("The voice engine is not available. Try again in a few minutes.", "ម៉ាស៊ីនបង្កើតសំឡេងមិនដំណើរការ។ សូមព្យាយាមម្ដងទៀតបន្តិចទៀត។")],
    ["500", t("Audio failed. Send us the request_id from the reply.", "បង្កើតសំឡេងមិនបាន។ សូមផ្ញើ request_id មកយើង។")],
  ];
  return (
    <SiteShell title={t("Developers", "អ្នកអភិវឌ្ឍន៍")}>
      <div className="mx-auto max-w-4xl px-5 pt-20 sm:pt-28">
        <h1 className="display-1">{t("Add speech to your app", "បន្ថែមសំឡេងទៅកម្មវិធីរបស់អ្នក")}</h1>
        <p className="mt-5 max-w-2xl text-lg leading-relaxed">
          {t("One request turns text into audio. Use the same access key that opens your studio.", "សំណើតែមួយបម្លែងអត្ថបទជាសំឡេង។ ប្រើសោចូលដដែលដែលបើកស្ទូឌីយោរបស់អ្នក។")}
        </p>
        <div className="mt-10 rounded-3xl bg-surface p-5 sm:p-7">
          <h2 className="mb-4 text-xl">{t("Your first request", "សំណើដំបូងរបស់អ្នក")}</h2>
          <ApiSamples />
          <p className="mt-4 text-[15px]">
            {t("Replace VOICE_NAME with a voice from /api/profiles, or leave voice out for the default one. Longer text takes longer, so allow a few minutes before timing out.",
              "ជំនួស VOICE_NAME ដោយឈ្មោះសំឡេងពី /api/profiles ឬលុប voice ចេញដើម្បីប្រើសំឡេងលំនាំដើម។ អត្ថបទវែងត្រូវការពេលយូរ ដូច្នេះសូមទុកពេលពីរបីនាទី។")}
          </p>
        </div>
        <h2 className="display-2 mt-16">{t("Endpoints", "ចំណុចភ្ជាប់")}</h2>
        <dl className="mt-5 divide-y rounded-3xl bg-surface px-5 sm:px-7">
          {endpoints.map(([m, p, d]) => (
            <div key={p} className="grid gap-x-6 gap-y-1 py-4 sm:grid-cols-[20rem_1fr]">
              <dt className="break-all font-mono text-[13px] text-ink"><b className="mr-2 text-soft-ink">{m}</b>{p}</dt><dd className="text-[15px]">{d}</dd>
            </div>
          ))}
        </dl>
        <h2 className="display-2 mt-16">{t("When something fails", "ពេលមានបញ្ហា")}</h2>
        <dl className="mt-5 divide-y rounded-3xl bg-surface px-5 sm:px-7">
          {errors.map(([c, d]) => <div key={c} className="flex gap-6 py-4"><dt className="font-mono text-sm font-semibold text-ink">{c}</dt><dd className="text-[15px]">{d}</dd></div>)}
        </dl>
        <div className="mt-10 flex flex-wrap gap-3">
          <a href="/docs" className={buttonClass("plain")}>{t("Try every endpoint", "សាកល្បងចំណុចភ្ជាប់ទាំងអស់")}</a>
          <Link to="/studio/api" className={buttonClass("soft")}>{t("See your key and usage", "មើលសោ និងការប្រើប្រាស់")}</Link>
        </div>
      </div>
    </SiteShell>
  );
}
