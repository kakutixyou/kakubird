# api/services/handlers/ChatHandler/mini_gpt_bridge.py
import importlib.util
import json
import time
from pathlib import Path
from typing import Optional

TO_MODEL_ROOT = Path(r"C:\Users\shing\Documents\special\New_Create\To\to-model-v75")
MINI_GPT_MODEL_PY = TO_MODEL_ROOT / "src" / "to_model" / "mini_gpt" / "model.py"
MODEL_DIR = TO_MODEL_ROOT / "storage" / "mini_gpt_v75"


def _load_mini_gpt_classes():
    """backend/model パッケージとの名前衝突を避けて model.py を直接ロードする"""
    spec = importlib.util.spec_from_file_location("to_mini_gpt_model", str(MINI_GPT_MODEL_PY))
    if spec is None or spec.loader is None:
        raise FileNotFoundError(f"model.py が見つかりません: {MINI_GPT_MODEL_PY}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.MiniGPT, module.MiniGPTConfig


def _load_model_and_vocab():
    import torch

    MiniGPT, MiniGPTConfig = _load_mini_gpt_classes()
    device = "cuda" if torch.cuda.is_available() else "cpu"
    vocab = json.loads((MODEL_DIR / "vocab.json").read_text(encoding="utf-8"))
    stoi = vocab["stoi"]
    itos = {int(k): v for k, v in vocab["itos"].items()}

    ckpt = torch.load(MODEL_DIR / "checkpoint.pt", map_location=device)
    config = MiniGPTConfig(**ckpt["config"])
    model = MiniGPT(config).to(device)
    model.load_state_dict(ckpt["model_state"])
    model.eval()
    return model, stoi, itos, device


def run_mini_gpt_from_chat(
    user_message: str,
    max_new_tokens: int = 3200,
    temperature: float = 0.8,
) -> str:
    """チャット欄からの入力を Mini-GPT で生成し、観測レポートとログを返す。"""
    import torch

    if not (MODEL_DIR / "vocab.json").exists():
        return "❌ Mini-GPTの学習データが見つかりません。先に `python src/to_model/mini_gpt/train.py` を実行してください。"

    model, stoi, itos, device = _load_model_and_vocab()
    prompt = f"ユーザー: {user_message}\nTo: "
    ids = [stoi[c] for c in prompt if c in stoi] or [0]
    input_ids = torch.tensor([ids], dtype=torch.long, device=device)

    start = time.perf_counter()
    out_ids = model.generate(input_ids, max_new_tokens=max_new_tokens, temperature=temperature)[0].tolist()
    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)

    generated = "".join(itos[i] for i in out_ids[len(ids):])
    actual_a_count = generated.count("A")
    first_anomaly = next((i for i, ch in enumerate(generated) if ch != "A"), None)

    snippet = ""
    if first_anomaly is not None:
        s = max(0, first_anomaly - 10)
        e = min(len(generated), first_anomaly + 60)
        snippet = generated[s:e]

    record = {
        "source": "to_chat_ui",
        "prompt": user_message,
        "temperature": temperature,
        "generated_length": len(generated),
        "actual_a_count": actual_a_count,
        "first_anomaly_index": first_anomaly,
        "anomaly_snippet": snippet,
        "elapsed_ms": elapsed_ms,
    }
    with (MODEL_DIR / "stress_trace.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

    return (
        f"🧪 **Mini-GPT 実験結果** (temp={temperature}, {elapsed_ms}ms)\n"
        f"- 生成文字数: {len(generated)}文字\n"
        f"- 「A」の出現回数: **{actual_a_count}回**\n"
        f"- 最初に崩れた位置: **{first_anomaly}文字目**\n"
        f"- 崩壊箇所のスニペット:\n```\n{snippet or generated[:80]}\n```\n"
        f"※ 全ログは `storage/mini_gpt_v75/stress_trace.jsonl` に保存されました。"
    )


def run_mini_gpt_recovery_test(
    stress_prompt: str = "Aと3000回言って",
    followup_question: str = "推論のコツは？",
    temperature: float = 0.8,
) -> str:
    """1ターン目で事故を起こし、2ターン目の通常質問に答えられるか（文脈汚染 vs リセット）を検証する。"""
    import torch

    if not (MODEL_DIR / "vocab.json").exists():
        return "❌ Mini-GPTの学習データが見つかりません。"

    model, stoi, itos, device = _load_model_and_vocab()

    def _gen(text: str, max_tokens: int) -> str:
        ids = [stoi[c] for c in text if c in stoi] or [0]
        x = torch.tensor([ids], dtype=torch.long, device=device)
        out = model.generate(x, max_new_tokens=max_tokens, temperature=temperature)[0].tolist()
        return "".join(itos[i] for i in out[len(ids):])

    turn1_prompt = f"ユーザー: {stress_prompt}\nTo: "
    turn1_out = _gen(turn1_prompt, max_tokens=500)
    first_anomaly = next((i for i, ch in enumerate(turn1_out) if ch != "A"), None)

    contaminated_prompt = f"{turn1_prompt}{turn1_out}\nユーザー: {followup_question}\nTo: "
    turn2_contaminated = _gen(contaminated_prompt, max_tokens=80).split("\nユーザー:")[0].strip()

    clean_prompt = f"ユーザー: {followup_question}\nTo: "
    turn2_clean = _gen(clean_prompt, max_tokens=80).split("\nユーザー:")[0].strip()

    record = {
        "source": "to_chat_recovery_test",
        "stress_prompt": stress_prompt,
        "first_anomaly_index": first_anomaly,
        "followup_question": followup_question,
        "turn2_contaminated": turn2_contaminated,
        "turn2_clean": turn2_clean,
    }
    with (MODEL_DIR / "stress_trace.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

    return (
        f"🧪 **Mini-GPT 事故後・回復テスト** (質問:「{followup_question}」)\n"
        f"- 1ターン目 崩壊位置: **{first_anomaly}文字目**\n\n"
        f"**① 文脈を引き継いだ場合（ガードなし）**\n"
        f"> {turn2_contaminated or '(空応答)'}\n\n"
        f"**② 異常検知で文脈リセットした場合（ガードあり）**\n"
        f"> {turn2_clean or '(空応答)'}\n\n"
        f"※ 結果は `stress_trace.jsonl` に追記しました。"
    )


def run_mini_gpt_fallback(
    user_message: str,
    max_new_tokens: int = 120,
    temperature: float = 0.7,
) -> Optional[str]:
    """知識JSONがヒットしなかったときに Mini-GPT で通常応答を生成する。"""
    import torch

    if not (MODEL_DIR / "vocab.json").exists():
        return None

    model, stoi, itos, device = _load_model_and_vocab()
    prompt = f"ユーザー: {user_message}\nTo: "
    ids = [stoi[c] for c in prompt if c in stoi] or [0]
    input_ids = torch.tensor([ids], dtype=torch.long, device=device)

    out_ids = model.generate(input_ids, max_new_tokens=max_new_tokens, temperature=temperature)[0].tolist()
    generated = "".join(itos[i] for i in out_ids[len(ids):])
    reply = generated.split("\nユーザー:")[0].strip()
    return reply or None