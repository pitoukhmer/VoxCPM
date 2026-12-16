import { Check } from "lucide-react";
import { usePrefs } from "../lib/prefs";
import { buttonClass, cx } from "../lib/ui";
import { useData } from "../lib/data";
import { AccessLink, SiteShell } from "./Shell";

// What each plan includes is an agreement with the customer; access keys do not enforce it yet.
export function Pricing() {
  const { t } = usePrefs();
  const { site } = useData();
  const plans = [
    {
      id: "starter" as const, name: t("Starter", "ចាប់ផ្ដើម"), who: t("For one person making posts and short videos.", "សម្រាប់ម្នាក់ដែលបង្កើតការបង្ហោះ និងវីដេអូខ្លី។"),
      has: [t("All ready-made voices", "សំឡេងរួចរាល់ទាំងអស់"), t("All nine speaking styles", "របៀបនិយាយទាំង ៩"), t("MP3 and WAV downloads", "ទាញយក MP3 និង WAV")],
    },
    {
      id: "creator" as const, name: t("Creator", "អ្នកបង្កើតមាតិកា"), who: t("For films, stories and regular content.", "សម្រាប់រឿង ភាពយន្ត និងមាតិកាជាប្រចាំ។"), lead: true,
      has: [t("Everything in Starter", "អ្វីៗទាំងអស់ក្នុងកញ្ចប់ចាប់ផ្ដើម"), t("Script studio with many characters", "ស្ទូឌីយោរឿងមានតួអង្គច្រើន"), t("Timed SRT subtitles", "អក្សររត់ SRT ត្រូវពេលវេលា"), t("Save your own voices", "រក្សាទុកសំឡេងផ្ទាល់ខ្លួន")],
    },
    {
      id: "business" as const, name: t("Business", "អាជីវកម្ម"), who: t("For shops, agencies and teams.", "សម្រាប់ហាង ភ្នាក់ងារ និងក្រុមការងារ។"),
      has: [t("Everything in Creator", "អ្វីៗទាំងអស់ក្នុងកញ្ចប់អ្នកបង្កើតមាតិកា"), t("API for your website or app", "API សម្រាប់គេហទំព័រ ឬកម្មវិធី"), t("An access key for each team member", "សោចូលសម្រាប់សមាជិកម្នាក់ៗ")],
    },
  ];
  const questions = [
    [t("How do I pay?", "តើខ្ញុំបង់ប្រាក់ដោយរបៀបណា?"), t("Contact us. We agree on the plan and payment with you directly, then send your access key.", "សូមទាក់ទងមកយើង។ យើងនឹងព្រមព្រៀងលើកញ្ចប់ និងការបង់ប្រាក់ជាមួយអ្នកផ្ទាល់ រួចផ្ញើសោចូលជូន។")],
    [t("What is an access key?", "តើសោចូលជាអ្វី?"), t("A private code that opens your studio. Your voices, projects and history belong to that key, so keep it safe.", "ជាលេខកូដសម្ងាត់សម្រាប់បើកស្ទូឌីយោរបស់អ្នក។ សំឡេង គម្រោង និងប្រវត្តិរបស់អ្នកភ្ជាប់នឹងសោនោះ ដូច្នេះសូមរក្សាវាឱ្យបានល្អ។")],
    [t("Can I copy someone else's voice?", "តើខ្ញុំអាចចម្លងសំឡេងអ្នកដទៃបានទេ?"), t("Only if that person has agreed. You confirm this each time you add a recording.", "បានតែពេលម្ចាស់សំឡេងយល់ព្រមប៉ុណ្ណោះ។ អ្នកត្រូវបញ្ជាក់រាល់ពេលបញ្ចូលសំឡេងថត។")],
  ];
  return (
    <SiteShell title={t("Pricing", "តម្លៃ")}>
      <section className="mx-auto max-w-6xl px-3 pt-20 sm:px-5 sm:pt-28">
        <h1 className="display-1 text-center">{t("Choose how you work", "ជ្រើសតាមរបៀបធ្វើការរបស់អ្នក")}</h1>
        <div className="mt-14 grid gap-3 rail:grid-cols-3">
          {plans.map((p) => (
            <article key={p.id} className={cx("flex flex-col rounded-3xl bg-surface p-7", p.lead && "ring-2 ring-brand")}>
              <h2 className="text-xl">{p.name}</h2>
              <p className="mt-1 text-[15px]">{p.who}</p>
              <p className="mt-7 text-3xl font-bold tracking-tight text-ink">
                {site.prices[p.id] || t("Ask for price", "សួរតម្លៃ")}
              </p>
              <AccessLink className={buttonClass(p.lead ? "primary" : "soft", "md", "mt-6 w-full")}>{t("Get access", "ទទួលសោចូល")}</AccessLink>
              <ul className="mt-7 space-y-3 text-[15px]">
                {p.has.map((h) => <li key={h} className="flex gap-2.5"><Check aria-hidden className="mt-0.5 size-5 shrink-0 text-brand" />{h}</li>)}
              </ul>
            </article>
          ))}
        </div>
      </section>
      <section className="mx-auto mt-24 max-w-3xl px-5">
        <h2 className="display-2">{t("Before you ask", "សំណួរញឹកញាប់")}</h2>
        <div className="mt-6 divide-y">
          {questions.map(([q, a]) => (
            <details key={q} className="group py-4">
              <summary className="text-[17px] font-semibold text-ink">{q}</summary>
              <p className="mt-2 leading-relaxed">{a}</p>
            </details>
          ))}
        </div>
      </section>
    </SiteShell>
  );
}
