import os
import re
import sys
import uuid as _uuid
import logging
import random
import numpy as np
import gradio as gr
from typing import Optional, Tuple
from funasr import AutoModel
from pathlib import Path
from deep_translator import GoogleTranslator

os.environ["TOKENIZERS_PARALLELISM"] = "false"

import voxcpm
from voxcpm.model.utils import resolve_runtime_device
from voxcpm.storage import VoiceProfile, get_profile_store
from voxcpm.script_parser import parse_script, get_characters, THEMES
import zipfile
from voxcpm.audio_assembler import assemble, assemble_with_timings, generate_srt, save_wav as save_wav_file

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)

# ---------- Inline i18n (en + zh-CN only) ----------

_USAGE_INSTRUCTIONS_EN = (
    "**VoxCPM2 — Three Modes of Speech Generation:**\n\n"
    "🎨 **Voice Design** — Create a brand-new voice  \n"
    "No reference audio required. Describe the desired voice characteristics "
    "(gender, age, tone, emotion, pace …) in **Control Instruction**, and VoxCPM2 "
    "will craft a unique voice from your description alone.\n\n"
    "🎛️ **Controllable Cloning** — Clone a voice with optional style guidance  \n"
    "Upload a reference audio clip, then use **Control Instruction** to steer "
    "emotion, speaking pace, and overall style while preserving the original timbre.\n\n"
    "🎙️ **Ultimate Cloning** — Reproduce every vocal nuance through audio continuation  \n"
    "Turn on **Ultimate Cloning Mode** and provide (or auto-transcribe) the reference audio's transcript. "
    "The model treats the reference clip as a spoken prefix and seamlessly **continues** from it, faithfully preserving every vocal detail."
    "Note: This mode will disable Control Instruction."
)

_EXAMPLES_FOOTER_EN = (
    "---\n"
    "**💡 Voice Description Examples:**  \n"
    "Try the following Control Instructions to explore different voices:  \n\n"
    "**Example 1 — Gentle & Melancholic Girl**  \n"
    '`Control Instruction`: *"A young girl with a soft, sweet voice. '
    'Speaks slowly with a melancholic, slightly tsundere tone."*  \n'
    "`Target Text`: *\"I never asked you to stay… It's not like I care or anything. "
    "But… why does it still hurt so much now that you're gone?\"*  \n\n"
    "**Example 2 — Laid-Back Surfer Dude**  \n"
    '`Control Instruction`: *"Relaxed young male voice, slightly nasal, '
    'lazy drawl, very casual and chill."*  \n'
    '`Target Text`: *"Dude, did you see that set? The waves out there are totally gnarly today. '
    "Just catching barrels all morning — it's like, totally righteous, you know what I mean?\"*"
)

_USAGE_INSTRUCTIONS_ZH = (
    "**VoxCPM2 — 三种语音生成方式：**\n\n"
    "🎨 **声音设计（Voice Design）**  \n"
    "无需参考音频。在 **Control Instruction** 中描述目标音色特征"
    "（性别、年龄、语气、情绪、语速等），VoxCPM2 即可为你从零创造独一无二的声音。\n\n"
    "🎛️ **可控克隆（Controllable Cloning）**  \n"
    "上传参考音频，同时可选地使用 **Control Instruction** 来指定情绪、语速、风格等表达方式，"
    "在保留原始音色的基础上灵活控制说话风格。\n\n"
    "🎙️ **极致克隆（Ultimate Cloning）**  \n"
    "开启 **极致克隆模式** 并提供参考音频的文字内容（可自动识别）。"
    "模型会将参考音频视为已说出的前文，以**音频续写**的方式完整还原参考音频中的所有声音细节。"
    "注意：该模式与可控克隆模式互斥，将禁用Control Instruction。\n\n"
)

_EXAMPLES_FOOTER_ZH = (
    "---\n"
    "**💡 声音描述示例（中英文均可）：**  \n\n"
    "**示例 1 — 深宫太后**  \n"
    '`Control Instruction`: *"中老年女性，声音低沉阴冷，语速缓慢而有力，'
    '字字深思熟虑，带有深不可测的城府与威慑感。"*  \n'
    '`Target Text`: *"哀家在这深宫待了四十年，什么风浪没见过？你以为瞒得过哀家？"*  \n\n'
    "**示例 2 — 暴躁驾校教练**  \n"
    '`Control Instruction`: *"暴躁的中年男声，语速快，充满无奈和愤怒"*  \n'
    '`Target Text`: *"踩离合！踩刹车啊！你往哪儿开呢？前面是树你看不见吗？'
    '我教了你八百遍了，打死方向盘！你是不是想把车给我开到沟里去？"*  \n\n'
    "---\n"
    "**🗣️ 方言生成指南：**  \n"
    "要生成地道的方言语音，请在 **Target Text** 中直接使用方言词汇和句式，"
    "并在 **Control Instruction** 中描述方言特征。  \n\n"
    "**示例 — 广东话**  \n"
    '`Control Instruction`: *"粤语，中年男性，语气平淡"*  \n'
    '✅ 正确（粤语表达）：*"伙計，唔該一個A餐，凍奶茶少甜！"*  \n'
    '❌ 错误（普通话原文）：*"伙计，麻烦来一个A餐，冻奶茶少甜！"*  \n\n'
    "**示例 — 河南话**  \n"
    '`Control Instruction`: *"河南话，接地气的大叔"*  \n'
    '✅ 正确（河南话表达）：*"恁这是弄啥嘞？晌午吃啥饭？"*  \n'
    '❌ 错误（普通话原文）：*"你这是在干什么呢？中午吃什么饭？"*  \n\n'
    "🤖 **小技巧：** 不知道方言怎么写？可以用豆包、DeepSeek、Kimi 等 AI 助手"
    "将普通话翻译为方言文本，再粘贴到 Target Text 中即可。  \n\n"
)

_I18N_TRANSLATIONS = {
    "en": {
        "reference_audio_label": "🎤 Reference Audio (optional — upload for cloning)",
        "show_prompt_text_label": "🎙️ Ultimate Cloning Mode (transcript-guided cloning)",
        "show_prompt_text_info": "Auto-transcribes reference audio for every vocal nuance reproduced. Control Instruction will be disabled when active.",
        "prompt_text_label": "Transcript of Reference Audio (auto-filled via ASR, editable)",
        "prompt_text_placeholder": "The transcript of your reference audio will appear here …",
        "control_label": "🎛️ Control Instruction (optional — supports Chinese & English)",
        "control_placeholder": "e.g. A warm young woman / 年轻女性，温柔甜美 / Excited and fast-paced",
        "target_text_label": "✍️ Target Text — the content to speak",
        "generate_btn": "🔊 Generate Speech",
        "generated_audio_label": "Generated Audio",
        "advanced_settings_title": "⚙️ Advanced Settings",
        "ref_denoise_label": "Reference audio enhancement",
        "ref_denoise_info": "Apply ZipEnhancer denoising to the reference audio before cloning",
        "normalize_label": "Text normalization",
        "normalize_info": "Normalize numbers, dates, and abbreviations via wetext",
        "cfg_label": "CFG (guidance scale)",
        "cfg_info": "Higher → closer to the prompt / reference; lower → more creative variation",
        "dit_steps_label": "LocDiT flow-matching steps",
        "dit_steps_info": "LocDiT flow-matching steps — more steps → maybe better audio quality, but slower",
        "seed_label": "Seed",
        "seed_info": "Seed used for reproducible generation. Updated with the actual successful seed after generation.",
        "random_seed_label": "Random Seed",
        "random_seed_info": "Generate a new seed before each inference run.",
        "usage_instructions": _USAGE_INSTRUCTIONS_EN,
        "examples_footer": _EXAMPLES_FOOTER_EN,
    },
    "zh-CN": {
        "reference_audio_label": "🎤 参考音频（可选 — 上传后用于克隆）",
        "show_prompt_text_label": "🎙️ 极致克隆模式（基于文本引导的极致克隆）",
        "show_prompt_text_info": "自动识别参考音频文本，完整还原音色、节奏、情感等全部声音细节。开启后 Control Instruction 将暂时禁用",
        "prompt_text_label": "参考音频内容文本（ASR 自动填充，可手动编辑）",
        "prompt_text_placeholder": "参考音频的文字内容将自动识别并显示在此处 …",
        "control_label": "🎛️ Control Instruction（可选 — 支持中英文描述）",
        "control_placeholder": "如：年轻女性，温柔甜美 / A warm young woman / 暴躁老哥，语速飞快",
        "target_text_label": "✍️ Target Text — 要合成的目标文本",
        "generate_btn": "🔊 开始生成",
        "generated_audio_label": "生成结果",
        "advanced_settings_title": "⚙️ 高级设置",
        "ref_denoise_label": "参考音频降噪增强",
        "ref_denoise_info": "克隆前使用 ZipEnhancer 对参考音频进行降噪处理",
        "normalize_label": "文本规范化",
        "normalize_info": "自动规范化数字、日期及缩写（基于 wetext）",
        "cfg_label": "CFG（引导强度）",
        "cfg_info": "数值越高 → 越贴合提示/参考音色；数值越低 → 生成风格更自由",
        "dit_steps_label": "LocDiT 流匹配迭代步数",
        "dit_steps_info": "LocDiT 流匹配生成迭代步数 — 步数越多 → 可能生成更好的音频质量，但速度变慢",
        "usage_instructions": _USAGE_INSTRUCTIONS_ZH,
        "examples_footer": _EXAMPLES_FOOTER_ZH,
    },
    "km": {
        "reference_audio_label": "Reference Audio (optional)",
        "show_prompt_text_label": "Ultimate Cloning Mode",
        "show_prompt_text_info": "Auto-transcribes reference audio for every vocal nuance reproduced.",
        "target_text_label": "Target Text",
        "generate_btn": "Generate Speech",
        "generated_audio_label": "Generated Audio",
        "advanced_settings_title": "Advanced Settings",
        "voice_input_label": "Voice Input",
        "voice_input_btn": "Transcribe Voice to Text",
        "voice_append_label": "Append to existing text",
        "char_counter_label": "Character Count",
        "usage_instructions": _USAGE_INSTRUCTIONS_EN,
        "examples_footer": _EXAMPLES_FOOTER_EN,
    },
    "zh-Hans": None,
    "zh": None,
}
_I18N_TRANSLATIONS["zh-Hans"] = _I18N_TRANSLATIONS["zh-CN"]
_I18N_TRANSLATIONS["zh"] = _I18N_TRANSLATIONS["zh-CN"]

# Voice Presets for S-Voice (Male / Female / Specialty voices)
VOICE_PRESETS = {
    "Default / Custom": "",
    "👨 Man - Deep & Authoritative": "A deep, warm, and authoritative male voice",
    "👨 Man - Young & Energetic": "A young, energetic, and cheerful male voice",
    "👨 Man - Professional News Anchor": "A professional male news anchor with clear diction",
    "👨 Man - Calm & Gentle": "A calm, gentle, and soft male voice",
    "👩 Woman - Warm & Friendly": "A warm, friendly, and gentle young woman's voice",
    "👩 Woman - Professional & Corporate": "A professional and confident corporate female voice",
    "👩 Woman - Soft & Calm": "A soft, quiet, and calming female voice",
    "👩 Woman - News Anchor": "A clear, articulate female news anchor voice",
    "👴 Senior Man - Wise & Mature": "A mature, wise, and deep elderly male voice",
    "👧 Young Girl - Bright & Lively": "A bright, lively, and cute young girl's voice",
}

# Voice Styles & Emotions
VOICE_STYLES = {
    "Standard / Neutral": "",
    "Warm & Friendly": "with a warm and friendly tone",
    "Professional & Articulate": "speaking in a clear, professional tone",
    "Energetic & Excited": "speaking energetically and with excitement",
    "Calm & Relaxed": "speaking softly, calmly, and slowly",
    "Serious & Authoritative": "with a serious and authoritative tone",
    "Soft & Whispering": "in a soft, gentle whisper",
    "Storyteller / Dramatic": "narrating expressively like a storyteller",
    "Fast-Paced & Dynamic": "speaking quickly and dynamically",
}

# Language Sample Texts for Multi-Language Selector
LANGUAGE_SAMPLE_TEXTS = {
    "🇰🇭 Khmer (ខ្មែរ)": "VoxCPM2 គឺជាម៉ូដែលបំប្លែងអត្ថបទទៅជាសំឡេងច្រើនភាសាដ៏ច្នៃប្រឌិតពី ModelBest ដែលត្រូវបានរចនាឡើងដើម្បីបង្កើតសំឡេងដែលមានភាពរស់រវើក និងប្រាកដនិយមបំផុត។",
    "🇺🇸 English": "VoxCPM2 is a creative multilingual TTS model from ModelBest, designed to generate highly realistic speech.",
    "🇨🇳 Chinese (中文)": "VoxCPM2 是来自 ModelBest 的一个富有创意的多语言 TTS 模型，旨在生成高度逼真的语音。",
    "🇯🇵 Japanese (日本語)": "VoxCPM2はModelBestによる多言語TTSモデルであり、非常にリアルな音声を生成するように設計されています。",
    "🇰🇷 Korean (한국어)": "VoxCPM2는 ModelBest의 창의적인 다국어 TTS 모델로, 매우 사실적인 음성을 생성하도록 설계되었습니다.",
    "🇪🇸 Spanish (Español)": "VoxCPM2 es un modelo TTS multilingüe creativo de ModelBest, diseñado para generar voz altamente realista.",
    "🇫🇷 French (Français)": "VoxCPM2 est un modèle TTS multilingue créatif de ModelBest, conçu pour générer une parole extrêmement réaliste.",
    "🇩🇪 German (Deutsch)": "VoxCPM2 ist ein kreatives mehrsprachiges TTS-Modell von ModelBest, das zur Erzeugung hochrealistischer Sprache entwickelt wurde.",
    "🇻🇳 Vietnamese (Tiếng Việt)": "VoxCPM2 là một mô hình TTS đa ngôn ngữ sáng tạo từ ModelBest, được thiết kế để tạo ra giọng nói vô cùng chân thực.",
    "🇹🇭 Thai (ไทย)": "VoxCPM2 เป็นโมเดล TTS สองภาษาเชิงสร้างสรรค์จาก ModelBest ที่ได้รับการออกแบบมาเพื่อสร้างเสียงพูดที่มีความสมจริงสูง",
    "🇷🇺 Russian (Русский)": "VoxCPM2 — это творческая многоязычная модель TTS от ModelBest, разработанная для генерации высокореалистичной речи.",
    "🇸🇦 Arabic (العربية)": "VoxCPM2 هو نموذج TTS متعدد اللغات مبتكر من ModelBest مصمم لإنشاء كلام واقعي للغاية.",
}

# Language Code Mapping for Translation
LANGUAGE_CODE_MAP = {
    "🇰🇭 Khmer (ខ្មែរ)": "km",
    "🇺🇸 English": "en",
    "🇨🇳 Chinese (中文)": "zh-CN",
    "🇯🇵 Japanese (日本語)": "ja",
    "🇰🇷 Korean (한국어)": "ko",
    "🇪🇸 Spanish (Español)": "es",
    "🇫🇷 French (Français)": "fr",
    "🇩🇪 German (Deutsch)": "de",
    "🇻🇳 Vietnamese (Tiếng Việt)": "vi",
    "🇹🇭 Thai (ไทย)": "th",
    "🇷🇺 Russian (Русский)": "ru",
    "🇸🇦 Arabic (العربية)": "ar",
}


def perform_text_translation(text: str, target_lang_choice: str) -> str:
    """Auto-translate text to selected target language choice using deep_translator."""
    if not text or not text.strip():
        return ""
    target_code = LANGUAGE_CODE_MAP.get(target_lang_choice, "en")
    paragraphs = text.split("\n")
    translated_paragraphs = []
    translator = GoogleTranslator(source="auto", target=target_code)

    for p in paragraphs:
        p_clean = p.strip()
        if not p_clean:
            translated_paragraphs.append("")
            continue
        if len(p_clean) > 3500:
            chunks = [p_clean[i : i + 3500] for i in range(0, len(p_clean), 3500)]
            translated_chunks = []
            for c in chunks:
                try:
                    translated_chunks.append(translator.translate(c))
                except Exception as e:
                    logger.warning(f"Translation chunk error: {e}")
                    translated_chunks.append(c)
            translated_paragraphs.append(" ".join(translated_chunks))
        else:
            try:
                translated_paragraphs.append(translator.translate(p_clean))
            except Exception as e:
                logger.warning(f"Translation paragraph error: {e}")
    return "\n".join(translated_paragraphs)


# Add voice input, S-Voice, style and char counter keys to en and zh-CN with defaults
_I18N_TRANSLATIONS["en"].update({
    "voice_input_label": "Voice Input — dictate your target text",
    "voice_input_btn": "Transcribe Voice to Text",
    "voice_append_label": "Append to existing text",
    "char_counter_label": "Character Count",
    "s_voice_label": "🎙️ S-Voice Presets (Male / Female)",
    "voice_style_label": "🎭 Voice Style & Emotion",
    "language_select_label": "🌐 Language Selector & Samples",
})
_I18N_TRANSLATIONS["zh-CN"].update({
    "voice_input_label": "语音输入 — 通过语音填写目标文本",
    "voice_input_btn": "语音转文本",
    "voice_append_label": "追加到现有文本",
    "char_counter_label": "字符计数",
    "s_voice_label": "🎙️ S-Voice 声音预设（男声/女声）",
    "voice_style_label": "🎭 声音风格与情感",
    "language_select_label": "🌐 语言选择与示例",
})

for _d in _I18N_TRANSLATIONS.values():
    if _d is not None:
        for _k, _v in _I18N_TRANSLATIONS["en"].items():
            _d.setdefault(_k, _v)

I18N = gr.I18n(**_I18N_TRANSLATIONS)

DEFAULT_TARGET_TEXT = (
    "VoxCPM2 is a creative multilingual TTS model from ModelBest, " "designed to generate highly realistic speech."
)

# Maximum character limit for the target text input.
MAX_TARGET_TEXT_CHARS = 50000

_CUSTOM_CSS = """
.logo-container {
    text-align: center;
    margin: 0.5rem 0 1rem 0;
}
.logo-container img {
    height: 80px;
    width: auto;
    max-width: 200px;
    display: inline-block;
}

/* Toggle switch style */
.switch-toggle {
    padding: 8px 12px;
    border-radius: 8px;
    background: var(--block-background-fill);
}
.switch-toggle input[type="checkbox"] {
    appearance: none;
    -webkit-appearance: none;
    width: 44px;
    height: 24px;
    background: #ccc;
    border-radius: 12px;
    position: relative;
    cursor: pointer;
    transition: background 0.3s ease;
    flex-shrink: 0;
}
.switch-toggle input[type="checkbox"]::after {
    content: "";
    position: absolute;
    top: 2px;
    left: 2px;
    width: 20px;
    height: 20px;
    background: white;
    border-radius: 50%;
    transition: transform 0.3s ease;
    box-shadow: 0 1px 3px rgba(0,0,0,0.2);
}
.switch-toggle input[type="checkbox"]:checked {
    background: var(--color-accent);
}
.switch-toggle input[type="checkbox"]:checked::after {
    transform: translateX(20px);
}
"""

_APP_THEME = gr.themes.Soft(
    primary_hue="blue",
    secondary_hue="gray",
    neutral_hue="slate",
    font=[gr.themes.GoogleFont("Inter"), "Arial", "sans-serif"],
)


# ---------- Model ----------


class VoxCPMDemo:
    def __init__(self, model_id: str = "openbmb/VoxCPM2", device: str = "auto") -> None:
        self.device = resolve_runtime_device(device, "cuda")
        logger.info(f"Running VoxCPM on device: {self.device}")
        self.optimize = self.device.startswith("cuda")

        self.asr_model_id = "iic/SenseVoiceSmall"
        self.asr_device = "cuda:0" if self.device.startswith("cuda") else "cpu"
        self.asr_model: Optional[AutoModel] = None

        self.voxcpm_model: Optional[voxcpm.VoxCPM] = None
        self._model_id = model_id

    def get_or_load_voxcpm(self) -> voxcpm.VoxCPM:
        if self.voxcpm_model is not None:
            return self.voxcpm_model
        logger.info(f"Loading model: {self._model_id}")
        self.voxcpm_model = voxcpm.VoxCPM.from_pretrained(
            self._model_id,
            optimize=self.optimize,
            device=self.device,
        )
        logger.info("Model loaded successfully.")
        return self.voxcpm_model

    def get_or_load_asr_model(self) -> AutoModel:
        if self.asr_model is not None:
            return self.asr_model
        logger.info(f"Loading ASR model: {self.asr_model_id} on device: {self.asr_device}")
        self.asr_model = AutoModel(
            model=self.asr_model_id,
            disable_update=True,
            log_level="DEBUG",
            device=self.asr_device,
        )
        logger.info("ASR model loaded successfully.")
        return self.asr_model

    def prompt_wav_recognition(self, prompt_wav: Optional[str]) -> str:
        if prompt_wav is None:
            return ""
        res = self.get_or_load_asr_model().generate(
            input=prompt_wav,
            language="auto",
            use_itn=True,
        )
        return res[0]["text"].split("|>")[-1]

    def _build_generate_kwargs(
        self,
        *,
        final_text: str,
        audio_path: Optional[str],
        prompt_text_clean: Optional[str],
        cfg_value_input: float,
        do_normalize: bool,
        denoise: bool,
        inference_timesteps: int = 10,
        seed: Optional[int] = None,
    ) -> dict:
        generate_kwargs = dict(
            text=final_text,
            reference_wav_path=audio_path,
            cfg_value=float(cfg_value_input),
            inference_timesteps=inference_timesteps,
            normalize=do_normalize,
            denoise=denoise,
            seed=seed,
        )
        if prompt_text_clean and audio_path:
            generate_kwargs["prompt_wav_path"] = audio_path
            generate_kwargs["prompt_text"] = prompt_text_clean
        return generate_kwargs

    def generate_tts_audio(
        self,
        text_input: str,
        control_instruction: str = "",
        reference_wav_path_input: Optional[str] = None,
        prompt_text: str = "",
        cfg_value_input: float = 2.0,
        do_normalize: bool = True,
        denoise: bool = True,
        inference_timesteps: int = 10,
        seed: Optional[int] = None,
    ) -> Tuple[int, np.ndarray, Optional[int]]:
        current_model = self.get_or_load_voxcpm()

        text = (text_input or "").strip()
        if len(text) == 0:
            raise ValueError("Please input text to synthesize.")

        if len(text) > MAX_TARGET_TEXT_CHARS:
            logger.warning(
                f"Input text is very long ({len(text)} chars, limit {MAX_TARGET_TEXT_CHARS}). "
                "Generation may be slow or produce unexpected results."
            )

        control = (control_instruction or "").strip()
        control = re.sub(r"[()（）]", "", control).strip()
        final_text = f"({control}){text}" if control else text

        audio_path = reference_wav_path_input if reference_wav_path_input else None
        prompt_text_clean = (prompt_text or "").strip() or None

        if audio_path and prompt_text_clean:
            logger.info(f"[Voice Cloning] prompt_wav + prompt_text + reference_wav")
        elif audio_path:
            logger.info(f"[Voice Control] reference_wav only")
        else:
            logger.info(f"[Voice Design] control: {control[:50] if control else 'None'}...")

        logger.info(f"Generating audio for text: '{final_text[:80]}...' ({len(final_text)} chars)")
        generate_kwargs = self._build_generate_kwargs(
            final_text=final_text,
            audio_path=audio_path,
            prompt_text_clean=prompt_text_clean,
            cfg_value_input=cfg_value_input,
            do_normalize=do_normalize,
            denoise=denoise,
            inference_timesteps=inference_timesteps,
            seed=seed,
        )
        wav = current_model.generate(**generate_kwargs)
        last_successful_seed = getattr(current_model.tts_model, "last_successful_seed", seed)
        return (current_model.tts_model.sample_rate, wav, last_successful_seed)


# ---------- UI ----------


def create_demo_interface(demo: VoxCPMDemo):
    gr.set_static_paths(paths=[Path.cwd().absolute() / "assets"])

    def _coerce_seed(seed_value) -> Optional[int]:
        if seed_value is None or seed_value == "":
            return None
        return int(seed_value)

    def _prepare_seed(use_random_seed: bool, seed_value):
        if use_random_seed:
            return random.randint(0, 2**32 - 1)
        return _coerce_seed(seed_value)

    def _on_random_seed_toggle(checked):
        return gr.update(interactive=not checked)

    def _generate(
        text: str,
        control_instruction: str,
        ref_wav: Optional[str],
        use_prompt_text: bool,
        prompt_text_value: str,
        cfg_value: float,
        do_normalize: bool,
        denoise: bool,
        dit_steps: int,
        seed_value,
    ):
        actual_prompt_text = prompt_text_value.strip() if use_prompt_text else ""
        actual_control = "" if use_prompt_text else control_instruction
        seed = _coerce_seed(seed_value)
        sr, wav_np, last_successful_seed = demo.generate_tts_audio(
            text_input=text,
            control_instruction=actual_control,
            reference_wav_path_input=ref_wav,
            prompt_text=actual_prompt_text,
            cfg_value_input=cfg_value,
            do_normalize=do_normalize,
            denoise=denoise,
            inference_timesteps=int(dit_steps),
            seed=seed,
        )
        return (sr, wav_np), last_successful_seed

    def _on_toggle_instant(checked):
        if checked:
            return (
                gr.update(visible=True, value="", placeholder="Recognizing reference audio..."),
                gr.update(visible=False),
            )
        return (
            gr.update(visible=False),
            gr.update(visible=True, interactive=True),
        )

    def _run_asr_if_needed(checked, audio_path):
        if not checked or not audio_path:
            return gr.update()
        try:
            logger.info("Running ASR on reference audio...")
            asr_text = demo.prompt_wav_recognition(audio_path)
            logger.info(f"ASR result: {asr_text[:60]}...")
            return gr.update(value=asr_text)
        except Exception as e:
            logger.warning(f"ASR recognition failed: {e}")
            return gr.update(value="")

    def _update_char_counter(text_value: str) -> str:
        text = text_value or ""
        char_count = len(text)
        word_count = len(text.split()) if text.strip() else 0
        return f"{char_count:,} chars / ~{word_count:,} words"

    def _voice_to_text(voice_audio_path: Optional[str], append_mode: bool, existing_text: str):
        if voice_audio_path is None:
            raise gr.Error("Please record or upload audio first.")
        try:
            logger.info("Running ASR on voice input audio...")
            asr_text = demo.prompt_wav_recognition(voice_audio_path)
            if not asr_text or not asr_text.strip():
                raise gr.Error("Could not transcribe audio. Please try again with clearer speech.")
            logger.info(f"Voice input ASR result: {asr_text[:80]}...")
            if append_mode and existing_text and existing_text.strip():
                combined = existing_text.rstrip() + " " + asr_text.strip()
                return combined, _update_char_counter(combined)
            return asr_text.strip(), _update_char_counter(asr_text.strip())
        except gr.Error:
            raise
        except Exception as e:
            logger.warning(f"Voice input ASR failed: {e}")
            raise gr.Error(f"Voice transcription failed: {e}")

    def _on_voice_preset_change(voice_preset: str, style_preset: str) -> str:
        base_voice = VOICE_PRESETS.get(voice_preset, "")
        style_desc = VOICE_STYLES.get(style_preset, "")
        if base_voice and style_desc:
            return f"{base_voice}, {style_desc}"
        elif base_voice:
            return base_voice
        elif style_desc:
            return f"A voice {style_desc}"
        return ""

    def _on_language_change(lang_choice: str, current_text: str, auto_translate: bool) -> Tuple[str, str]:
        curr = (current_text or "").strip()
        sample_texts = set(LANGUAGE_SAMPLE_TEXTS.values())
        sample_texts.add(DEFAULT_TARGET_TEXT.strip())

        if not curr or curr in sample_texts:
            new_sample = LANGUAGE_SAMPLE_TEXTS.get(lang_choice, DEFAULT_TARGET_TEXT)
            return new_sample, _update_char_counter(new_sample)

        if auto_translate:
            try:
                logger.info(f"Auto-translating text to target language: {lang_choice}")
                translated = perform_text_translation(current_text, lang_choice)
                return translated, _update_char_counter(translated)
            except Exception as e:
                logger.warning(f"Auto translation failed: {e}")
                return current_text, _update_char_counter(current_text)

        return current_text, _update_char_counter(current_text)

    def _translate_target_text(lang_choice: str, current_text: str) -> Tuple[str, str]:
        curr = (current_text or "").strip()
        if not curr:
            raise gr.Error("Please enter or paste text to translate.")
        try:
            logger.info(f"Translating text to target language: {lang_choice}")
            translated = perform_text_translation(current_text, lang_choice)
            return translated, _update_char_counter(translated)
        except Exception as e:
            logger.warning(f"Translation failed: {e}")
            raise gr.Error(f"Translation failed: {e}")

    def _load_sample_text(lang_choice: str) -> Tuple[str, str]:
        sample_text = LANGUAGE_SAMPLE_TEXTS.get(lang_choice, DEFAULT_TARGET_TEXT)
        return sample_text, _update_char_counter(sample_text)

    def _clear_target_text() -> Tuple[str, str]:
        return "", _update_char_counter("")

    with gr.Blocks(theme=_APP_THEME, css=_CUSTOM_CSS) as interface:
        gr.HTML(
            '<div class="logo-container">'
            '<img src="/gradio_api/file=assets/voxcpm_logo.png" alt="VoxCPM Logo">'
            "</div>"
        )

        with gr.Tabs():

            # ─────────────────────────────────────────────────────────────
            # Tab 1: Generate
            # ─────────────────────────────────────────────────────────────
            with gr.Tab("🎙️ Generate"):
                gr.Markdown(I18N("usage_instructions"))

                with gr.Row():
                    with gr.Column():
                        reference_wav = gr.Audio(
                            sources=["upload", "microphone"],
                            type="filepath",
                            label=I18N("reference_audio_label"),
                        )
                        show_prompt_text = gr.Checkbox(
                            value=False,
                            label=I18N("show_prompt_text_label"),
                            info=I18N("show_prompt_text_info"),
                            elem_classes=["switch-toggle"],
                        )
                        prompt_text = gr.Textbox(
                            value="",
                            label=I18N("prompt_text_label"),
                            placeholder=I18N("prompt_text_placeholder"),
                            lines=2,
                            visible=False,
                        )

                        with gr.Row():
                            s_voice = gr.Dropdown(
                                choices=list(VOICE_PRESETS.keys()),
                                value="Default / Custom",
                                label=I18N("s_voice_label"),
                            )
                            voice_style = gr.Dropdown(
                                choices=list(VOICE_STYLES.keys()),
                                value="Standard / Neutral",
                                label=I18N("voice_style_label"),
                            )

                        control_instruction = gr.Textbox(
                            value="",
                            label=I18N("control_label"),
                            placeholder=I18N("control_placeholder"),
                            lines=2,
                        )

                        with gr.Row():
                            language_select = gr.Dropdown(
                                choices=list(LANGUAGE_SAMPLE_TEXTS.keys()),
                                value="🇺🇸 English",
                                label=I18N("language_select_label"),
                                scale=3,
                            )
                            translate_btn = gr.Button(
                                "🌐 Translate Text",
                                variant="primary",
                                size="sm",
                                scale=1,
                            )
                            load_sample_btn = gr.Button(
                                "📋 Sample",
                                variant="secondary",
                                size="sm",
                                scale=1,
                            )
                            clear_text_btn = gr.Button(
                                "🗑️ Clear",
                                variant="stop",
                                size="sm",
                                scale=1,
                            )

                        auto_translate_toggle = gr.Checkbox(
                            value=True,
                            label="⚡ Auto-translate target text when language selection changes",
                            elem_classes=["switch-toggle"],
                        )

                        text = gr.Textbox(
                            value=DEFAULT_TARGET_TEXT,
                            label=I18N("target_text_label"),
                            lines=8,
                            max_lines=30,
                            max_length=MAX_TARGET_TEXT_CHARS,
                        )
                        char_counter = gr.Textbox(
                            value=_update_char_counter(DEFAULT_TARGET_TEXT),
                            label=I18N("char_counter_label"),
                            interactive=False,
                            max_lines=1,
                        )

                        with gr.Accordion(I18N("voice_input_label"), open=False):
                            voice_input_audio = gr.Audio(
                                sources=["microphone", "upload"],
                                type="filepath",
                                label=I18N("voice_input_label"),
                            )
                            with gr.Row():
                                voice_append_mode = gr.Checkbox(
                                    value=True,
                                    label=I18N("voice_append_label"),
                                    elem_classes=["switch-toggle"],
                                )
                                voice_to_text_btn = gr.Button(
                                    I18N("voice_input_btn"),
                                    variant="secondary",
                                    size="sm",
                                )

                        with gr.Accordion(I18N("advanced_settings_title"), open=False):
                            DoDenoisePromptAudio = gr.Checkbox(
                                value=False,
                                label=I18N("ref_denoise_label"),
                                elem_classes=["switch-toggle"],
                                info=I18N("ref_denoise_info"),
                            )
                            DoNormalizeText = gr.Checkbox(
                                value=False,
                                label=I18N("normalize_label"),
                                elem_classes=["switch-toggle"],
                                info=I18N("normalize_info"),
                            )
                            cfg_value = gr.Slider(
                                minimum=1.0,
                                maximum=3.0,
                                value=2.0,
                                step=0.1,
                                label=I18N("cfg_label"),
                                info=I18N("cfg_info"),
                            )
                            dit_steps = gr.Slider(
                                minimum=1,
                                maximum=50,
                                value=10,
                                step=1,
                                label=I18N("dit_steps_label"),
                                info=I18N("dit_steps_info"),
                            )
                            with gr.Row():
                                seed_value = gr.Number(
                                    value=random.randint(0, 2**32 - 1),
                                    precision=0,
                                    label=I18N("seed_label"),
                                    info=I18N("seed_info"),
                                    interactive=False,
                                )
                                random_seed = gr.Checkbox(
                                    value=True,
                                    label=I18N("random_seed_label"),
                                    elem_classes=["switch-toggle"],
                                    info=I18N("random_seed_info"),
                                )

                        run_btn = gr.Button(I18N("generate_btn"), variant="primary", size="lg")

                    with gr.Column():
                        audio_output = gr.Audio(label=I18N("generated_audio_label"))
                        gr.Markdown(I18N("examples_footer"))

                # Generate Tab — Event Wiring
                s_voice.change(
                    fn=_on_voice_preset_change,
                    inputs=[s_voice, voice_style],
                    outputs=[control_instruction],
                    show_progress=False,
                )
                voice_style.change(
                    fn=_on_voice_preset_change,
                    inputs=[s_voice, voice_style],
                    outputs=[control_instruction],
                    show_progress=False,
                )
                language_select.change(
                    fn=_on_language_change,
                    inputs=[language_select, text, auto_translate_toggle],
                    outputs=[text, char_counter],
                    show_progress=True,
                )
                translate_btn.click(
                    fn=_translate_target_text,
                    inputs=[language_select, text],
                    outputs=[text, char_counter],
                    show_progress=True,
                )
                load_sample_btn.click(
                    fn=_load_sample_text,
                    inputs=[language_select],
                    outputs=[text, char_counter],
                    show_progress=False,
                )
                clear_text_btn.click(
                    fn=_clear_target_text,
                    inputs=[],
                    outputs=[text, char_counter],
                    show_progress=False,
                )
                text.change(
                    fn=_update_char_counter,
                    inputs=[text],
                    outputs=[char_counter],
                    show_progress=False,
                )
                voice_to_text_btn.click(
                    fn=_voice_to_text,
                    inputs=[voice_input_audio, voice_append_mode, text],
                    outputs=[text, char_counter],
                    show_progress=True,
                )
                show_prompt_text.change(
                    fn=_on_toggle_instant,
                    inputs=[show_prompt_text],
                    outputs=[prompt_text, control_instruction],
                ).then(
                    fn=_run_asr_if_needed,
                    inputs=[show_prompt_text, reference_wav],
                    outputs=[prompt_text],
                )
                random_seed.change(
                    fn=_on_random_seed_toggle,
                    inputs=[random_seed],
                    outputs=[seed_value],
                )
                run_btn.click(
                    fn=_prepare_seed,
                    inputs=[random_seed, seed_value],
                    outputs=[seed_value],
                    show_progress=False,
                ).then(
                    fn=_generate,
                    inputs=[
                        text,
                        control_instruction,
                        reference_wav,
                        show_prompt_text,
                        prompt_text,
                        cfg_value,
                        DoNormalizeText,
                        DoDenoisePromptAudio,
                        dit_steps,
                        seed_value,
                    ],
                    outputs=[audio_output, seed_value],
                    show_progress=True,
                    api_name="generate",
                )

            # ─────────────────────────────────────────────────────────────
            # Tab 2: Voice Library
            # ─────────────────────────────────────────────────────────────
            with gr.Tab("🎭 Voice Library"):
                gr.Markdown(
                    "## 🎭 Voice Library\n"
                    "Create and save reusable voice profiles for characters, narrators, and voiceovers. "
                    "Saved profiles can be assigned in **📽️ Script Studio**."
                )

                lib_edit_state = gr.State(value=None)  # holds profile ID being edited

                with gr.Row():
                    with gr.Column(scale=1):
                        lib_form_title = gr.Markdown("### ➕ Create New Profile")
                        lib_name = gr.Textbox(
                            label="Character / Voice Name",
                            placeholder="e.g. Selena, Narrator, VO, Hero",
                        )
                        lib_desc = gr.Textbox(
                            label="Description (optional)",
                            placeholder="e.g. Warm teacher in her 30s",
                            lines=2,
                        )
                        with gr.Row():
                            lib_s_voice = gr.Dropdown(
                                choices=list(VOICE_PRESETS.keys()),
                                value="Default / Custom",
                                label="🎙️ S-Voice Preset",
                            )
                            lib_voice_style = gr.Dropdown(
                                choices=list(VOICE_STYLES.keys()),
                                value="Standard / Neutral",
                                label="🎭 Voice Style",
                            )
                        lib_control = gr.Textbox(
                            label="Control Instruction",
                            placeholder="e.g. A warm, friendly woman in her 30s, speaking gently",
                            lines=2,
                        )
                        lib_ref_audio = gr.Audio(
                            sources=["upload", "microphone"],
                            type="filepath",
                            label="🎤 Reference Audio (optional — for voice cloning)",
                        )
                        with gr.Row():
                            lib_cfg = gr.Slider(minimum=1.0, maximum=3.0, value=2.0, step=0.1, label="CFG", scale=2)
                            lib_steps = gr.Slider(minimum=1, maximum=20, value=10, step=1, label="Steps", scale=2)
                        lib_test_text = gr.Textbox(
                            value="Hello, this is my voice. How does it sound?",
                            label="Test Text",
                            lines=2,
                        )
                        with gr.Row():
                            lib_preview_btn = gr.Button("▶ Preview Voice", variant="secondary")
                            lib_save_btn = gr.Button("💾 Save New Profile", variant="primary")
                        lib_new_btn = gr.Button("🆕 Clear Form / New Profile", variant="secondary", size="sm")
                        lib_preview_audio = gr.Audio(label="Preview", interactive=False)
                        lib_save_status = gr.Textbox(label="Status", interactive=False, max_lines=1)

                    with gr.Column(scale=1):
                        gr.Markdown("### 📚 Saved Voice Profiles")
                        lib_profiles_display = gr.Dataframe(
                            headers=["Name", "Description", "Has Ref Audio", "ID (first 8)"],
                            datatype=["str", "str", "bool", "str"],
                            label="Voice Profiles",
                            interactive=False,
                            wrap=True,
                        )
                        lib_refresh_btn = gr.Button("🔄 Refresh List", size="sm")

                        gr.Markdown("#### ✏️ Edit Profile")
                        gr.Markdown("Copy an ID from the table above, click Load — the form fills automatically. Edit and click **Update Profile**.")
                        lib_edit_input = gr.Textbox(
                            label="Profile ID to edit",
                            placeholder="e.g. 498a8059",
                        )
                        lib_load_edit_btn = gr.Button("✏️ Load Profile to Edit", variant="primary", size="sm")
                        lib_edit_load_status = gr.Textbox(label="Load Status", interactive=False, max_lines=1)

                        gr.Markdown("#### 🗑️ Delete Profile")
                        lib_delete_id = gr.Textbox(
                            label="Profile name OR ID to delete",
                            placeholder="e.g. Narrator  or  a1b2c3d4",
                        )
                        lib_delete_btn = gr.Button("🗑️ Delete Profile", variant="stop", size="sm")
                        lib_delete_status = gr.Textbox(label="Delete Status", interactive=False, max_lines=1)

                # Voice Library — helpers & wiring
                def _lib_load_profiles():
                    store = get_profile_store()
                    profiles = store.list_all()
                    return [[p.name, p.description, p.has_reference_audio, p.id[:8]] for p in profiles]

                def _lib_preset_change(preset, style):
                    base = VOICE_PRESETS.get(preset, "")
                    sty = VOICE_STYLES.get(style, "")
                    if base and sty:
                        return f"{base}, {sty}"
                    return base or (f"A voice {sty}" if sty else "")

                def _lib_preview(control, ref_audio, test_text, cfg, steps):
                    if not (test_text or "").strip():
                        raise gr.Error("Please enter test text.")
                    sr, wav, _ = demo.generate_tts_audio(
                        text_input=test_text,
                        control_instruction=control,
                        reference_wav_path_input=ref_audio,
                        cfg_value_input=cfg,
                        inference_timesteps=int(steps),
                    )
                    return (sr, wav)

                def _lib_load_for_edit(pid_short):
                    """Load an existing profile into the form for editing."""
                    if not (pid_short or "").strip():
                        return (gr.update(),) * 8 + (None, "❌ Enter a Profile ID first.")
                    store = get_profile_store()
                    for p in store.list_all():
                        if p.id[:8] == pid_short.strip() or p.id == pid_short.strip():
                            ref_audio_path = store.audio_path(p.id)
                            return (
                                p.name,
                                p.description,
                                p.control_instruction,
                                p.voice_preset,
                                p.voice_style,
                                p.cfg_value,
                                p.inference_timesteps,
                                ref_audio_path,
                                p.id,   # set edit state
                                f"✅ Loaded: {p.name} [{p.id[:8]}] — edit the fields and click Update Profile",
                            )
                    return (gr.update(),) * 8 + (None, f"❌ Profile ID not found: {pid_short.strip()}")

                def _lib_clear_form():
                    """Reset form to blank New Profile mode."""
                    return (
                        "",       # name
                        "",       # desc
                        "",       # control
                        "Default / Custom",   # preset
                        "Standard / Neutral", # style
                        2.0,      # cfg
                        10,       # steps
                        None,     # ref audio
                        None,     # edit state → None means create mode
                        "",       # save status
                        gr.update(value="💾 Save New Profile"),
                        "### ➕ Create New Profile",
                    )

                def _lib_save(name, desc, control, ref_audio, preset, style, cfg, steps, edit_id):
                    if not (name or "").strip():
                        return "❌ Please enter a character name.", _lib_load_profiles(), edit_id, gr.update()
                    store = get_profile_store()

                    if edit_id:
                        # Update existing profile
                        existing = store.load(edit_id)
                        if existing:
                            existing.name = name.strip()
                            existing.description = (desc or "").strip()
                            existing.control_instruction = (control or "").strip()
                            existing.voice_preset = preset
                            existing.voice_style = style
                            existing.cfg_value = float(cfg)
                            existing.inference_timesteps = int(steps)
                            # Only update audio if a new file was provided and differs from stored
                            stored_audio = store.audio_path(existing.id)
                            new_audio = ref_audio if (ref_audio and ref_audio != stored_audio) else None
                            store.save(existing, audio_src=new_audio)
                            return (
                                f"✅ Updated: {existing.name} [{existing.id[:8]}]",
                                _lib_load_profiles(),
                                edit_id,
                                gr.update(value="💾 Update Profile"),
                            )
                        return "❌ Profile not found — it may have been deleted.", _lib_load_profiles(), None, gr.update(value="💾 Save New Profile")

                    # Create new profile
                    profile = VoiceProfile.create(
                        name=name.strip(),
                        description=(desc or "").strip(),
                        control_instruction=(control or "").strip(),
                        voice_preset=preset,
                        voice_style=style,
                        cfg_value=float(cfg),
                        inference_timesteps=int(steps),
                    )
                    store.save(profile, audio_src=ref_audio)
                    return f"✅ Saved: {profile.name} [{profile.id[:8]}]", _lib_load_profiles(), None, gr.update()

                def _lib_delete(pid_short):
                    query = (pid_short or "").strip()
                    if not query:
                        return "❌ Enter a profile name or ID first."
                    store = get_profile_store()
                    for p in store.list_all():
                        # match by full ID, first-8 ID, or exact name (case-insensitive)
                        if (p.id == query or p.id[:8] == query
                                or p.name.lower() == query.lower()):
                            store.delete(p.id)
                            return f"✅ Deleted: {p.name} [{p.id[:8]}]"
                    return f"❌ Not found — try the exact name or ID: '{query}'"

                lib_s_voice.change(
                    fn=_lib_preset_change,
                    inputs=[lib_s_voice, lib_voice_style],
                    outputs=[lib_control],
                )
                lib_voice_style.change(
                    fn=_lib_preset_change,
                    inputs=[lib_s_voice, lib_voice_style],
                    outputs=[lib_control],
                )
                lib_preview_btn.click(
                    fn=_lib_preview,
                    inputs=[lib_control, lib_ref_audio, lib_test_text, lib_cfg, lib_steps],
                    outputs=[lib_preview_audio],
                    show_progress=True,
                )
                lib_save_btn.click(
                    fn=_lib_save,
                    inputs=[lib_name, lib_desc, lib_control, lib_ref_audio, lib_s_voice, lib_voice_style, lib_cfg, lib_steps, lib_edit_state],
                    outputs=[lib_save_status, lib_profiles_display, lib_edit_state, lib_save_btn],
                    show_progress=True,
                )
                lib_load_edit_btn.click(
                    fn=_lib_load_for_edit,
                    inputs=[lib_edit_input],
                    outputs=[
                        lib_name, lib_desc, lib_control,
                        lib_s_voice, lib_voice_style, lib_cfg, lib_steps,
                        lib_ref_audio,
                        lib_edit_state,
                        lib_edit_load_status,
                    ],
                ).then(
                    fn=lambda eid: (
                        gr.update(value="💾 Update Profile") if eid else gr.update(value="💾 Save New Profile"),
                        "### ✏️ Editing Profile" if eid else "### ➕ Create New Profile",
                    ),
                    inputs=[lib_edit_state],
                    outputs=[lib_save_btn, lib_form_title],
                )
                lib_new_btn.click(
                    fn=_lib_clear_form,
                    outputs=[
                        lib_name, lib_desc, lib_control,
                        lib_s_voice, lib_voice_style, lib_cfg, lib_steps,
                        lib_ref_audio,
                        lib_edit_state,
                        lib_save_status,
                        lib_save_btn,
                        lib_form_title,
                    ],
                )
                lib_refresh_btn.click(fn=_lib_load_profiles, outputs=[lib_profiles_display])
                lib_delete_btn.click(
                    fn=_lib_delete,
                    inputs=[lib_delete_id],
                    outputs=[lib_delete_status],
                ).then(fn=_lib_load_profiles, outputs=[lib_profiles_display])
                interface.load(fn=_lib_load_profiles, outputs=[lib_profiles_display])

            # ─────────────────────────────────────────────────────────────
            # Tab 3: Script Studio
            # ─────────────────────────────────────────────────────────────
            with gr.Tab("📽️ Script Studio"):
                gr.Markdown(
                    "## 📽️ Script Studio — Multi-Character Voice Generation\n\n"
                    "Write your script with `[CharacterName]` tags. Each character is assigned a voice "
                    "from your **Voice Library**. Untagged lines are treated as *Narrator*.\n\n"
                    "**Script format:**\n"
                    "```\n"
                    "# Scene 1: The Kitchen\n"
                    "[Narrator] Selena smiled warmly, placing her backpack on the desk.\n"
                    "[Selena] That is what counting is all about, Koda.\n"
                    "[Koda] Ready!\n"
                    "[VO] Brought to you by VoxCPM.\n"
                    "```"
                )

                with gr.Row():
                    with gr.Column(scale=1):
                        studio_theme = gr.Dropdown(
                            choices=THEMES,
                            value="default",
                            label="🎬 Story Theme — controls silence gaps between lines",
                            info="drama=longer pauses · action=fast paced · commercial=tight · children=gentle",
                        )
                        studio_script = gr.Textbox(
                            label="📝 Script",
                            placeholder=(
                                "# Scene 1: Introduction\n"
                                "[Narrator] The story begins on a quiet morning.\n"
                                "[Character A] Good morning! How are you today?\n"
                                "[Character B] I am wonderful, thank you!\n"
                                "[VO] This product changes everything."
                            ),
                            lines=15,
                            max_lines=200,
                        )
                        studio_parse_btn = gr.Button("🔍 Parse Script — Detect Characters", variant="secondary")
                        studio_parse_status = gr.Textbox(
                            label="Detected Characters", interactive=False, max_lines=3
                        )

                    with gr.Column(scale=1):
                        gr.Markdown(
                            "### 🎭 Assign Voices to Characters\n"
                            "*Click **Parse Script** first, then pick a saved voice profile for each character.*"
                        )

                        # 8 character assignment slots
                        _NUM_SLOTS = 8
                        char_labels = []
                        char_profiles = []
                        for i in range(_NUM_SLOTS):
                            with gr.Row():
                                _lbl = gr.Textbox(
                                    label=f"Character {i + 1}",
                                    interactive=False,
                                    scale=1,
                                    placeholder="(auto-filled after parse)",
                                )
                                _prof = gr.Dropdown(
                                    choices=["(No voice — use default)"],
                                    value="(No voice — use default)",
                                    label="Voice Profile",
                                    scale=2,
                                )
                            char_labels.append(_lbl)
                            char_profiles.append(_prof)

                        studio_generate_btn = gr.Button(
                            "🎬 Generate Full Script Audio", variant="primary", size="lg"
                        )
                        studio_progress = gr.Textbox(
                            label="Generation Log", interactive=False, lines=6
                        )
                        studio_output = gr.Audio(label="🔊 Assembled Audio", interactive=False)
                        studio_download_info = gr.Textbox(
                            label="Saved to", interactive=False, max_lines=1
                        )
                        with gr.Row():
                            studio_zip_file = gr.File(
                                label="⬇️ Download ZIP (all clips + assembled WAV + SRT)",
                                interactive=False,
                                visible=False,
                            )
                            studio_srt_file = gr.File(
                                label="📄 Download SRT Subtitles",
                                interactive=False,
                                visible=False,
                            )

                # Script Studio — helpers & wiring
                def _studio_parse(script_text, theme):
                    if not (script_text or "").strip():
                        status = "❌ Please enter a script first."
                        return [""] * _NUM_SLOTS + [gr.update(choices=["(No voice — use default)"], value="(No voice — use default)")] * _NUM_SLOTS + [status]

                    lines = parse_script(script_text, theme=theme)
                    chars = get_characters(lines)
                    store = get_profile_store()
                    profile_choices = ["(No voice — use default)"] + store.display_names()

                    labels = [""] * _NUM_SLOTS
                    for i, c in enumerate(chars[:_NUM_SLOTS]):
                        labels[i] = c

                    status = f"✅ Found {len(chars)} character(s): {', '.join(chars[:_NUM_SLOTS])}"
                    if len(chars) > _NUM_SLOTS:
                        status += f" (+{len(chars) - _NUM_SLOTS} more — only first {_NUM_SLOTS} shown)"

                    label_updates = list(labels)
                    profile_updates = [
                        gr.update(choices=profile_choices, value="(No voice — use default)")
                        for _ in range(_NUM_SLOTS)
                    ]
                    return label_updates + profile_updates + [status]

                def _studio_generate(script_text, theme, *slot_values, progress=gr.Progress()):
                    if not (script_text or "").strip():
                        raise gr.Error("Please enter a script.")

                    labels = list(slot_values[:_NUM_SLOTS])
                    profiles_selected = list(slot_values[_NUM_SLOTS:_NUM_SLOTS * 2])

                    store = get_profile_store()
                    char_profile_map = {}
                    for label, prof_display in zip(labels, profiles_selected):
                        if label and prof_display and prof_display != "(No voice — use default)":
                            profile = store.find_by_display(prof_display)
                            if profile:
                                char_profile_map[label] = profile

                    lines = parse_script(script_text, theme=theme)
                    if not lines:
                        raise gr.Error("No dialogue lines found in script.")

                    out_dir = Path("data/outputs")
                    out_dir.mkdir(parents=True, exist_ok=True)
                    run_id = str(_uuid.uuid4())[:8]
                    clips_dir = out_dir / f"clips_{run_id}"
                    clips_dir.mkdir(exist_ok=True)

                    clips = []
                    clip_paths = []
                    log_lines = []
                    sr = 22050

                    for i, line in enumerate(lines):
                        progress(i / len(lines), desc=f"[{line.character}] line {i + 1}/{len(lines)}")
                        profile = char_profile_map.get(line.character)
                        ctrl = profile.control_instruction if profile else ""
                        ref_audio = store.audio_path(profile.id) if (profile and profile.has_reference_audio) else None
                        try:
                            sr, wav, seed = demo.generate_tts_audio(
                                text_input=line.text,
                                control_instruction=ctrl,
                                reference_wav_path_input=ref_audio,
                                cfg_value_input=profile.cfg_value if profile else 2.0,
                                inference_timesteps=int(profile.inference_timesteps if profile else 10),
                            )
                            # save individual clip
                            safe_char = re.sub(r"[^\w]", "_", line.character)
                            clip_path = clips_dir / f"{i + 1:03d}_{safe_char}.wav"
                            save_wav_file(wav, sr, str(clip_path))
                            clip_paths.append((clip_path, line.character, line.text))
                            clips.append((wav, line.gap_after))
                            log_lines.append(f"✅ [{line.character}] {line.text[:55]}...")
                        except Exception as e:
                            log_lines.append(f"❌ [{line.character}] Error: {e}")
                            clips.append((np.zeros(int(0.5 * sr), dtype=np.float32), line.gap_after))
                            clip_paths.append((None, line.character, line.text))

                    progress(1.0, desc="Assembling · building ZIP · generating SRT...")

                    # assemble with timings for SRT
                    assembled, timings = assemble_with_timings(clips, sr)
                    assembled_path = out_dir / f"assembled_{run_id}.wav"
                    save_wav_file(assembled, sr, str(assembled_path))

                    # generate SRT — only for lines that succeeded (have a clip path)
                    srt_chars, srt_texts, srt_times = [], [], []
                    timing_idx = 0
                    for (cp, char, text), timing in zip(clip_paths, timings):
                        if cp is not None:
                            srt_chars.append(char)
                            srt_texts.append(text)
                            srt_times.append(timing)
                    srt_content = generate_srt(srt_chars, srt_texts, srt_times)
                    srt_path = out_dir / f"subtitles_{run_id}.srt"
                    srt_path.write_text(srt_content, encoding="utf-8")

                    # build ZIP
                    zip_path = out_dir / f"script_{run_id}.zip"
                    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                        zf.write(assembled_path, "assembled.wav")
                        zf.write(srt_path, "subtitles.srt")
                        for cp, char, _ in clip_paths:
                            if cp and cp.exists():
                                zf.write(cp, f"clips/{cp.name}")

                    duration = len(assembled) / sr
                    log_text = "\n".join(log_lines[-20:])
                    log_text += f"\n\n⏱️ {duration:.1f}s total · {len(lines)} lines · ZIP + SRT ready"

                    return (
                        log_text,
                        (sr, assembled),
                        str(assembled_path),
                        gr.update(value=str(zip_path), visible=True),
                        gr.update(value=str(srt_path), visible=True),
                    )

                # Wire parse
                parse_outputs = char_labels + char_profiles + [studio_parse_status]
                studio_parse_btn.click(
                    fn=_studio_parse,
                    inputs=[studio_script, studio_theme],
                    outputs=parse_outputs,
                    show_progress=True,
                )

                # Wire generate
                generate_inputs = [studio_script, studio_theme] + char_labels + char_profiles
                studio_generate_btn.click(
                    fn=_studio_generate,
                    inputs=generate_inputs,
                    outputs=[studio_progress, studio_output, studio_download_info, studio_zip_file, studio_srt_file],
                    show_progress=True,
                )

    return interface


def run_demo(
    server_name: str = "0.0.0.0",
    server_port: int = 8808,
    show_error: bool = True,
    model_id: str = "openbmb/VoxCPM2",
    device: str = "auto",
):
    demo = VoxCPMDemo(model_id=model_id, device=device)
    interface = create_demo_interface(demo)
    interface.queue(max_size=10, default_concurrency_limit=1).launch(
        server_name=server_name,
        server_port=server_port,
        show_error=show_error,
        i18n=I18N,
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--model-id",
        type=str,
        default="openbmb/VoxCPM2",
        help="Local path or HuggingFace repo ID (default: openbmb/VoxCPM2)",
    )
    parser.add_argument("--port", type=int, default=8808, help="Server port")
    parser.add_argument(
        "--host",
        type=str,
        default="0.0.0.0",
        help="Bind address. Use 127.0.0.1 to restrict access to the local machine; "
             "the default 0.0.0.0 exposes the unauthenticated UI/API to the network (default: 0.0.0.0)",
    )
    parser.add_argument(
        "--device",
        type=str,
        default="auto",
        help="Runtime device: auto, cpu, mps, cuda, or cuda:N (default: auto)",
    )
    args = parser.parse_args()
    run_demo(
        model_id=args.model_id,
        server_name=args.host,
        server_port=args.port,
        device=args.device,
    )
import time; time.sleep(86400)
