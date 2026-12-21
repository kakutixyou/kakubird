#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
backend/api/routes_grading.py

先生の採点支援システム FastAPI ルーター
`ai_server.py` の `safe_include_router("backend.api.routes_grading")` でそのまま読み込めます。

主なエンドポイント:
- POST /api/grading/batch          : 10人ずつ / 全員の一斉採点実行（厳しさ3段階・30点以下救済・個別指定対応）
- POST /api/grading/scan           : ラズパイ（Camera Module 3等）やWebカメラからの答案画像POST受信 → 自動OCR・採点
- POST /api/grading/override       : 先生によるワンクリック修正（○/△/×変更・点数変更・承認・生徒別優しめ再採点）
- POST /api/grading/bulk-approve   : 確信度「高」の生徒をワンクリック一括承認
- GET  /api/grading/session/{id}   : GradingResultWidget.tsx 用の最新セッション状態取得
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from backend.api.services.ocr_service import get_zero_shot_ocr, insert_ocr_feature_log

try:
    from backend.api.services.grading_service import (
        DEFAULT_RUBRIC,
        SAMPLE_STUDENTS,
        bulk_approve_high_confidence,
        create_or_get_session,
        get_session_detail,
        grade_student_submission,
        parse_ocr_text_to_answers,
        run_batch_grading,
        run_ocr_on_image,
        save_uploaded_image,
        update_teacher_override,
    )
except ImportError:
    from api.services.grading_service import (
        DEFAULT_RUBRIC,
        SAMPLE_STUDENTS,
        bulk_approve_high_confidence,
        create_or_get_session,
        get_session_detail,
        grade_student_submission,
        parse_ocr_text_to_answers,
        run_batch_grading,
        run_ocr_on_image,
        save_uploaded_image,
        update_teacher_override,
    )

router = APIRouter(
    prefix="/api/grading",
    tags=["Teacher Grading Support & RasPi Scanner"],
)

# Default one-page answer-sheet template. Coordinates are normalized to the
# page dimensions so callers can use the layout with images of any resolution.
DEFAULT_SHEET_LAYOUT: Dict[str, Any] = {
    "schema": "to.answer_sheet_layout.v1",
    "page_width": 1000,
    "page_height": 1414,
    "questions": [
        {
            "displayId": f"Q{idx}",
            "x": 0.15,
            "y": 0.12 + (idx - 1) * 0.075,
            "width": 0.7,
            "height": 0.055,
            "expectedAnswer": "",
        }
        for idx in range(1, 11)
    ],
}


# ============================================================
# リクエストスキーマ (Pydantic)
# ============================================================

class BatchGradeRequest(BaseModel):
    session_id: str = Field(default="session_default_1a", description="採点セッションID")
    title: str = Field(default="日本史・古典 記述小テスト（1年A組）", description="テスト名")
    mode: str = Field(default="batch_10", description="'batch_10' (10人ずつ) または 'all' (全員)")
    offset: int = Field(default=0, ge=0, description="10人ずつ採点する際の開始インデックス")
    strictness: str = Field(default="standard", description="'strict' | 'standard' | 'lenient'")
    rescue_threshold: int = Field(default=30, ge=0, le=100, description="救済ルールを発動する合計点の閾値（例: 30点以下）")
    rescue_enabled: bool = Field(default=True, description="閾値以下の生徒への自動救済加点を有効にするか")
    student_overrides: Dict[str, str] = Field(
        default_factory=dict,
        description="生徒IDまたは氏名ごとの個別厳しさ指定 例: {'S04': 'lenient', 'S06': 'lenient'}",
    )
    students: Optional[List[Dict[str, Any]]] = Field(
        default=None,
        description="外部から生徒解答リストを渡す場合（未指定時はデモ用12名データを使用）",
    )
    use_ollama: bool = Field(default=False, description="Ollama (gemma3等) での意味照合を併用するか")
class AnswerSheetScanRequest(BaseModel):
    image_base64: str = Field(..., min_length=20, description="スマホまたはラズパイで撮影した解答用紙画像のBase64")
    sheet_json: Optional[Dict[str, Any]] = Field(
        default=None,
        description="解答欄の座標・模範解答JSON（未指定時はデフォルトレイアウトを使用）",
    )
    page_number: int = Field(default=1, ge=1, le=50)
    student_id: str = Field(default="S01", max_length=64)
    source_device: str = Field(default="smartphone", description="smartphone / raspi_v3")
    save_log: bool = Field(default=True, description="ocr_feature_logs テーブルへ履歴保存するか")


@router.get("/default-sheet-layout")
async def get_default_sheet_layout_api() -> Dict[str, Any]:
    """テスト用の標準解答用紙レイアウトJSONを返す"""
    return {"status": "success", "sheet_json": DEFAULT_SHEET_LAYOUT}


@router.post("/scan-sheet-json")
async def scan_answer_sheet_to_json_api(req: AnswerSheetScanRequest) -> Dict[str, Any]:
    """
    パターンA：四隅マーカー(■)で台形補正 → 枠座標(sheet_json)で1枠ずつ切り出し →
    ZeroShotFeatureOCR で認識・採点し、解答JSONと要確認フラグを返す。
    """
    try:
        sheet_layout = req.sheet_json or DEFAULT_SHEET_LAYOUT
        zs_ocr = get_zero_shot_ocr()

        # 1. 台形補正・影/消しゴム跡除去・複数文字分割・採点を一括実行
        grading_result = zs_ocr.grade_answer_sheet_image(
            sheet_image_source=req.image_base64,
            sheet_json=sheet_layout,
            page_number=req.page_number,
        )

        # 2. 扱いやすいフラットな「答えJSON」を組み立てる
        graded_items = grading_result.get("gradedItems", [])
        answers_map: Dict[str, str] = {}
        for idx, item in enumerate(graded_items, start=1):
            key = str(item.get("displayId") or f"Q{idx}")
            answers_map[key] = str(item.get("predictedChar") or "")

        answer_json = {
            "schema": "to.answer_sheet.v1",
            "student_id": req.student_id,
            "source_device": req.source_device,
            "page": grading_result.get("page", req.page_number),
            "perspective_rectified": grading_result.get("perspectiveRectified", False),
            "score": {
                "earned": grading_result.get("earnedPoints", 0),
                "max": grading_result.get("maxPoints", 0),
                "accuracy_pct": grading_result.get("accuracyPct", 0.0),
            },
            "needs_review_count": grading_result.get("needsReviewCount", 0),
            "answers": answers_map,
        }

        # 3. 必要に応じて ocr_feature_logs (SQLite) へ記録
        log_record = None
        if req.save_log:
            avg_conf = (
                sum(float(i.get("confidence", 0.0)) for i in graded_items) / len(graded_items)
                if graded_items
                else 0.0
            )
            log_record = insert_ocr_feature_log(
                mode=f"answer_sheet_{req.source_device}",
                predicted_text=str(answers_map),
                confidence=round(avg_conf, 4),
                features_dict={"student_id": req.student_id, "page": req.page_number},
                grading_dict=grading_result,
            )

        return {
            "status": "success",
            "answer_json": answer_json,
            "grading_detail": grading_result,
            "log_id": log_record["id"] if log_record else None,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"解答用紙OCR解析エラー: {exc}") from exc

class RaspiScanJsonRequest(BaseModel):
    session_id: str = Field(default="session_default_1a")
    student_id: str = Field(default="S01")
    student_name: str = Field(default="佐藤 陽葵")
    seat_number: int = Field(default=1)
    image_base64: Optional[str] = Field(default=None, description="ラズパイで撮影・台形補正したJPEGのBase64文字列")
    ocr_text: Optional[str] = Field(default=None, description="ラズパイ側またはテスト用の事前テキスト")
    answers: Optional[Dict[str, str]] = Field(default=None, description="枠ごとに切り出した解答テキスト辞書")
    strictness: Optional[str] = Field(default=None, description="この生徒に個別適用する厳しさ ('strict'|'standard'|'lenient')")
    use_ollama: bool = Field(default=False)


class TeacherOverrideRequest(BaseModel):
    session_id: str = Field(default="session_default_1a")
    submission_id: str = Field(..., description="対象の答案ID (例: sub_session_default_1a_S01)")
    question_id: Optional[str] = Field(default=None, description="修正する設問ID (例: Q1)")
    new_mark: Optional[str] = Field(default=None, description="'correct' | 'partial' | 'incorrect'")
    new_points: Optional[int] = Field(default=None, description="修正後の点数")
    approve_submission: Optional[bool] = Field(default=None, description="この生徒の採点を確定済みにするか")
    student_strictness: Optional[str] = Field(
        default=None,
        description="特定生徒だけ『優しめ (lenient)』などに変更して再採点する場合に指定",
    )


class BulkApproveRequest(BaseModel):
    session_id: str = Field(default="session_default_1a")
    include_medium: bool = Field(default=False, description="確信度『中』もまとめて承認するか")


# ============================================================
# 1. セッション取得（GradingResultWidget.tsx の初期表示・ポーリング用）
# ============================================================

@router.get("/session/{session_id}")
async def get_grading_session_api(session_id: str = "session_default_1a") -> Dict[str, Any]:
    """
    指定セッションの採点結果一覧と集計データを返し、`AiChatMessageList` がそのまま描画できる
    `response_type: "grading_result"` 形式でレスポンスを構築する。
    """
    try:
        detail = get_session_detail(session_id)
    except ValueError:
        # 初回アクセス時はデフォルトの10人バッチを生成してすぐ確認できるようにする
        detail = await run_batch_grading(session_id=session_id, mode="batch_10", offset=0)

    return {
        "status": "success",
        "response_type": "grading_result",
        "content": detail,
    }


# ============================================================
# 2. 10人ずつ / 全員の一斉採点エンドポイント
# ============================================================

@router.post("/batch")
async def batch_grade_api(req: BatchGradeRequest) -> Dict[str, Any]:
    """
    厳しさ（3段階）・30点以下救済条件・人ごとの個別指定を反映して、
    10人ずつ（`batch_10`）または全員（`all`）を一斉採点する。
    """
    try:
        detail = await run_batch_grading(
            session_id=req.session_id,
            mode=req.mode,
            offset=req.offset,
            strictness=req.strictness,
            rescue_threshold=req.rescue_threshold,
            rescue_enabled=req.rescue_enabled,
            student_overrides=req.student_overrides,
            students_payload=req.students,
            use_ollama=req.use_ollama,
        )
        return {
            "status": "success",
            "response_type": "grading_result",
            "message": (
                f"一斉採点が完了しました（対象: {detail['stats']['total_students']}名 / "
                f"平均: {detail['stats']['average_score']}点 / "
                f"要確認: {detail['stats']['needs_review_count']}名）"
            ),
            "content": detail,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"一斉採点エラー: {exc}") from exc


# ============================================================
# 3. ラズパイからの答案スキャン受信エンドポイント (JSON Base64 / Multipart 両対応)
# ============================================================

@router.post("/scan")
async def scan_from_raspi_json_api(req: RaspiScanJsonRequest) -> Dict[str, Any]:
    """
    ラズパイ (`raspi_grading_scanner.py`) から Wi-Fi 経由で POST された答案画像 (Base64) を受け取り、
    EasyOCR で文字抽出 → 自作AIで採点 → DB保存までを一気通貫で行う。
    """
    try:
        overrides = {req.student_id: req.strictness} if req.strictness else None
        session = create_or_get_session(
            session_id=req.session_id,
            student_overrides=overrides,
        )

        saved_path = save_uploaded_image(
            image_base64=req.image_base64,
            student_id=req.student_id,
        )
        ocr_text = run_ocr_on_image(saved_path, fallback_text=req.ocr_text or "")

        rubric = session.get("rubric", DEFAULT_RUBRIC)
        answers = req.answers if req.answers else parse_ocr_text_to_answers(ocr_text, rubric)

        submission = await grade_student_submission(
            session=session,
            student_id=req.student_id,
            student_name=req.student_name,
            seat_number=req.seat_number,
            student_answers=answers,
            ocr_raw_text=ocr_text,
            image_path=str(saved_path or ""),
            source_device="raspberry_pi",
            use_ollama=req.use_ollama,
        )

        detail = get_session_detail(req.session_id)
        return {
            "status": "success",
            "response_type": "grading_result",
            "submission": submission,
            "content": detail,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ラズパイスキャン採点エラー: {exc}") from exc


@router.post("/scan-multipart")
async def scan_from_raspi_multipart_api(
    session_id: str = Form("session_default_1a"),
    student_id: str = Form("S01"),
    student_name: str = Form("佐藤 陽葵"),
    seat_number: int = Form(1),
    strictness: Optional[str] = Form(None),
    file: UploadFile = File(...),
) -> Dict[str, Any]:
    """multipart/form-data で画像ファイルを直接POSTしたい場合のエンドポイント。"""
    raw_bytes = await file.read()
    overrides = {student_id: strictness} if strictness else None
    session = create_or_get_session(session_id=session_id, student_overrides=overrides)
    saved_path = save_uploaded_image(image_bytes=raw_bytes, student_id=student_id)
    ocr_text = run_ocr_on_image(saved_path)
    answers = parse_ocr_text_to_answers(ocr_text, session.get("rubric", DEFAULT_RUBRIC))

    submission = await grade_student_submission(
        session=session,
        student_id=student_id,
        student_name=student_name,
        seat_number=seat_number,
        student_answers=answers,
        ocr_raw_text=ocr_text,
        image_path=str(saved_path or ""),
        source_device="raspberry_pi_multipart",
    )
    return {
        "status": "success",
        "response_type": "grading_result",
        "submission": submission,
        "content": get_session_detail(session_id),
    }


# ============================================================
# 4. 先生によるワンクリック修正・生徒別「優しめ」再採点・一括承認
# ============================================================

@router.post("/override")
async def teacher_override_api(req: TeacherOverrideRequest) -> Dict[str, Any]:
    """
    先生が `GradingResultWidget.tsx` 上で ○/△/× ボタンや点数を変更したとき、
    または特定の生徒だけ「優しめ (lenient)」に切り替えて再採点するときに呼ばれる。
    """
    try:
        # 生徒別の厳しさ変更が指定された場合は、その生徒だけ指定厳しさで再採点する
        if req.student_strictness in ("strict", "standard", "lenient"):
            detail_before = get_session_detail(req.session_id)
            overrides = dict(detail_before.get("student_overrides") or {})
            target_sub = next(
                (s for s in detail_before["submissions"] if s["submission_id"] == req.submission_id),
                None,
            )
            if target_sub:
                stu_id = str(target_sub["student_id"])
                overrides[stu_id] = req.student_strictness
                session = create_or_get_session(
                    session_id=req.session_id,
                    strictness=detail_before.get("strictness", "standard"),
                    rescue_threshold=detail_before.get("rescue_threshold", 30),
                    rescue_enabled=detail_before.get("rescue_enabled", True),
                    student_overrides=overrides,
                )
                ans_dict = {
                    str(a["question_id"]): str(a.get("student_answer", ""))
                    for a in target_sub.get("answers", [])
                }
                await grade_student_submission(
                    session=session,
                    student_id=stu_id,
                    student_name=str(target_sub["student_name"]),
                    seat_number=int(target_sub.get("seat_number", 0)),
                    student_answers=ans_dict,
                    ocr_raw_text=str(target_sub.get("ocr_raw_text", "")),
                    image_path=str(target_sub.get("image_path", "")),
                    source_device=str(target_sub.get("source_device", "web")),
                )
                return {
                    "status": "success",
                    "response_type": "grading_result",
                    "content": get_session_detail(req.session_id),
                }

        updated_detail = update_teacher_override(
            submission_id=req.submission_id,
            question_id=req.question_id,
            new_mark=req.new_mark,
            new_points=req.new_points,
            approve_submission=req.approve_submission,
        )
        return {
            "status": "success",
            "response_type": "grading_result",
            "content": updated_detail,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"採点修正エラー: {exc}") from exc


@router.post("/bulk-approve")
async def bulk_approve_api(req: BulkApproveRequest) -> Dict[str, Any]:
    """確信度『高』（必要に応じて『中』も）の採点結果をワンクリックで一括確定する。"""
    try:
        updated_detail = bulk_approve_high_confidence(
            session_id=req.session_id,
            include_medium=req.include_medium,
        )
        return {
            "status": "success",
            "response_type": "grading_result",
            "content": updated_detail,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"一括承認エラー: {exc}") from exc