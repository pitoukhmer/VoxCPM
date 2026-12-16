import { api, useLoad } from "../lib/api";
import { Badge, Notice, PageTitle, Toggle, useToast } from "../lib/ui";
import { Voiceprint } from "../lib/voice";

type AdminVoice = { id: string; name: string; description: string; cloned: boolean; shared: boolean; owner: string };

export function VoicesAdmin() {
  const { data, setData, error } = useLoad<{ voices: AdminVoice[] }>("/api/voices");
  const toast = useToast();
  const share = async (v: AdminVoice, shared: boolean) => {
    const put = (value: boolean) => setData((d) => d && { voices: d.voices.map((x) => (x.id === v.id ? { ...x, shared: value } : x)) });
    put(shared);
    try {
      await api(`/api/voices/${v.id}/share`, { json: { shared } });
    } catch (e) {
      put(!shared);
      toast((e as Error).message, "bad");
    }
  };
  const open = data?.voices.filter((v) => v.shared && v.cloned).length ?? 0;
  return (
    <>
      <PageTitle title="Voices">Switch on the voices every customer may use. Switched off, only the owner and admins see a voice.</PageTitle>
      {error != null && <Notice tone="bad">{(error as Error).message}</Notice>}
      {open > 0 && <div className="mb-4"><Notice>{open} voices made from real recordings are shared with every customer. Switch off any whose speaker has not agreed to that.</Notice></div>}
      <ul className="divide-y rounded-3xl bg-surface px-4 sm:px-5">
        {data?.voices.map((v) => (
          <li key={v.id} className="flex items-center gap-3 py-3">
            <Voiceprint id={v.id} size={40} />
            <div className="min-w-0 flex-1"><p className="truncate font-semibold text-ink">{v.name}</p>
              <p className="truncate text-[13px] text-muted">{[v.owner && `Added by ${v.owner}`, v.description].filter(Boolean).join(" · ") || "Added by you"}</p></div>
            {v.cloned && <Badge>Recording</Badge>}
            <Toggle checked={v.shared} onChange={(on) => share(v, on)} label={`Share ${v.name} with every customer`} />
          </li>
        ))}
        {data && !data.voices.length && <li className="py-10 text-center text-sm">No saved voices yet. Add them in the studio.</li>}
      </ul>
    </>
  );
}
