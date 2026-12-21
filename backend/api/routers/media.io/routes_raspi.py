# backend/api/routes/routes_raspi.py
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional
from backend.api.services.tools.raspi.isbn_lookup import lookup_book_by_isbn
from backend.api.services.tools.raspi.study_quiz_builder import build_study_pack
try:
    from backend.api.services.tools.raspi.book_scanner_service import (
        finalize_book_to_json,
        get_book_json_from_stages,
        list_books_by_stage,
        list_scanned_books,
        move_book_stage,
        save_and_ocr_page,
    )
except ImportError:
    from api.services.tools.raspi.book_scanner_service import (
        finalize_book_to_json,
        get_book_json_from_stages,
        list_books_by_stage,
        list_scanned_books,
        move_book_stage,
        save_and_ocr_page,
    )
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.api.services.tools.raspi.book_scanner_service import (
        BOOKS_DIR,
        finalize_book_to_json,
        list_scanned_books,
        save_and_ocr_page,
    )
except ImportError:
    from api.services.tools.raspi.book_scanner_service import (
        BOOKS_DIR,
        finalize_book_to_json,
        list_scanned_books,
        save_and_ocr_page,
    )

router = APIRouter(
    prefix="/api/raspi",
    tags=["Raspberry Pi Lab Tab"],
)

JST = timezone(timedelta(hours=9))

# ============================================================
# 1. 6種発電方式の基準データ（1基/1システムあたりのモデル値）
#    - generation_kwh_day: 1日あたりのエネルギー獲得量 (kWh)
#    - consumption_kwh_day: 設備維持・補機・冷却等のエネルギー消費量 (kWh)
#    - eroi: エネルギー収支比 (Energy Return on Investment)
# ============================================================
ENERGY_CATALOG: Dict[str, Dict[str, Any]] = {
    "solar": {
        "id": "solar",
        "name": "太陽光発電",
        "icon": "☀️",
        "generation_kwh_day": 15.0,       # 住宅用 4.5kWパネル想定
        "consumption_kwh_day": 0.8,       # パワコン待機・MPPT制御
        "eroi": 10.0,
        "co2_g_per_kwh": 38,
        "stability": "天候依存（昼間ピーク）",
        "raspi_tip": "バッテリー(LiFePO4)＋ソーラーチャージコントローラーで夜間給電を安定化",
    },
    "nuclear": {
        "id": "nuclear",
        "name": "原子力発電",
        "icon": "⚛️",
        "generation_kwh_day": 24000000.0, # 100万kW級 1基
        "consumption_kwh_day": 960000.0,  # 所内率 約4%（冷却ポンプ・安全系）
        "eroi": 75.0,
        "co2_g_per_kwh": 11,
        "stability": "極めて高い（24時間ベースロード）",
        "raspi_tip": "高信頼な系統電力としてラズパイのUPS監視・放射線量(ガイガー)ロガーと相性◎",
    },
    "wind": {
        "id": "wind",
        "name": "風力発電",
        "icon": "🌬️",
        "generation_kwh_day": 12000.0,    # 2MW級風車（設備利用率25%想定）
        "consumption_kwh_day": 360.0,     # ヨー制御・ピッチ制御・ブレーキ
        "eroi": 18.0,
        "co2_g_per_kwh": 14,
        "stability": "風速依存（夜間も発電可能）",
        "raspi_tip": "風速センサー(アネモメータ)をGPIOに接続し、強風時の自動ブレーキ監視を実装可能",
    },
    "hydro": {
        "id": "hydro",
        "name": "水力発電",
        "icon": "💧",
        "generation_kwh_day": 480.0,      # 小水力 20kW級想定
        "consumption_kwh_day": 14.0,      # 取水口制御・監視機器
        "eroi": 40.0,
        "co2_g_per_kwh": 11,
        "stability": "高い（河川流量に依存）",
        "raspi_tip": "水位センサー＋流量計をラズパイで監視し、マイクロ水力の出力ログをSQLite保存",
    },
    "biomass": {
        "id": "biomass",
        "name": "バイオマス発電",
        "icon": "🌿",
        "generation_kwh_day": 2400.0,     # 木質バイオマス 100kW級想定
        "consumption_kwh_day": 240.0,     # 燃料搬送・乾燥・燃焼制御（所内率約10%）
        "eroi": 5.0,
        "co2_g_per_kwh": 50,
        "stability": "高い（燃料供給で出力調整可能）",
        "raspi_tip": "炉内温度(熱電対MAX6675)と湿度センサーをSPI接続して燃焼効率を可視化",
    },
    "geothermal": {
        "id": "geothermal",
        "name": "地熱発電",
        "icon": "🌋",
        "generation_kwh_day": 24000.0,    # 1MW級地熱発電所想定
        "consumption_kwh_day": 1920.0,    # 還元ポンプ・冷却塔（所内率約8%）
        "eroi": 15.0,
        "co2_g_per_kwh": 13,
        "stability": "極めて高い（天候・季節無関係）",
        "raspi_tip": "硫化水素ガスセンサー＋地温センサーで設備腐食の予兆検知システムを構築可能",
    },
}

# ============================================================
# 2. 犬型ロボット設計ブループリント
# ============================================================
ROBOT_DOG_BLUEPRINT: Dict[str, Any] = {
    "project_name": "To-Spot Mini (4足歩行犬型ロボット)",
    "dof": 12,
    "bom": [
        {"part": "Raspberry Pi 4B / 5 (4GB以上)", "qty": 1, "role": "メイン頭脳・逆運動学(IK)計算"},
        {"part": "PCA9685 16ch PWMサーボドライバ", "qty": 1, "role": "I2C接続で12個のサーボを安定制御"},
        {"part": "MG996R または DS3218 サーボモーター", "qty": 12, "role": "各脚3軸（肩・太もも・膝）× 4脚"},
        {"part": "MPU6050 (6軸ジャイロ・加速度センサー)", "qty": 1, "role": "姿勢制御・転倒防止バランス補正"},
        {"part": "2S LiPoバッテリー (7.4V) + 5V UBEC (10A)", "qty": 1, "role": "サーボ用とラズパイ用の電源分離"},
        {"part": "3Dプリントフレーム (PLA / PETG)", "qty": 1, "role": "Blender等で設計した胴体・脚パーツ"},
    ],
    "wiring": [
        "Raspberry Pi GPIO2 (SDA) → PCA9685 SDA & MPU6050 SDA",
        "Raspberry Pi GPIO3 (SCL) → PCA9685 SCL & MPU6050 SCL",
        "サーボ電源(V+)は必ず外部UBEC(5V〜6V)から供給（ラズパイの5Vピンからは絶対に取らない）",
        "ラズパイGNDと外部バッテリーGNDを共通接続（コモンGND）",
    ],
    "python_code": """# 4足歩行ロボット サーボ初期化＆お座りポーズサンプル (PCA9685 + CircuitPython)
import time
from adafruit_servokit import ServoKit

kit = ServoKit(channels=16)

# チャンネル割り当て: [前左, 前右, 後左, 後右] の (肩, 太もも, 膝)
LEGS = {
    "FL": (0, 1, 2),
    "FR": (3, 4, 5),
    "RL": (6, 7, 8),
    "RR": (9, 10, 11),
}

def set_pose(pose_dict):
    for leg, angles in pose_dict.items():
        for ch, angle in zip(LEGS[leg], angles):
            kit.servo[ch].angle = angle

STAND_POSE = {"FL": (90, 60, 120), "FR": (90, 120, 60), "RL": (90, 60, 120), "RR": (90, 120, 60)}
SIT_POSE   = {"FL": (90, 50, 110), "FR": (90, 130, 70), "RL": (90, 110, 150), "RR": (90, 70, 30)}

if __name__ == "__main__":
    print("立ちポーズへ移行...")
    set_pose(STAND_POSE)
    time.sleep(2.0)
    print("お座りポーズへ移行...")
    set_pose(SIT_POSE)
""",
}

# ============================================================
# 3. リクエストスキーマ (Pydantic)
# ============================================================
class EnergySimRequest(BaseModel):
    scale_factor: float = Field(default=1.0, ge=0.01, le=100.0, description="出力倍率")
    raspi_watts: float = Field(default=10.0, ge=1.0, le=50.0, description="ラズパイ1台の消費電力(W)")


class BookToJsonRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    author: str = Field(default="不明", max_length=80)
    raw_text: str = Field(..., min_length=5, max_length=100000, description="OCRや手入力した本のテキスト・目次")
    extract_keywords: bool = Field(default=True)


class BookScanPageRequest(BaseModel):
    book_id: str = Field(..., min_length=3, max_length=64, description="書籍スキャンセッションID")
    title: str = Field(default="Android Studio入門", max_length=120)
    author: str = Field(default="不明", max_length=80)
    page_no: int = Field(..., ge=1, le=5000)
    source_device: str = Field(default="smartphone", description="smartphone / raspi_book_scanner")
    image_base64: Optional[str] = Field(default=None, description="撮影画像のBase64")
    fallback_text: str = Field(default="", description="テスト用または事前OCRテキスト")


# ============================================================
# 4. エネルギー収支・犬型ロボット・GPIOガイド エンドポイント
# ============================================================
@router.post("/energy/summary")
def get_energy_summary(req: EnergySimRequest) -> Dict[str, Any]:
    """6種発電の獲得量・消費量・純獲得量・ラズパイ稼働可能台数を返す"""
    raspi_kwh_day = (req.raspi_watts * 24.0) / 1000.0
    items: List[Dict[str, Any]] = []

    for data in ENERGY_CATALOG.values():
        gen = round(data["generation_kwh_day"] * req.scale_factor, 2)
        cons = round(data["consumption_kwh_day"] * req.scale_factor, 2)
        net = round(gen - cons, 2)
        efficiency_pct = round((net / gen) * 100, 1) if gen > 0 else 0.0
        raspi_count = int(net // raspi_kwh_day) if raspi_kwh_day > 0 else 0

        items.append({
            **data,
            "generation_kwh_day": gen,
            "consumption_kwh_day": cons,
            "net_kwh_day": net,
            "net_efficiency_pct": efficiency_pct,
            "raspi_units_supported": raspi_count,
        })

    return {
        "status": "success",
        "raspi_kwh_per_day": round(raspi_kwh_day, 3),
        "generated_at": datetime.now(JST).isoformat(),
        "sources": items,
    }


@router.post("/book-to-json")
def convert_book_to_json(req: BookToJsonRequest) -> Dict[str, Any]:
    """画面から直接貼り付けた本のテキストを簡易構造化JSONに変換する"""
    lines = [ln.strip() for ln in req.raw_text.splitlines() if ln.strip()]
    chapter_pattern = re.compile(r"^(第[0-9０-９一二三四五六七八九十百]+[章節]|Chapter\s*\d+|#\s+|\d+\.\s+)")

    chapters: List[Dict[str, Any]] = []
    current_chapter: Dict[str, Any] = {"chapter_no": 1, "heading": "導入・本文", "paragraphs": []}

    for line in lines:
        if chapter_pattern.match(line):
            if current_chapter["paragraphs"]:
                chapters.append(current_chapter)
            current_chapter = {
                "chapter_no": len(chapters) + 1,
                "heading": line.lstrip("# ").strip(),
                "paragraphs": [],
            }
        else:
            current_chapter["paragraphs"].append(line)

    if current_chapter["paragraphs"] or not chapters:
        chapters.append(current_chapter)

    keywords: List[str] = []
    if req.extract_keywords:
        tokens = re.findall(r"[A-Za-z0-9_]{3,}|[ァ-ヶー]{3,}|[一-龥]{2,6}", req.raw_text)
        freq: Dict[str, int] = {}
        for t in tokens:
            freq[t] = freq.get(t, 0) + 1
        keywords = [k for k, _ in sorted(freq.items(), key=lambda x: x[1], reverse=True)[:15]]

    book_json = {
        "schema": "to.book.v1",
        "title": req.title,
        "author": req.author,
        "converted_at": datetime.now(JST).isoformat(),
        "stats": {
            "total_chars": len(req.raw_text),
            "chapter_count": len(chapters),
            "paragraph_count": sum(len(c["paragraphs"]) for c in chapters),
        },
        "keywords": keywords,
        "chapters": chapters,
    }
    return {"status": "success", "book_json": book_json}


@router.get("/robot-dog/blueprint")
def get_robot_dog_blueprint() -> Dict[str, Any]:
    """犬型ロボットの部品表・配線・制御Pythonコードを返す"""
    return {"status": "success", "blueprint": ROBOT_DOG_BLUEPRINT}


@router.get("/gpio/guide")
def get_gpio_and_sensor_guide() -> Dict[str, Any]:
    """ラズパイGPIO安全ガイド＆定番センサー接続テンプレート"""
    return {
        "status": "success",
        "safety_rules": [
            "GPIOのロジック電圧は 3.3V（5Vを直接入れると即故障）",
            "モーターやサーボの電源は必ず外部電源(UBEC等)から供給する",
            "I2C(GPIO2/3)は複数センサー(PCA9685 + MPU6050 + BME280等)を並列接続できる",
        ],
        "recommended_pins": [
            {"pin": "GPIO 2 / 3 (Pin 3, 5)", "bus": "I2C1", "use": "サーボドライバ・ジャイロ・温湿度センサー"},
            {"pin": "GPIO 14 / 15 (Pin 8, 10)", "bus": "UART", "use": "GPSモジュール・シリアル通信"},
            {"pin": "GPIO 10 / 9 / 11 (Pin 19, 21, 23)", "bus": "SPI0", "use": "高速LCD・熱電対(バイオマス炉温度)"},
            {"pin": "GPIO 18 (Pin 12)", "bus": "Hardware PWM", "use": "高精度PWM制御・サーボ・LED調光"},
        ],
    }


# ============================================================
# 5. ラズパイ / スマホ共通 本スキャン＆構造化JSON エンドポイント
# ============================================================
@router.post("/book-scan")
def api_book_scan(req: BookScanPageRequest) -> Dict[str, Any]:
    """1ページ分の画像を受信して保存＆OCR実行する"""
    try:
        return save_and_ocr_page(**req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ページスキャン処理エラー: {exc}") from exc


@router.post("/book-finalize/{book_id}")
def api_book_finalize(book_id: str) -> Dict[str, Any]:
    """受信済みの全ページを統合し、技術書向け構造化JSON（著作権ガード付き）を確定する"""
    try:
        return finalize_book_to_json(book_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"JSON確定エラー: {exc}") from exc


@router.get("/books")
def api_list_books() -> Dict[str, Any]:
    """スキャン済みの書籍一覧を返す"""
    return {"status": "success", "books": list_scanned_books()}


@router.get("/books/{book_id}")
def api_get_book_json(book_id: str) -> Dict[str, Any]:
    """確定済みの book_structured.json を取得する"""
    if not re.fullmatch(r"[a-zA-Z0-9_\-]{3,64}", book_id):
        raise HTTPException(status_code=400, detail="不正な book_id です。")

    json_path = Path(BOOKS_DIR) / book_id / "book_structured.json"
    if not json_path.is_file():
        raise HTTPException(status_code=404, detail="確定済みのJSONファイルが見つかりません。")

    return {
        "status": "success",
        "book_id": book_id,
        "book_json": json.loads(json_path.read_text(encoding="utf-8")),
    }
    
@router.get("/isbn/{raw_isbn}")
def api_lookup_isbn(raw_isbn: str) -> Dict[str, Any]:
    """ISBNから本のタイトル・著者・出版社を自動取得する"""
    try:
        return {"status": "success", **lookup_book_by_isbn(raw_isbn)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/books/{book_id}/study-pack")
def api_get_book_study_pack(book_id: str, max_questions: int = 5) -> Dict[str, Any]:
    """書籍JSONから確認クイズ＆ミニ実験課題を生成して返す"""
    try:
        found = get_book_json_from_stages(book_id)
        pack = build_study_pack(found["book_json"], max_questions=max_questions)
        return {"status": "success", "stage": found["stage"], "study_pack": pack}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc