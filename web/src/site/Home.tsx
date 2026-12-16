import { ArrowRight, Download, Fingerprint, Languages, Mic, Smile } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { usePrefs } from "../lib/prefs";
import { buttonClass, cx } from "../lib/ui";
import { Voiceprint } from "../lib/voice";
import { useData } from "../lib/data";
import { Demo } from "./Demo";
import { AccessLink, SiteShell } from "./Shell";

function Feature({ icon, title, children, className, art }:
  { icon: ReactNode; title: string; children: ReactNode; className?: string; art?: ReactNode }) {
  return (
    <article className={cx("flex flex-col rounded-3xl bg-surface p-6 sm:p-7", className)}>
      {art ?? <span className="grid size-11 place-items-center rounded-2xl bg-soft text-soft-ink [&_svg]:size-5">{icon}</span>}
      <h3 className="mt-auto pt-8 text-xl tracking-tight">{title}</h3>
      <p className="mt-1.5 text-[15px] leading-relaxed">{children}</p>
    </article>
  );
}

export function Home() {
  const { t, lang } = usePrefs();
  const { site, catalog } = useData();
  const scene = [
    { who: "ដារ៉ា", voice: "gentle-man", line: "ម៉ែ! ខ្ញុំឃើញផ្កាយមួយធ្លាក់ចុះមក។", from: 0, len: 34 },
    { who: "ម្ដាយ", voice: "warm-woman", line: "អញ្ចឹងកូនត្រូវបន់ឆាប់ៗ មុនវាបាត់។", from: 38, len: 30 },
    { who: "ដារ៉ា", voice: "gentle-man", line: "ខ្ញុំបន់រួចហើយ ប៉ុន្តែប្រាប់ម៉ែមិនបានទេ។", from: 71, len: 29 },
  ];
  return (
    <SiteShell>
      <section className="mx-auto max-w-4xl px-5 pb-20 pt-20 text-center sm:pt-28">
        <h1 className="display-1">{t("Give your words a Khmer voice", "ផ្ដល់សំឡេងខ្មែរដល់ពាក្យរបស់អ្នក")}</h1>
        <p className="mx-auto mt-6 max-w-2xl text-lg leading-relaxed">
          {t("Type a script, choose a voice and download the audio. Made for videos, adverts, lessons and stories in Khmer, English and 10 more languages.",
            "សរសេរអត្ថបទ ជ្រើសរើសសំឡេង រួចទាញយក។ សម្រាប់វីដេអូ ការផ្សាយពាណិជ្ជកម្ម មេរៀន និងរឿងនិទាន ជាភាសាខ្មែរ អង់គ្លេស និង ១០ ភាសាទៀត។")}
        </p>
        <div className="mt-10">
          {site.demo_enabled ? <Demo /> : (
            <div className="flex flex-wrap justify-center gap-3">
              <Link to="/studio" className={buttonClass("primary", "lg")}>{t("Open studio", "បើកស្ទូឌីយោ")}</Link>
              <Link to="/pricing" className={buttonClass("plain", "lg")}>{t("See pricing", "មើលតម្លៃ")}</Link>
            </div>
          )}
        </div>
      </section>

      <section id="features" className="mx-auto max-w-6xl px-3 sm:px-5">
        <h2 className="display-2 max-w-2xl px-2 pb-8">{t("From one sentence to a full cast", "ពីមួយប្រយោគ ដល់រឿងមានតួអង្គច្រើន")}</h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <article className="rounded-3xl bg-surface p-3 sm:col-span-2 lg:col-span-4">
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-[1fr_1.35fr]">
              <div className="flex flex-col justify-center p-4 sm:p-6">
                <h3 className="text-2xl tracking-tight">{t("Script studio", "ស្ទូឌីយោរឿង")}</h3>
                <p className="mt-2 leading-relaxed">
                  {t("Paste a script, give every character a voice, and get one finished recording with natural pauses. Subtitles come with it, already timed.",
                    "បិទភ្ជាប់អត្ថបទរឿង ផ្ដល់សំឡេងឱ្យតួអង្គម្នាក់ៗ រួចទទួលបានសំឡេងពេញមួយរឿង ដែលមានការឈប់សម្រាកធម្មជាតិ។ មានអក្សររត់ត្រូវពេលវេលាមកជាមួយ។")}
                </p>
              </div>
              <div lang="km" className="overflow-hidden rounded-2xl bg-well p-4 sm:p-5">
                {scene.map((s, i) => (
                  <div key={i} className="flex gap-3 py-2.5">
                    <Voiceprint id={s.voice} size={38} />
                    <div className="min-w-0 flex-1">
                      <p className="text-[13px] font-semibold text-muted">{s.who}</p>
                      <p className="leading-relaxed text-ink">{s.line}</p>
                      <div aria-hidden className="mt-2 h-1.5 rounded-full bg-line">
                        <div className="h-full rounded-full bg-brand" style={{ marginLeft: `${s.from}%`, width: `${s.len}%` }} />
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </article>

          <Feature className="sm:col-span-2" icon={null} title={t("Voices ready to use", "សំឡេងរួចរាល់សម្រាប់ប្រើ")}
            art={<div className="flex flex-wrap gap-2">
              {catalog.voices.map((v) => (
                <span key={v.id} className="flex items-center gap-2 rounded-full bg-well py-1 pl-1 pr-3 text-[13px] font-semibold text-ink">
                  <Voiceprint id={v.id} size={28} />{lang === "km" ? v.name_km : v.name}
                </span>
              ))}
            </div>}>
            {t("Women, men, elders and children, each suited to a different job. Or describe the voice you want in your own words.",
              "ស្រី ប្រុស មនុស្សចាស់ និងក្មេង សម្រាប់ការងារផ្សេងៗគ្នា។ ឬពិពណ៌នាសំឡេងដែលអ្នកចង់បានដោយពាក្យរបស់អ្នក។")}
          </Feature>
          <Feature className="sm:col-span-2" icon={<Fingerprint />} title={t("Your own voice, with permission", "សំឡេងផ្ទាល់ខ្លួន ដោយមានការអនុញ្ញាត")}>
            {t("Upload a short, clear recording and save it as a voice you can use again. We ask you to confirm the speaker agreed, every time.",
              "បញ្ចូលសំឡេងថតខ្លីច្បាស់ រួចរក្សាទុកជាសំឡេងសម្រាប់ប្រើម្ដងទៀត។ យើងសុំឱ្យអ្នកបញ្ជាក់រាល់ដងថាម្ចាស់សំឡេងបានយល់ព្រម។")}
          </Feature>
          <Feature icon={<Smile />} title={t("Nine speaking styles", "របៀបនិយាយ ៩ យ៉ាង")}>
            {t("Friendly, serious, excited, whispering and more.", "រួសរាយ ម៉ឺងម៉ាត់ រំភើប ខ្សឹប និងច្រើនទៀត។")}
          </Feature>
          <Feature icon={<Languages />} title={t("12 languages", "១២ ភាសា")}>
            {t("Write in one language and translate before you record.", "សរសេរជាភាសាមួយ រួចបកប្រែមុនពេលបង្កើតសំឡេង។")}
          </Feature>
          <Feature icon={<Download />} title={t("Files that fit your editor", "ឯកសារត្រូវនឹងកម្មវិធីកាត់ត")}>
            {t("MP3 to post, WAV to edit, SRT for subtitles.", "MP3 សម្រាប់បង្ហោះ WAV សម្រាប់កាត់ត SRT សម្រាប់អក្សររត់។")}
          </Feature>
          <Feature icon={<Mic />} title={t("An API for your app", "API សម្រាប់កម្មវិធីរបស់អ្នក")}>
            <Link to="/developers" className="font-semibold text-soft-ink underline underline-offset-4">
              {t("Read the guide", "អានការណែនាំ")}
            </Link>
          </Feature>
        </div>
      </section>

      <section className="mx-auto mt-24 max-w-6xl px-3 sm:px-5">
        <div className="rounded-[2rem] bg-[#33236b] px-6 py-16 text-center sm:py-20">
          <h2 className="display-2 !text-white">{t("What will you make first?", "តើអ្នកនឹងបង្កើតអ្វីមុនគេ?")}</h2>
          <div className="mt-8 flex flex-wrap justify-center gap-3">
            <AccessLink className={buttonClass("plain", "lg", "!border-0 !bg-white !text-[#33236b]")}>{t("Get access", "ទទួលសោចូល")}<ArrowRight /></AccessLink>
            <Link to="/pricing" className={buttonClass("ghost", "lg", "!text-white hover:!bg-white/15")}>{t("See pricing", "មើលតម្លៃ")}</Link>
          </div>
        </div>
      </section>
    </SiteShell>
  );
}
