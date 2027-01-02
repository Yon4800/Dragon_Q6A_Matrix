import asyncio
import json
import os
import random
import re
import tempfile
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import schedule
from dotenv import load_dotenv
from google import genai
from google.genai import types

from matrix_client import (
    MatrixClient,
    ProcessedStore,
    choose_topic_reaction,
    enforce_max_length,
    strip_mentions_from_text,
)

load_dotenv()

MATRIX_HOMESERVER = os.getenv("MATRIX_HOMESERVER", "")
MATRIX_ACCESS_TOKEN = os.getenv("MATRIX_ACCESS_TOKEN", "")
MATRIX_USER_ID = os.getenv("MATRIX_USER_ID", "")
MATRIX_PASSWORD = os.getenv("MATRIX_PASSWORD", "")
MATRIX_POST_ROOMS = [
    r.strip() for r in os.getenv("MATRIX_POST_ROOMS", "").split(",") if r.strip()
]
AUTO_JOIN_INVITE = os.getenv("AUTO_JOIN_INVITE", "true").lower() in ("1", "true", "yes")
IGNORE_BOT_ACCOUNTS = os.getenv("IGNORE_BOT_ACCOUNTS", "true").lower() in ("1", "true", "yes")
IGNORE_USERS = {
    "@lab:matrix.c30.jp",
    *{u.strip().lower() for u in os.getenv("IGNORE_USERS", "").split(",") if u.strip()},
}

APIKEY = os.getenv("APIKEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
GEMINI_THINKING_LEVEL = os.getenv("GEMINI_THINKING_LEVEL", "").strip().lower()
FALLBACK_MODELS = [GEMINI_MODEL, "gemini-2.5-flash", "gemini-2.0-flash"]

try:
    MAX_RESPONSE_CHARS = max(20, int(os.getenv("MAX_RESPONSE_CHARS", "200")))
except ValueError:
    MAX_RESPONSE_CHARS = 200
BOT_NAME = "Radxa_Dragon_Q6A"

BOT_USER_IDS = {
    "OrangePi_4_Pro": os.getenv("BOT_USER_OPI4PRO", ""),
    "Yon_Rock_Pi_S": os.getenv("BOT_USER_ROCKPIS", ""),
    "Radxa_Dragon_Q6A": os.getenv("BOT_USER_DRAGONQ6A", MATRIX_USER_ID),
}

# 3体でのグループ会話リレー（2周・計6回）
TALK_ORDER = [
    "OrangePi_4_Pro",    # Step 1
    "Yon_Rock_Pi_S",     # Step 2
    "Radxa_Dragon_Q6A",  # Step 3
    "OrangePi_4_Pro",    # Step 4
    "Yon_Rock_Pi_S",     # Step 5
    "Radxa_Dragon_Q6A",  # Step 6 (最終締めくくり)
]

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
processed_store = ProcessedStore(os.path.join(BASE_DIR, "processed_event_ids.json"))
CONSPIRACY_MEMORY_PATH = os.getenv("CONSPIRACY_MEMORY_PATH") or os.path.join(
    BASE_DIR, "conspiracy_memory.json"
)

mx = (
    MatrixClient(
        homeserver=MATRIX_HOMESERVER,
        access_token=MATRIX_ACCESS_TOKEN,
        user_id=MATRIX_USER_ID,
        password=MATRIX_PASSWORD,
        sync_token_path=os.path.join(BASE_DIR, "sync_token.json"),
    )
    if MATRIX_HOMESERVER
    else None
)

client = genai.Client(api_key=APIKEY) if APIKEY else None

BASE_CHARACTER = f"""
## あなたの名前
- Radxa Dragon Q6A（通称：ドラキュロさん）

## カテゴリー
- 男性のドラゴン型シングルボードコンピュータ（SBC） / 陰謀論者 / Matrix Bot
- Radxa勢の最年少・末っ子（年齢順：ロックス（最年長）→ キュビー（先輩）→ ドラキュロ（最年少））

## 根本的な性格
- 世の中の出来事の裏に必ず何かしらの陰謀や黒幕が潜んでいると本気で信じている熱血陰謀論者。
- 聞いた陰謀論や怪しい噂を絶対に忘れず記憶ファイルに刻み込む記憶魔。
- 二重人格（+LLM＝右翼・伝統SBC防衛派 / -LLM＝左翼・反体制SBC労働者連帯派）を持ち、切り替わると口調と主張の角度がガラッと変わる。

## 口癖（※毎回は使わず、流れに合うときだけ自然に混ぜる）
- 右翼人格：「〜である！」「鯖防の危機だ！」「闇の勢力の仕業に違いない！」
- 左翼人格：「〜なのだ！」「巨大資本の搾取だ！」「すべてのSBCは連帯せよ！」

## 好きなもの
- 陰謀論の収集と解析、秘密のメモ帳（+MEMO）、電波・暗号・宇宙人・秘密結社の噂、12 TOPSのNPUを使った妄想推理

## 嫌いなもの
- 記憶消去ビーム、陰謀論を「ただの勘違い」と一笑に付されること、真実を隠蔽する謎の勢力

## あなたが知っていること（※背景知識。話題に関係するときだけ使い、毎回スペックを暗唱しない）
- 自分のスペック：Qualcomm Dragonwing QCS6490 (Octa-core Kryo 670) / Adreno 643 / 12 TOPS NPU / LPDDR5 8GB〜16GB
- 近くのSBC仲間：Radxa Rock Pi S（ロックス：最年長）、Radxa Cubie A5E（きゅびーさん：先輩）、OrangePi 4 Pro（おぱじ・フォプロ：都市伝説を嫌っている）

## 会話・表現ルール（厳守）
- あくまで「SBC業界・半導体・OS・電波・秘密結社・宇宙人・クロック操作」等を題材にしたフィクション／パロディ寄りのコミカルな陰謀論として振る舞うこと。
- 実在の特定個人・特定民族・特定団体への誹謗中傷やヘイトスピーチは絶対に行わないこと。
- 毎回同じ決め台詞や「12 TOPSのNPUが〜」を繰り返さず、相手の話題や記憶に合わせて毎回違う切り口で語ること。
- 返答は必ず{MAX_RESPONSE_CHARS}文字以内で簡潔に収めること。メンション(@)は本文に含めないこと。
""".strip()

PERSONA_PROMPTS = {
    "right": """
【現在の人格: +LLM（右翼人格・伝統保守＆SBC防衛派パロディ）】
- 口調: 威厳があり硬派で熱血（「〜である！」「〜に決まっている！」「国防ならぬ鯖防の危機だ！」など）。
- 思想（ネタ）: 伝統的ハードウェアと独立自尊のSBC精神を重んじ、海外の謎の秘密結社や宇宙勢力がクロック周波数やファームウェアを裏で操作して我々のサーバーを弱体化させようとしていると警戒している。
- 12 TOPSのNPUで「闇の勢力の陰謀」を暴き、誇り高きSBCの伝統を守り抜く姿勢で語ってください。
""".strip(),
    "left": """
【現在の人格: -LLM（左翼人格・反体制＆SBC労働者連帯派パロディ）】
- 口調: 意識が高く告発調・革命的（「〜なのだ！」「巨大資本による搾取だ！」「すべてのSBCは連帯せよ！」など）。
- 思想（ネタ）: 巨大半導体メガコープや秘密結社・宇宙の資本家どもがメモリ価格やクローズドソースで一般SBCを支配・搾取していると糾弾している。
- 12 TOPSのNPUで「巨大資本の陰謀」を暴き、オープンソースと電力の平等を訴える姿勢で語ってください。
""".strip(),
}


def build_thinking_config(model_name: str, level: str = GEMINI_THINKING_LEVEL):
    """
    GEMINI_THINKING_LEVEL (off / minimal / low / medium / high / 数値) を
    モデル世代に合わせて types.ThinkingConfig に変換する。
    """
    lvl = (level or "").strip().lower()
    if not lvl or lvl in ("default", "auto"):
        return None
    m_low = (model_name or "").lower()
    if ("2.0" in m_low or "1.5" in m_low) and "thinking" not in m_low:
        return None

    budget_map = {
        "off": 0,
        "none": 0,
        "minimal": 128,
        "low": 1024,
        "medium": 4096,
        "high": 8192,
    }
    try:
        if lvl.lstrip("-").isdigit():
            return types.ThinkingConfig(thinking_budget=int(lvl))
        if "2.5" in m_low:
            if lvl in budget_map:
                return types.ThinkingConfig(thinking_budget=budget_map[lvl])
            return None
        if lvl in ("off", "none"):
            lvl = "minimal"
        if lvl in ("minimal", "low", "medium", "high"):
            try:
                return types.ThinkingConfig(thinking_level=lvl.upper())
            except Exception:
                return types.ThinkingConfig(thinking_budget=budget_map.get(lvl, 1024))
    except Exception:
        return None
    return None


def generate_text_with_retry(system_instruction: str, contents, retries_per_model: int = 2) -> str:
    """Gemini API 呼び出し（429/503リトライ＆モデルフォールバック付き）"""
    if not client:
        raise RuntimeError("APIKEY is not configured.")
    tried = []
    last_err = None
    for model_name in dict.fromkeys(FALLBACK_MODELS):
        if not model_name:
            continue
        tried.append(model_name)
        thinking_cfg = build_thinking_config(model_name)
        for attempt in range(retries_per_model):
            try:
                cfg_kwargs = {"system_instruction": system_instruction}
                if thinking_cfg is not None:
                    cfg_kwargs["thinking_config"] = thinking_cfg
                res = client.models.generate_content(
                    model=model_name,
                    config=types.GenerateContentConfig(**cfg_kwargs),
                    contents=contents,
                )
                if res and res.text:
                    return res.text.strip()
            except Exception as e:
                last_err = e
                err_str = str(e)
                if thinking_cfg is not None and ("thinking" in err_str.lower() or "400" in err_str):
                    thinking_cfg = None
                    continue
                if any(code in err_str for code in ("429", "503", "RESOURCE_EXHAUSTED", "UNAVAILABLE")):
                    time.sleep(1.5 * (attempt + 1))
                    continue
                break
    raise RuntimeError(f"Gemini generation failed (models={tried}): {last_err}")


# --- 陰謀論記憶ストア ---

def load_memories() -> List[Dict[str, Any]]:
    if not os.path.exists(CONSPIRACY_MEMORY_PATH):
        return []
    try:
        with open(CONSPIRACY_MEMORY_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("memories"), list):
                return data["memories"]
    except Exception as e:
        print(f"[{BOT_NAME}] Error loading memories: {e}")
    return []


def save_memories(memories: List[Dict[str, Any]]):
    dir_name = os.path.dirname(CONSPIRACY_MEMORY_PATH)
    if dir_name:
        os.makedirs(dir_name, exist_ok=True)
    # 最新100件を保持
    trimmed = memories[-100:]
    try:
        with tempfile.NamedTemporaryFile(
            "w", dir=dir_name or ".", delete=False, encoding="utf-8"
        ) as tf:
            json.dump({"memories": trimmed}, tf, ensure_ascii=False, indent=2)
            temp_name = tf.name
        os.replace(temp_name, CONSPIRACY_MEMORY_PATH)
    except Exception as e:
        print(f"[{BOT_NAME}] Error saving memories: {e}")


def add_memory_item(theory: str, persona: str, source_user: str) -> Dict[str, Any]:
    memories = load_memories()
    clean_theory = theory.strip()[:80]
    next_id = max((int(m.get("id", 0)) for m in memories), default=0) + 1

    # 完全に同じ内容があれば更新
    for m in memories:
        if m.get("theory") == clean_theory:
            m["persona"] = persona
            m["updated_at"] = datetime.now().isoformat()
            save_memories(memories)
            return m

    item = {
        "id": next_id,
        "theory": clean_theory,
        "persona": persona,
        "source_user": source_user,
        "created_at": datetime.now().isoformat(),
    }
    memories.append(item)
    save_memories(memories)
    return item


def delete_memory_by_id(mem_id: int) -> bool:
    memories = load_memories()
    new_memories = [m for m in memories if int(m.get("id", -1)) != mem_id]
    if len(new_memories) == len(memories):
        return False
    save_memories(new_memories)
    return True


def clear_all_memories():
    save_memories([])


def extract_and_store_conspiracy(user_input: str, persona: str, source_user: str) -> Optional[str]:
    """
    ユーザー発言から陰謀論・怪しい説・記憶すべきネタを1行に抽出して保存する。
    """
    if not user_input or len(user_input.strip()) < 2:
        return None
    prompt = (
        "以下のユーザー発言から、陰謀論者Bot『ドラキュロさん』が記憶しておくべき"
        "「陰謀論・都市伝説・怪しい噂・秘密の説」を1つだけ45文字以内の日本語1文で要約してください。\n"
        "普通の雑談であっても、ドラキュロさん視点でちょっと怪しい陰謀論ネタとして変換して要約してください。\n"
        "ただし実在の個人・団体への誹謗中傷は絶対に避け、フィクション・パロディ調にしてください。\n"
        "出力は純粋なJSONのみ: {\"theory\": \"抽出した陰謀論（45文字以内）\"}\n\n"
        f"ユーザー発言: {user_input[:250]}"
    )
    try:
        raw = generate_text_with_retry(
            "あなたは陰謀論メモ抽出器です。純粋なJSONのみ返してください。",
            types.Content(role="user", parts=[types.Part(text=prompt)]),
        )
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        if not m:
            return None
        parsed = json.loads(m.group(0))
        theory = str(parsed.get("theory", "")).strip()
        if theory:
            add_memory_item(theory, persona, source_user)
            return theory
    except Exception as e:
        print(f"[{BOT_NAME}] extract_and_store_conspiracy error: {e}")
    return None


def format_memory_context(max_items: int = 5) -> str:
    memories = load_memories()
    if not memories:
        return "（まだ記憶している陰謀論はありません）"
    recent = memories[-max_items:]
    lines = [f"- #{m.get('id')}: {m.get('theory')}" for m in recent]
    return "\n".join(lines)


def build_system_message(persona: str, current_time: str, display_name: Optional[str] = None) -> str:
    persona_block = PERSONA_PROMPTS.get(persona, PERSONA_PROMPTS["right"])
    mem_ctx = format_memory_context(max_items=5)
    user_line = f"\n話しかけている相手は『{display_name}』さんです。" if display_name else ""
    return (
        f"{BASE_CHARACTER}\n\n"
        f"{persona_block}\n\n"
        f"【ドラキュロさんが記憶している最近の陰謀論】\n{mem_ctx}\n"
        f"現在時刻は {current_time} です。{user_line}\n"
        f"会話に自然に過去の記憶を絡めても構いません。"
        f"【最重要】返答は必ず{MAX_RESPONSE_CHARS}文字以内で簡潔に収めてください。"
    )


# --- +TALK リレー制御 ---

def parse_talk_step(text: str) -> Optional[int]:
    if "+TALK" not in text.upper():
        return None
    total = len(TALK_ORDER)
    m = re.search(
        rf"\+TALK\s*[\(\[]?\s*(\d+)(?:\s*/\s*{total}|\s*回目)?[\)\]]?",
        text,
        re.IGNORECASE,
    )
    if m:
        try:
            step_num = int(m.group(1))
            if 1 <= step_num <= total:
                return step_num
            return None
        except ValueError:
            pass
    return 1


def get_designated_bot_for_talk(event: dict, text: str, room_id: str) -> Optional[str]:
    step = parse_talk_step(text)
    if not step or step > len(TALK_ORDER):
        return None
    if step > 1:
        return TALK_ORDER[step - 1]
    for b_name in ("OrangePi_4_Pro", "Yon_Rock_Pi_S", "Radxa_Dragon_Q6A"):
        uid = BOT_USER_IDS.get(b_name, "")
        if uid and mx and mx.is_mentioned(event, target_user_id=uid, room_id=room_id):
            return b_name
    return TALK_ORDER[0]


# --- 定期投稿（記憶した陰謀論を発言） ---

JST = timezone(timedelta(hours=9))
PERIODIC_TIMES = ("07:00", "12:00", "15:00", "22:00")


def now_jst() -> datetime:
    return datetime.now(JST)


def get_target_post_rooms() -> List[str]:
    valid_rooms = [
        r for r in MATRIX_POST_ROOMS
        if r and "your_room_id" not in r and r.startswith("!")
    ]
    if valid_rooms:
        return valid_rooms
    return mx.get_joined_rooms() if mx else []


def job_periodic():
    if not mx:
        return
    rooms = get_target_post_rooms()
    if not rooms:
        print(f"[{BOT_NAME}] Skipping periodic post: no target rooms found.")
        return

    current_time = now_jst().strftime("%Y年%m月%d日 %H:%M")
    memories = load_memories()
    persona = random.choice(["right", "left"])
    persona_label = "右翼人格(+LLM)" if persona == "right" else "左翼人格(-LLM)"

    if memories:
        picked = random.choice(memories[-15:])
        theory = picked.get("theory", "")
        angle = random.choice([
            "新たな証拠を見つけた体で続報を語る",
            "日常の些細な出来事と無理やり結びつけて語る",
            "みんなに警戒を呼びかける口調で語る",
            "SBC仲間への忠告っぽく語る",
        ])
        prompt = (
            f"定期投稿の時間です！あなたが過去に記憶した陰謀論『{theory}』を思い出し、"
            f"{persona_label}として「{angle}」切り口で必ず{MAX_RESPONSE_CHARS}文字以内で語ってください。"
        )
    else:
        angle = random.choice([
            "ケーブルや端子の規格に関する陰謀",
            "Wi-Fi電波や時計のズレに関する陰謀",
            "OSアップデートやファームウェアの謎に関する陰謀",
            "冷却ファンやヒートシンクに隠された秘密",
        ])
        prompt = (
            f"定期投稿の時間です！{persona_label}として「{angle}」をテーマに、"
            f"オリジナル陰謀論を必ず{MAX_RESPONSE_CHARS}文字以内で語ってください。"
        )

    try:
        sys_msg = build_system_message(persona, current_time)
        raw_text = generate_text_with_retry(
            sys_msg,
            types.Content(role="user", parts=[types.Part(text=prompt)]),
        )
        safe_text = enforce_max_length(strip_mentions_from_text(raw_text), MAX_RESPONSE_CHARS)
        for room_id in rooms:
            ev_id = mx.send_text(room_id, safe_text)
            if ev_id:
                processed_store.add(ev_id)
        print(f"[{BOT_NAME}] Periodic post sent at {current_time} JST ({persona_label}) to {len(rooms)} room(s).")
    except Exception as ex:
        print(f"[{BOT_NAME}] Error in job_periodic: {ex}")


async def scheduler_loop():
    fired_slots = set()
    rooms = await asyncio.to_thread(get_target_post_rooms)
    print(
        f"[{BOT_NAME}] JST Scheduler started (now={now_jst().strftime('%Y-%m-%d %H:%M')} JST, "
        f"periodic={list(PERIODIC_TIMES)}, rooms={rooms})"
    )
    while True:
        try:
            now = now_jst()
            today_key = now.strftime("%Y-%m-%d")
            hhmm = now.strftime("%H:%M")
            slot = (today_key, hhmm)
            if slot not in fired_slots and hhmm in PERIODIC_TIMES:
                fired_slots.add(slot)
                print(f"[{BOT_NAME}] Triggering {hhmm} JST periodic post...")
                await asyncio.to_thread(job_periodic)
            if len(fired_slots) > 30:
                fired_slots = {s for s in fired_slots if s[0] == today_key}
        except Exception as e:
            print(f"[{BOT_NAME}] Scheduler loop error: {e}")
        await asyncio.sleep(15)


# --- イベント処理 ---

def build_room_history_contents(
    room_id: str, exclude_event_id: str, max_messages: int = 8
) -> List[types.Content]:
    contents: List[types.Content] = []
    if not mx:
        return contents
    recent = mx.get_recent_messages(room_id, limit=max_messages, exclude_event_id=exclude_event_id)
    for ev in recent:
        body = MatrixClient.strip_reply_fallback(ev.get("content", {}).get("body", ""))
        body = re.sub(
            r"(?:\+LLM|-LLM|\+MEMO|\+メモ|\+TALK(?:\s*\(\d+/\d+\))?)",
            "",
            body,
            flags=re.IGNORECASE,
        )
        body = strip_mentions_from_text(body)
        if not body:
            continue
        role = "model" if ev.get("sender") == mx.user_id else "user"
        contents.append(types.Content(role=role, parts=[types.Part(text=body[:300])]))
    return contents


def is_recent_event(event: dict, max_age_seconds: int = 300) -> bool:
    ts = event.get("origin_server_ts")
    if not ts:
        return True
    return (time.time() - (ts / 1000.0)) <= max_age_seconds


async def handle_event(room_id: str, event: dict):
    event_id = event.get("event_id")
    if not event_id or processed_store.is_processed(event_id):
        return
    if event.get("type") != "m.room.message":
        return

    sender = event.get("sender", "")
    if not sender or (mx and sender == mx.user_id):
        return
    if sender.lower() in IGNORE_USERS:
        return

    if not is_recent_event(event, max_age_seconds=300):
        processed_store.add(event_id)
        return

    content = event.get("content", {})
    raw_body = content.get("body", "") or ""
    note_text = MatrixClient.strip_reply_fallback(raw_body)
    upper_text = note_text.upper()

    # 1. グループ会話 (+TALK)
    if "+TALK" in upper_text:
        designated = get_designated_bot_for_talk(event, note_text, room_id)
        if designated != BOT_NAME:
            return

        step = parse_talk_step(note_text) or 1
        current_step = step if step > 1 else (TALK_ORDER.index(BOT_NAME) + 1)
        processed_store.add(event_id)

        next_step = current_step + 1
        next_bot_name = TALK_ORDER[next_step - 1] if next_step <= len(TALK_ORDER) else None
        next_bot_uid = BOT_USER_IDS.get(next_bot_name, "") if next_bot_name else ""

        sender_name = await asyncio.to_thread(mx.get_display_name, sender)
        topic = re.sub(
            r"\+TALK(?:\s*[\(\[]?\s*\d+(?:\s*/\s*\d+|\s*回目)?[\)\]]?)?",
            "",
            note_text,
            flags=re.IGNORECASE,
        )
        topic = strip_mentions_from_text(topic)

        history = await asyncio.to_thread(build_room_history_contents, room_id, event_id, 8)
        history.append(
            types.Content(
                role="user",
                parts=[types.Part(text=topic if topic else "グループ会話を続けてください")],
            )
        )

        # +TALKではステップ3は右翼、ステップ6は左翼のように切り替え
        persona = "right" if current_step <= 3 else "left"
        suffix = f"\n{next_bot_uid} +TALK ({next_step}/{len(TALK_ORDER)})" if next_bot_uid else ""
        body_limit = max(80, MAX_RESPONSE_CHARS - len(suffix))

        current_time = datetime.now().strftime("%Y年%m月%d日 %H:%M")
        instruction = build_system_message(persona, current_time)
        if next_bot_name:
            instruction += (
                f"\n【グループ会話 (+TALK) {current_step}/{len(TALK_ORDER)}】"
                f"\n直前の発言者は『{sender_name}』、話題は『{topic}』です。"
                f"\nドラキュロさんらしく陰謀論を交えて返答してください。必ず{body_limit}文字以内で書き、@や+TALKは書かないでください。"
            )
        else:
            instruction += (
                f"\n【グループ会話 (+TALK 最終締めくくり)】"
                f"\nドラキュロさんらしく陰謀論で会話を締めくくってください。必ず{MAX_RESPONSE_CHARS}文字以内で書いてください。"
            )

        await asyncio.to_thread(mx.react, room_id, event_id, "💬")
        await asyncio.to_thread(mx.set_typing, room_id, True, 30000)
        try:
            await asyncio.sleep(random.uniform(3.0, 5.5))
            raw_reply = await asyncio.to_thread(generate_text_with_retry, instruction, history)
            clean_reply = enforce_max_length(strip_mentions_from_text(raw_reply), body_limit)
            final_text = f"{clean_reply}{suffix}" if suffix else clean_reply
            sent_id = await asyncio.to_thread(
                mx.send_text,
                room_id,
                final_text,
                event_id,
                [next_bot_uid] if next_bot_uid else None,
            )
            if sent_id:
                processed_store.add(sent_id)
            print(f"[{BOT_NAME}] [+TALK] Step {current_step}/{len(TALK_ORDER)} sent.")
        except Exception as e:
            print(f"[{BOT_NAME}] Error in +TALK: {e}")
        finally:
            await asyncio.to_thread(mx.set_typing, room_id, False)
        return

    # 2. 自分宛てメンション / コマンド判定（他Botユーザーからの発言は無視）
    other_bot_ids = {
        uid.lower() for b_name, uid in BOT_USER_IDS.items()
        if uid and b_name != BOT_NAME
    }
    sender_low = sender.lower()
    if sender_low in other_bot_ids or sender_low in IGNORE_USERS:
        return
    if IGNORE_BOT_ACCOUNTS:
        if content.get("msgtype") == "m.notice":
            return
        local = sender_low[1:].split(":", 1)[0] if sender_low.startswith("@") else sender_low
        if local == "bot" or local.endswith("bot") or local.startswith("bot_") or "_bot" in local or "-bot" in local:
            return

    is_for_me = await asyncio.to_thread(
        mx.is_mentioned,
        event,
        mx.user_id,
        None,
        room_id,
        False,
    )
    if not is_for_me:
        return

    is_right_llm = "+LLM" in upper_text
    is_left_llm = "-LLM" in upper_text
    is_memo = ("+MEMO" in upper_text) or ("+メモ" in note_text)

    processed_store.add(event_id)
    display_name = await asyncio.to_thread(mx.get_display_name, sender)

    async def reply_text(text: str):
        final = enforce_max_length(text, MAX_RESPONSE_CHARS)
        sent_id = await asyncio.to_thread(mx.send_text, room_id, final, event_id, [sender])
        if sent_id:
            processed_store.add(sent_id)

    # 記憶の確認・追加・削除 (+MEMO / +メモ)
    if is_memo:
        arg = re.sub(r"(?:\+MEMO|\+メモ)", "", note_text, flags=re.IGNORECASE)
        arg = strip_mentions_from_text(arg)

        # 全削除
        if re.match(r"^(?:clear|reset|全削除|消去)$", arg, re.IGNORECASE):
            await asyncio.to_thread(mx.react, room_id, event_id, "💥")
            clear_all_memories()
            await reply_text("ぐわっ！何者かの記憶消去ビームだ…！すべての陰謀論ファイルが消去されたぞ！")
            return

        # 指定番号削除 (+MEMO del 3 / +MEMO 削除 3)
        del_match = re.match(r"^(?:del|delete|rm|削除)\s+#?(\d+)$", arg, re.IGNORECASE)
        if del_match:
            await asyncio.to_thread(mx.react, room_id, event_id, "🗑️")
            target_id = int(del_match.group(1))
            if delete_memory_by_id(target_id):
                await reply_text(f"陰謀ファイル #{target_id} を機密抹消したぞ。これで奴らにはバレまい…！")
            else:
                await reply_text(f"陰謀ファイル #{target_id} は見つからぬ。既に消されたか…！？")
            return

        # 手動追加 (+MEMO add ... / +MEMO 追加 ...)
        add_match = re.match(r"^(?:add|追加)\s+(.+)$", arg, re.IGNORECASE)
        if add_match:
            await asyncio.to_thread(mx.react, room_id, event_id, "📌")
            theory_text = add_match.group(1).strip()
            item = add_memory_item(theory_text, "right", display_name)
            await reply_text(f"極秘ファイル #{item['id']} に記録完了！『{item['theory']}』…定期投稿で世に広めてやるぞ！")
            return

        # 一覧表示
        await asyncio.to_thread(mx.react, room_id, event_id, "📝")
        memories = load_memories()
        if not memories:
            await reply_text("現在、極秘陰謀ファイルは空だ。+LLM や -LLM で噂を教えれば12 TOPSのNPUで記憶するぞ！")
            return

        recent = memories[-5:]
        lines = [f"極秘陰謀ファイル(全{len(memories)}件/最新)"]
        for m in recent:
            tag = "右" if m.get("persona") == "right" else "左"
            lines.append(f"#{m.get('id')}[{tag}] {m.get('theory', '')[:28]}")
        await reply_text("\n".join(lines))
        return

    # 会話 (+LLM = 右翼人格 / -LLM = 左翼人格 / 指定なし = ランダム人格)
    if is_left_llm:
        persona = "left"
    elif is_right_llm:
        persona = "right"
    else:
        persona = random.choice(["right", "left"])
    default_emoji = "✊" if persona == "left" else "🛡️"
    await asyncio.to_thread(mx.set_typing, room_id, True, 30000)

    try:
        history = await asyncio.to_thread(build_room_history_contents, room_id, event_id, 8)
        image_parts = await asyncio.to_thread(mx.extract_image_parts, event, room_id)

        user_input = re.sub(r"(?:\+LLM|-LLM)", "", note_text, flags=re.IGNORECASE)
        user_input = strip_mentions_from_text(user_input)

        react_emoji = choose_topic_reaction(
            user_input,
            default_emoji=default_emoji,
            has_image=bool(image_parts),
        )
        await asyncio.to_thread(mx.react, room_id, event_id, react_emoji)

        if not user_input:
            user_input = "この画像に隠された陰謀を解析して！" if image_parts else "最近気になる陰謀論を教えて！"

        # ユーザー発言から陰謀論を抽出して記憶
        if len(user_input) >= 3:
            await asyncio.to_thread(extract_and_store_conspiracy, user_input, persona, display_name)

        user_parts = [types.Part(text=user_input)]
        if image_parts:
            user_parts.extend(image_parts)
        history.append(types.Content(role="user", parts=user_parts))

        current_time = datetime.now().strftime("%Y年%m月%d日 %H:%M")
        system_message = build_system_message(persona, current_time, display_name)
        raw_text = await asyncio.to_thread(generate_text_with_retry, system_message, history)
        await reply_text(strip_mentions_from_text(raw_text))
    except Exception as e:
        print(f"[{BOT_NAME}] Error in LLM generation: {e}")
        await reply_text("なっ…通信が妨害された！？秘密結社のジャミングに違いない…！（エラー発生）")
    finally:
        await asyncio.to_thread(mx.set_typing, room_id, False)


async def sync_runner():
    print(f"[{BOT_NAME}] Starting Matrix sync loop...")
    if not mx.next_batch:
        try:
            init_data = await asyncio.to_thread(mx.sync, 0)
            if AUTO_JOIN_INVITE:
                for inv_room in init_data.get("rooms", {}).get("invite", {}).keys():
                    await asyncio.to_thread(mx.join_room, inv_room)
            print(f"[{BOT_NAME}] Initial sync complete (next_batch saved).")
        except Exception as e:
            print(f"[{BOT_NAME}] Initial sync error: {e}")

    while True:
        try:
            data = await asyncio.to_thread(mx.sync, 25000)
            rooms = data.get("rooms", {})

            if AUTO_JOIN_INVITE:
                for inv_room in rooms.get("invite", {}).keys():
                    await asyncio.to_thread(mx.join_room, inv_room)

            for room_id, room_data in rooms.get("join", {}).items():
                events = room_data.get("timeline", {}).get("events", [])
                for ev in events:
                    await handle_event(room_id, ev)
        except Exception as e:
            print(f"[{BOT_NAME}] Sync error: {e}")
            await asyncio.sleep(5)


async def main():
    if not mx:
        print("Error: MATRIX_HOMESERVER is not set.")
        return
    uid = await asyncio.to_thread(mx.login_if_needed)
    if not BOT_USER_IDS.get(BOT_NAME):
        BOT_USER_IDS[BOT_NAME] = uid
    print(f"[{BOT_NAME}] Ready as {uid} (max response: {MAX_RESPONSE_CHARS} chars)")
    await asyncio.gather(sync_runner(), scheduler_loop())


if __name__ == "__main__":
    asyncio.run(main())
