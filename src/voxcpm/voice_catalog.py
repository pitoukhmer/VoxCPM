"""Ready-made voices, speaking styles and languages offered in the Koda Voice studio.

Plain data, with no heavy imports, so the API can serve it in mock mode.
"""

from typing import Dict, List, Optional

PRESET_VOICES: List[Dict] = [
    {"id": "warm-woman", "name": "Warm", "name_km": "កក់ក្ដៅ", "gender": "female", "seed": 11021,
     "use": "Adverts, welcome messages", "use_km": "ការផ្សាយពាណិជ្ជកម្ម សារស្វាគមន៍",
     "instruction": "A warm, friendly, and gentle young woman's voice"},
    {"id": "corporate-woman", "name": "Confident", "name_km": "ទំនុកចិត្ត", "gender": "female", "seed": 11022,
     "use": "Company videos, training", "use_km": "វីដេអូក្រុមហ៊ុន ការបណ្ដុះបណ្ដាល",
     "instruction": "A professional and confident corporate female voice"},
    {"id": "calm-woman", "name": "Calm", "name_km": "ស្ងប់ស្ងាត់", "gender": "female", "seed": 11023,
     "use": "Audiobooks, wellness", "use_km": "សៀវភៅសំឡេង សុខភាព",
     "instruction": "A soft, quiet, and calming female voice"},
    {"id": "anchor-woman", "name": "News anchor", "name_km": "អ្នកអានព័ត៌មាន (ស្រី)", "gender": "female", "seed": 11024,
     "use": "News, announcements", "use_km": "ព័ត៌មាន សេចក្ដីជូនដំណឹង",
     "instruction": "A clear, articulate female news anchor voice"},
    {"id": "deep-man", "name": "Deep", "name_km": "សំឡេងធំ", "gender": "male", "seed": 11031,
     "use": "Trailers, narration", "use_km": "ឈុតខ្លី ការនិទាន",
     "instruction": "A deep, warm, and authoritative male voice"},
    {"id": "young-man", "name": "Energetic", "name_km": "រស់រវើក", "gender": "male", "seed": 11032,
     "use": "Social posts, promotions", "use_km": "បណ្ដាញសង្គម ប្រូម៉ូសិន",
     "instruction": "A young, energetic, and cheerful male voice"},
    {"id": "gentle-man", "name": "Gentle", "name_km": "ទន់ភ្លន់", "gender": "male", "seed": 11033,
     "use": "Stories, guides", "use_km": "រឿងនិទាន ការណែនាំ",
     "instruction": "A calm, gentle, and soft male voice"},
    {"id": "anchor-man", "name": "Newsreader", "name_km": "អ្នកអានព័ត៌មាន (ប្រុស)", "gender": "male", "seed": 11034,
     "use": "News, explainers", "use_km": "ព័ត៌មាន ការពន្យល់",
     "instruction": "A professional male news anchor with clear diction"},
    {"id": "elder-man", "name": "Elder", "name_km": "មនុស្សចាស់", "gender": "male", "seed": 11035,
     "use": "Folk tales, documentaries", "use_km": "រឿងព្រេង ឯកសារ",
     "instruction": "A mature, wise, and deep elderly male voice"},
    {"id": "young-girl", "name": "Bright child", "name_km": "ក្មេងស្រី", "gender": "child", "seed": 11041,
     "use": "Children's stories", "use_km": "រឿងកុមារ",
     "instruction": "A bright, lively, and cute young girl's voice"},
]

STYLES: List[Dict] = [
    {"id": "neutral", "name": "Natural", "name_km": "ធម្មជាតិ", "instruction": ""},
    {"id": "friendly", "name": "Friendly", "name_km": "រួសរាយ", "instruction": "with a warm and friendly tone"},
    {"id": "professional", "name": "Professional", "name_km": "វិជ្ជាជីវៈ", "instruction": "speaking in a clear, professional tone"},
    {"id": "excited", "name": "Excited", "name_km": "រំភើប", "instruction": "speaking energetically and with excitement"},
    {"id": "calm", "name": "Calm", "name_km": "ស្ងប់", "instruction": "speaking softly, calmly, and slowly"},
    {"id": "serious", "name": "Serious", "name_km": "ម៉ឺងម៉ាត់", "instruction": "with a serious and authoritative tone"},
    {"id": "whisper", "name": "Whisper", "name_km": "ខ្សឹប", "instruction": "in a soft, gentle whisper"},
    {"id": "storyteller", "name": "Storyteller", "name_km": "អ្នកនិទានរឿង", "instruction": "narrating expressively like a storyteller"},
    {"id": "fast", "name": "Fast", "name_km": "លឿន", "instruction": "speaking quickly and dynamically"},
]

# id -> (diffusion steps). Plain names in the UI instead of model terms.
QUALITY_STEPS = {"fast": 6, "balanced": 10, "best": 18}

LANGUAGES: List[Dict] = [
    {"id": "km", "name": "ខ្មែរ"},
    {"id": "en", "name": "English"},
    {"id": "zh-CN", "name": "中文"},
    {"id": "ja", "name": "日本語"},
    {"id": "ko", "name": "한국어"},
    {"id": "es", "name": "Español"},
    {"id": "fr", "name": "Français"},
    {"id": "de", "name": "Deutsch"},
    {"id": "vi", "name": "Tiếng Việt"},
    {"id": "th", "name": "ไทย"},
    {"id": "ru", "name": "Русский"},
    {"id": "ar", "name": "العربية"},
]
LANGUAGE_IDS = {lang["id"] for lang in LANGUAGES}


def get_preset(preset_id: Optional[str]) -> Optional[Dict]:
    return next((p for p in PRESET_VOICES if p["id"] == preset_id), None)


def style_instruction(style_id: Optional[str]) -> str:
    return next((s["instruction"] for s in STYLES if s["id"] == style_id), "")


def join_instruction(*parts: str) -> str:
    return ", ".join(p.strip() for p in parts if p and p.strip())
