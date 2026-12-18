import { useCallback, useEffect, useRef, useState } from "react";

export class ApiError extends Error {
  constructor(message: string, public status: number, public code = "") {
    super(message);
  }
}

export async function api<T = any>(path: string, init: { method?: string; json?: unknown; form?: FormData } = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      method: init.method ?? (init.json || init.form ? "POST" : "GET"),
      headers: init.json ? { "Content-Type": "application/json" } : undefined,
      body: init.json ? JSON.stringify(init.json) : init.form,
    });
  } catch {
    throw new ApiError("Could not reach the server. Check your connection and try again.", 0, "offline");
  }
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = body?.detail;
    const text = body?.error?.message ?? (typeof detail === "string" ? detail : detail?.message);
    throw new ApiError(text ?? "Something went wrong. Please try again.", res.status, body?.error?.code);
  }
  return body as T;
}

const KM_ERRORS: Record<string, string> = {
  offline: "មិនអាចភ្ជាប់ទៅម៉ាស៊ីនមេបានទេ។ សូមពិនិត្យអ៊ីនធឺណិត ហើយព្យាយាមម្ដងទៀត។",
  busy: "សំឡេងផ្សេងកំពុងបង្កើត។ សូមរង់ចាំបន្តិច។",
  demo_limit: "ការសាកល្បងឥតគិតថ្លៃអស់ហើយ។ សូមព្យាយាមម្ដងទៀតពេលក្រោយ ឬចូលគណនី។",
  invalid_key: "សោចូលមិនត្រឹមត្រូវទេ។ សូមពិនិត្យ ហើយព្យាយាមម្ដងទៀត។",
  invalid_speaker: "សំឡេងនេះមិនមានទៀតទេ។ សូមជ្រើសរើសសំឡេងផ្សេង។",
  empty_text: "សូមសរសេរអត្ថបទជាមុនសិន។",
  text_too_long: "អត្ថបទវែងពេក។ សូមកាត់ឱ្យខ្លី។",
  missing_voice: "សូមជ្រើសរើសសំឡេងសម្រាប់តួអង្គគ្រប់រូប។",
  monthly_limit: "នេះនឹងលើសកំណត់សំឡេងរបស់អ្នកសម្រាប់ខែនេះ។",
  voice_consent_required: "សូមបញ្ជាក់ថានេះជាសំឡេងរបស់អ្នក ឬម្ចាស់សំឡេងបានអនុញ្ញាត។",
  gpu_worker_unavailable: "ម៉ាស៊ីនបង្កើតសំឡេងមិនដំណើរការនៅពេលនេះទេ។ សូមព្យាយាមម្ដងទៀត។",
  gpu_worker_timeout: "ម៉ាស៊ីនបង្កើតសំឡេងប្រើពេលយូរពេក។ សូមសាកអត្ថបទខ្លីជាង។",
  translate_failed: "ការបកប្រែមិនដំណើរការនៅពេលនេះទេ។ សូមព្យាយាមម្ដងទៀត។",
  unsupported_audio_format: "ប្រភេទឯកសារសំឡេងនេះប្រើមិនបានទេ។ សូមប្រើ WAV, MP3, FLAC ឬ OGG។",
  upload_too_large: "ឯកសារធំពេក។",
  audio_too_long: "សំឡេងវែងពេក។ សូមប្រើសំឡេងខ្លីជាង។",
  invalid_audio: "មិនអាចអានឯកសារសំឡេងនេះបានទេ។",
  test_mode: "អាចចាក់សោសំឡេងបានតែជាមួយម៉ូដែលសំឡេងពិតប៉ុណ្ណោះ មិនមែនក្នុងម៉ូដសាកល្បងទេ។",
  no_take: "សូមបង្កើតសំឡេងសាកល្បងជាមុនសិន រួចរក្សាទុកមួយដែលអ្នកចូលចិត្ត។",
  voice_has_recording: "សំឡេងនេះយកសំឡេងពីការថតរបស់វារួចហើយ។",
  missing_description: "សូមពិពណ៌នាថាសំឡេងគួរស្ដាប់ទៅដូចម្ដេចជាមុនសិន។",
};

export function errorText(e: unknown, t: (en: string, km: string) => string) {
  const err = e instanceof ApiError ? e : new ApiError("Something went wrong. Please try again.", 0);
  return t(err.message, KM_ERRORS[err.code] ?? "មានបញ្ហាកើតឡើង។ សូមព្យាយាមម្ដងទៀត។");
}

export type Preset = { id: string; name: string; name_km: string; gender: "female" | "male" | "child"; use: string; use_km: string; locked?: boolean };
/** locked: every line starts from the same recording (an upload or a kept take), so the voice cannot drift. */
export type SavedVoice = {
  id: string; name: string; description: string; instruction: string; cloned: boolean; editable: boolean; locked?: boolean;
  /** Owner only, for a voice from a recording: exactly what is said in it. */
  transcript?: string; transcript_source?: "typed" | "auto" | "";
  /** Owner only, for a voice from a description: the take waiting to be kept. */
  take?: { seed: number } | null;
};
export type Catalog = {
  voices: Preset[];
  styles: { id: string; name: string; name_km: string }[];
  languages: { id: string; name: string }[];
  themes: string[];
};
export type Site = {
  name: string; contact_url: string; contact_label: string; demo_enabled: boolean; test_mode: boolean;
  max_text_length: number; demo_max_chars: number; prices: Record<"starter" | "creator" | "business", string>;
};
export type Session = { name: string; role: string; open: boolean; masked_key: string; since: string; requests?: number };
export type HistoryItem = {
  id: string; kind: "speech" | "script"; title: string; voice: string; characters: number; seconds: number;
  source: string; created_at: number; subtitles?: boolean; available?: boolean;
};
export type Project = { id: string; name: string; description: string; theme: string; cast: Record<string, string>; created_at: string; drafts: string[] };
export type Job<T> = {
  id: string; status: "queued" | "running" | "completed" | "failed" | "cancelled"; done: number; total: number;
  note: string; ahead: number; result: T | null; error: string; error_code: string;
};

/** Load once, with a way to reload. */
export function useLoad<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const reload = useCallback(async () => {
    if (!path) return;
    try {
      setData(await api<T>(path));
      setError(null);
    } catch (e) {
      setError(e);
    }
  }, [path]);
  useEffect(() => void reload(), [reload]);
  return { data, setData, error, reload };
}

/** Start a generation job and follow it. With `remember`, a page reload picks the job up again. */
export function useJob<T>(base: string, remember?: string) {
  const [job, setJob] = useState<Job<T> | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [starting, setStarting] = useState(false);
  const alive = useRef(true);

  const follow = useCallback(async (first: Job<T>) => {
    let current = first;
    let misses = 0;
    setJob(current);
    while (alive.current && (current.status === "queued" || current.status === "running")) {
      await new Promise((r) => setTimeout(r, 800));
      try {
        current = await api<Job<T>>(`${base}/${current.id}`);
        misses = 0;
      } catch (e) {
        // A short network drop must not lose a ten-minute script.
        if (!(e instanceof ApiError) || (e.status !== 0 && e.status < 500) || ++misses > 30) throw e;
        continue;
      }
      if (alive.current) setJob(current);
    }
    if (!alive.current) return null;
    if (remember) sessionStorage.removeItem(remember);
    if (current.status === "failed") throw new ApiError(current.error, 500, current.error_code);
    return current.status === "completed" ? current.result : null;
  }, [base, remember]);

  useEffect(() => {
    alive.current = true;
    const id = remember && sessionStorage.getItem(remember);
    if (id) {
      api<Job<T>>(`${base}/${id}`).then(follow).catch(() => {
        sessionStorage.removeItem(remember);
        setJob(null);
      });
    }
    return () => {
      alive.current = false;
    };
  }, [base, remember, follow]);

  const run = useCallback(async (path: string, json: unknown) => {
    setError(null);
    setStarting(true);
    try {
      const first = await api<Job<T>>(path, { json });
      if (remember) sessionStorage.setItem(remember, first.id);
      setStarting(false);
      return await follow(first);
    } catch (e) {
      setError(e);
      setJob(null);
      return null;
    } finally {
      setStarting(false);
    }
  }, [follow, remember]);

  const cancel = useCallback(() => {
    if (job) void api(`${base}/${job.id}`, { method: "DELETE" }).catch(() => undefined);
  }, [base, job]);

  const busy = starting || job?.status === "queued" || job?.status === "running";
  return { job, error, busy, run, cancel };
}
