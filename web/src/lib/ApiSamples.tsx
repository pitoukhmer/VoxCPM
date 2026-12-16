import { useState } from "react";
import { Code, Segmented } from "./ui";

// The address customers use. Override at build time with VITE_PUBLIC_URL.
export const PUBLIC_URL = (import.meta.env.VITE_PUBLIC_URL || "https://tts.learnwithkoda.tech").replace(/\/+$/, "");

function apiSamples(base: string, voice = "VOICE_NAME") {
  return {
    curl: `curl -X POST ${base}/api/tts \\
  -H "X-API-Key: $KODA_VOICE_KEY" \\
  -H "Content-Type: application/json" \\
  -d '{"text": "សួស្តី", "voice": "${voice}"}' \\
  --output speech.wav`,
    python: `import os, requests

r = requests.post(
    "${base}/api/tts",
    headers={"X-API-Key": os.environ["KODA_VOICE_KEY"]},
    json={"text": "សួស្តី", "voice": "${voice}"},
    timeout=300,
)
r.raise_for_status()
open("speech.wav", "wb").write(r.content)`,
    js: `// Run this on your server, never in the browser: the key is private.
import { writeFile } from "node:fs/promises";

const r = await fetch("${base}/api/tts", {
  method: "POST",
  headers: {
    "X-API-Key": process.env.KODA_VOICE_KEY,
    "Content-Type": "application/json",
  },
  body: JSON.stringify({ text: "សួស្តី", voice: "${voice}" }),
});
if (!r.ok) throw new Error(await r.text());
await writeFile("speech.wav", Buffer.from(await r.arrayBuffer()));`,
  };
}

export function ApiSamples({ base = PUBLIC_URL, voice }: { base?: string; voice?: string }) {
  const [tab, setTab] = useState<"curl" | "python" | "js">("curl");
  return (
    <div className="space-y-3">
      <div className="max-w-xs">
        <Segmented label="Language" value={tab} onChange={setTab}
          options={[{ id: "curl", label: "cURL" }, { id: "python", label: "Python" }, { id: "js", label: "Node.js" }]} />
      </div>
      <Code title={tab === "curl" ? "Terminal" : tab === "python" ? "speech.py" : "speech.mjs"}>{apiSamples(base, voice)[tab]}</Code>
    </div>
  );
}
