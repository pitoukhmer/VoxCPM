# some functions are copied from https://github.com/FunAudioLLM/CosyVoice/blob/main/cosyvoice/utils/frontend_utils.py
import re
import regex
import inflect
from wetext import Normalizer

chinese_char_pattern = re.compile(r"[\u4e00-\u9fff]+")
khmer_char_pattern = re.compile(r"[\u1780-\u17FF]+")


# whether contain chinese character
def contains_chinese(text):
    return bool(chinese_char_pattern.search(text))


# whether contain khmer character
def contains_khmer(text):
    return bool(khmer_char_pattern.search(text))


# replace special symbol
def replace_corner_mark(text):
    text = text.replace("²", "平方")
    text = text.replace("³", "立方")
    text = text.replace("√", "根号")
    text = text.replace("≈", "约等于")
    text = text.replace("<", "小于")
    return text


# remove meaningless symbol
def remove_bracket(text):
    text = text.replace("（", " ").replace("）", " ")
    text = text.replace("【", " ").replace("】", " ")
    text = text.replace("`", "").replace("`", "")
    text = text.replace("——", " ")
    return text


# spell Arabic numerals
def spell_out_number(text: str, inflect_parser):
    new_text = []
    st = None
    for i, c in enumerate(text):
        if not c.isdigit():
            if st is not None:
                num_str = inflect_parser.number_to_words(text[st:i])
                new_text.append(num_str)
                st = None
            new_text.append(c)
        else:
            if st is None:
                st = i
    if st is not None and st < len(text):
        num_str = inflect_parser.number_to_words(text[st:])
        new_text.append(num_str)
    return "".join(new_text)


# split paragrah logic：
# 1. per sentence max len token_max_n, min len token_min_n, merge if last sentence len less than merge_len
# 2. cal sentence len according to lang
# 3. split sentence according to puncatation
def split_paragraph(text: str, tokenize, lang="zh", token_max_n=80, token_min_n=60, merge_len=20, comma_split=False):
    def calc_utt_length(_text: str):
        if lang in ("zh", "km"):
            return len(_text)
        else:
            return len(tokenize(_text))

    def should_merge(_text: str):
        if lang in ("zh", "km"):
            return len(_text) < merge_len
        else:
            return len(tokenize(_text)) < merge_len

    if lang == "km":
        # Khmer punctuation: \u17D4 (khan / period), \u17D5 (bariyoosan / full stop),
        # plus common ASCII punctuation used in Khmer text
        pounc = ["\u17D4", "\u17D5", "?", "!", ";", ".", "\u17D6"]
    elif lang == "zh":
        pounc = ["\u3002", "\uff1f", "\uff01", "\uff1b", "\uff1a", "\u3001", ".", "?", "!", ";"]
    else:
        pounc = [".", "?", "!", ";", ":"]
    if comma_split:
        pounc.extend(["，", ","])
    st = 0
    utts = []
    for i, c in enumerate(text):
        if c in pounc:
            if len(text[st:i]) > 0:
                utts.append(text[st:i] + c)
            if i + 1 < len(text) and text[i + 1] in ['"', "”"]:
                tmp = utts.pop(-1)
                utts.append(tmp + text[i + 1])
                st = i + 2
            else:
                st = i + 1
    if len(utts) == 0:
        if lang == "km":
            utts.append(text + "\u17D4")
        elif lang == "zh":
            utts.append(text + "\u3002")
        else:
            utts.append(text + ".")
    final_utts = []
    cur_utt = ""
    for utt in utts:
        if calc_utt_length(cur_utt + utt) > token_max_n and calc_utt_length(cur_utt) > token_min_n:
            final_utts.append(cur_utt)
            cur_utt = ""
        cur_utt = cur_utt + utt
    if len(cur_utt) > 0:
        if should_merge(cur_utt) and len(final_utts) != 0:
            final_utts[-1] = final_utts[-1] + cur_utt
        else:
            final_utts.append(cur_utt)

    return final_utts


# remove blank between chinese character
def replace_blank(text: str):
    out_str = []
    for i, c in enumerate(text):
        if c == " ":
            if (text[i + 1].isascii() and text[i + 1] != " ") and (text[i - 1].isascii() and text[i - 1] != " "):
                out_str.append(c)
        else:
            out_str.append(c)
    return "".join(out_str)


def clean_markdown(md_text: str) -> str:
    # 去除代码块 ``` ```（包括多行）
    md_text = re.sub(r"```.*?```", "", md_text, flags=re.DOTALL)

    # 去除内联代码 `code`
    md_text = re.sub(r"`[^`]*`", "", md_text)

    # 去除图片语法 ![alt](url)
    md_text = re.sub(r"!\[[^\]]*\]\([^\)]+\)", "", md_text)

    # 去除链接但保留文本 [text](url) -> text
    md_text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", md_text)

    # 替换无序列表符号
    md_text = re.sub(r"^(\s*)-\s+", r"\1", md_text, flags=re.MULTILINE)

    # 去除HTML标签
    md_text = re.sub(r"<[^>]+>", "", md_text)

    # 去除标题符号（#）
    md_text = re.sub(r"^#{1,6}\s*", "", md_text, flags=re.MULTILINE)

    # 去除多余空格和空行
    md_text = re.sub(r"\n\s*\n", "\n", md_text)  # 多余空行
    md_text = md_text.strip()

    return md_text


def clean_text(text):
    # 去除 Markdown 语法
    text = clean_markdown(text)
    # 匹配并移除表情符号
    text = regex.compile(r"\p{Emoji_Presentation}|\p{Emoji}\uFE0F", flags=regex.UNICODE).sub("", text)
    # 去除换行符
    text = text.replace("\n", " ")
    text = text.replace("\t", " ")
    text = text.replace("“", '"').replace("”", '"')
    return text


class TextNormalizer:
    def __init__(self, tokenizer=None, km_segment=False):
        self.tokenizer = tokenizer
        # Whether to insert word-boundary markers for Khmer (opt-in; see
        # khmer_frontend.segment_words for the prosody trade-off).
        self.km_segment = km_segment
        self.zh_tn_model = Normalizer(lang="zh", operator="tn", remove_erhua=True)
        self.en_tn_model = Normalizer(lang="en", operator="tn")
        self.inflect_parser = inflect.engine()

    def normalize(self, text, split=False):
        # 去除 Markdown 语法，去除表情符号，去除换行符
        # Detect language: Khmer > Chinese > English
        if contains_khmer(text):
            lang = "km"
        elif contains_chinese(text):
            lang = "zh"
        else:
            lang = "en"
        text = clean_text(text)
        if lang == "km":
            # Khmer is not supported by the wetext normalizer; use the dedicated
            # Khmer frontend for number/symbol verbalization (+ optional word
            # segmentation). clean_text already stripped markdown/emoji above.
            from .khmer_frontend import normalize_khmer

            text = normalize_khmer(text, segment=self.km_segment)
        elif lang == "zh":
            text = text.replace(
                "=", "\u7b49\u4e8e"
            )  # \u4fee\u590d \u201c550 + 320 \u7b49\u4e8e 870 \u5343\u5361\u3002\u201d \u88ab\u9519\u8bef\u6b63\u5219\u4e3a \u201c\u4e94\u767e\u4e94\u5341\u52a0\u4e09\u767e\u4e8c\u5341\u7b49\u4e8e\u516b\u4e03\u5341\u5343\u5361.\u201d
            if re.search(r"([\d$%^*_+\u2265\u2264\u2260\u00d7\u00f7?=])", text):  # \u907f\u514d \u82f1\u6587\u8fde\u5b57\u7b26\u88ab\u9519\u8bef\u6b63\u5219\u4e3a\u51cf
                text = re.sub(r"(?<=[a-zA-Z0-9])-(?=\d)", " - ", text)  # \u4fee\u590d x-2 \u88ab\u6b63\u5219\u4e3a x\u8d1f2
            text = self.zh_tn_model.normalize(text)
            text = replace_blank(text)
            text = replace_corner_mark(text)
            text = remove_bracket(text)
        else:
            text = self.en_tn_model.normalize(text)
            text = spell_out_number(text, self.inflect_parser)
        if split is False:
            return text
