from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from api.services.tools.gis import (
    AddressGeocoder,
    HazardChecker,
    SpotManager,
    export_geojson_to_html_file,
    export_geojson_to_html_string,
    parse_gpx_to_geojson,
)

router = APIRouter(prefix="/api/gis", tags=["gis"])

# 共有ツールインスタンス
spot_manager = SpotManager()
address_geocoder = AddressGeocoder()
hazard_checker = HazardChecker()


def _get_workspace_dir() -> Path:
    """backend/data/gis_workspaces ディレクトリを解決する"""
    cwd = Path.cwd().resolve()
    if (cwd / "backend").is_dir():
        target = cwd / "backend" / "data" / "gis_workspaces"
    else:
        target = cwd / "data" / "gis_workspaces"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _save_geojson_unique(geojson: dict[str, Any], base_name: str) -> Path:
    """重複しない連番ファイル名で GeoJSON を保存する"""
    save_dir = _get_workspace_dir()
    safe_base = "".join(c for c in base_name if c.isalnum() or c in ("_", "-")).strip() or "workspace"

    target = save_dir / f"{safe_base}.geojson"
    counter = 1
    while target.exists():
        target = save_dir / f"{safe_base}_{counter:02d}.geojson"
        counter += 1

    target.write_text(
        json.dumps(geojson, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return target


# ======================================================================
# Pydantic リクエストモデル
# ======================================================================


class SaveGeoJsonRequest(BaseModel):
    name: str = Field(default="workspace", description="保存するファイル名（拡張子不要）")
    geojson: dict[str, Any] = Field(..., description="GeoJSON本体")


class SpotCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, description="スポット名")
    lon: float = Field(..., description="経度")
    lat: float = Field(..., description="緯度")
    category: str = Field(default="その他", description="カテゴリ（カフェ・温泉など）")
    memo: str = Field(default="", description="メモ")
    photo_path: str = Field(default="", description="写真ファイルのパスまたはURL")
    rating: float | None = Field(default=None, ge=0.0, le=5.0, description="評価(0〜5)")
    tags: list[str] = Field(default_factory=list, description="タグ一覧")


class SpotUpdateRequest(BaseModel):
    name: str | None = None
    lon: float | None = None
    lat: float | None = None
    category: str | None = None
    memo: str | None = None
    photo_path: str | None = None
    rating: float | None = Field(default=None, ge=0.0, le=5.0)
    tags: list[str] | None = None


class GeocodeBatchRequest(BaseModel):
    items: list[str | dict[str, Any]] = Field(
        ...,
        min_length=1,
        description="住所文字列のリスト、または {name, address, ...} 辞書のリスト",
    )
    address_key: str = Field(default="address")
    name_key: str = Field(default="name")
    save_workspace: bool = Field(default=True, description="結果をGeoJSONとして保存するか")
    workspace_name: str = Field(default="geocoded_points")


class HazardLocationItem(BaseModel):
    label: str = Field(default="対象地点")
    lon: float
    lat: float


class HazardCheckRequest(BaseModel):
    locations: list[HazardLocationItem] = Field(..., min_length=1)
    nearby_radius_m: float = Field(default=100.0, ge=0.0, description="近接判定距離（メートル）")


class ExportWebMapRequest(BaseModel):
    geojson: dict[str, Any] = Field(..., description="埋め込むGeoJSON")
    title: str = Field(default="To GIS 共有マップ")
    description: str = Field(default="")
    filename: str = Field(default="shared_map.html")
    center_lat: float = Field(default=35.6580)
    center_lon: float = Field(default=139.7016)
    zoom: int = Field(default=15, ge=1, le=18)
    enable_historical_overlay: bool = Field(default=True)
    save_file: bool = Field(default=True, description="ローカルにHTMLファイルを保存するか")


# ======================================================================
# 1. GeoJSON ワークスペース管理
# ======================================================================


@router.get("/workspaces")
async def list_gis_workspaces() -> dict[str, Any]:
    """保存済みの GeoJSON ワークスペース一覧を返す"""
    save_dir = _get_workspace_dir()
    files = sorted(
        save_dir.glob("*.geojson"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    items = [
        {
            "filename": f.name,
            "size_bytes": f.stat().st_size,
            "updated_at": f.stat().st_mtime,
        }
        for f in files
    ]
    return {"status": "success", "count": len(items), "workspaces": items}


@router.get("/workspaces/{filename}")
async def get_gis_workspace(filename: str) -> dict[str, Any]:
    """指定した GeoJSON ファイルの中身を取得する"""
    safe_name = Path(filename).name
    if not safe_name.endswith(".geojson"):
        raise HTTPException(status_code=400, detail="対象は .geojson ファイルのみです。")

    target = _get_workspace_dir() / safe_name
    if not target.is_file():
        raise HTTPException(status_code=404, detail="指定されたワークスペースが見つかりません。")

    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        return {"status": "success", "filename": safe_name, "geojson": data}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"読み込みエラー: {exc}") from exc


@router.post("/workspaces")
async def save_gis_workspace(req: SaveGeoJsonRequest) -> dict[str, Any]:
    """GeoJSON を手動で保存する"""
    try:
        target = _save_geojson_unique(req.geojson, req.name)
        return {
            "status": "success",
            "filename": target.name,
            "saved_path": str(target),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"保存エラー: {exc}") from exc


# ======================================================================
# 2. GPX ファイル解析
# ======================================================================


@router.post("/gpx/upload")
async def upload_gpx_file(file: UploadFile = File(...)) -> dict[str, Any]:
    """アップロードされた .gpx ファイルを解析して GeoJSON 保存＆統計情報を返す"""
    if not file.filename or not file.filename.lower().endswith(".gpx"):
        raise HTTPException(status_code=400, detail=".gpx ファイルをアップロードしてください。")

    try:
        raw_bytes = await file.read()
        xml_text = raw_bytes.decode("utf-8", errors="replace")
        geojson_data, stats = parse_gpx_to_geojson(xml_text)
        target = _save_geojson_unique(geojson_data, Path(file.filename).stem or "gpx_track")

        return {
            "status": "success",
            "filename": target.name,
            "saved_path": str(target),
            "geojson": geojson_data,
            "gpx_stats": stats,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"GPX解析エラー: {exc}") from exc


# ======================================================================
# 3. お気に入りスポット管理 (SpotManager)
# ======================================================================


@router.get("/spots")
async def search_favorite_spots(
    q: str = Query(default="", description="キーワード検索"),
    category: str = Query(default="", description="カテゴリ絞り込み"),
    tag: str = Query(default="", description="タグ絞り込み"),
    center_lon: float | None = Query(default=None, description="中心経度"),
    center_lat: float | None = Query(default=None, description="中心緯度"),
    radius_m: float | None = Query(default=None, ge=0.0, description="検索半径(m)"),
) -> dict[str, Any]:
    """お気に入りスポットを検索し GeoJSON 形式で返す"""
    geojson = spot_manager.search_spots(
        query=q,
        category=category,
        tag=tag,
        center_lon=center_lon,
        center_lat=center_lat,
        radius_m=radius_m,
    )
    return {
        "status": "success",
        "count": len(geojson.get("features", [])),
        "geojson": geojson,
    }


@router.get("/spots/categories")
async def list_spot_categories() -> dict[str, Any]:
    """登録済みカテゴリ一覧を返す"""
    return {
        "status": "success",
        "categories": spot_manager.list_categories(),
    }


@router.post("/spots")
async def create_favorite_spot(req: SpotCreateRequest) -> dict[str, Any]:
    """お気に入りスポットを新規登録する"""
    feature = spot_manager.add_spot(
        name=req.name,
        lon=req.lon,
        lat=req.lat,
        category=req.category,
        memo=req.memo,
        photo_path=req.photo_path,
        rating=req.rating,
        tags=req.tags,
    )
    return {
        "status": "success",
        "spot": feature,
        "saved_path": str(spot_manager.geojson_path),
    }


@router.put("/spots/{spot_id}")
async def update_favorite_spot(spot_id: str, req: SpotUpdateRequest) -> dict[str, Any]:
    """ID指定でお気に入りスポットを更新する"""
    updated = spot_manager.update_spot(
        spot_id,
        name=req.name,
        category=req.category,
        memo=req.memo,
        photo_path=req.photo_path,
        rating=req.rating,
        tags=req.tags,
        lon=req.lon,
        lat=req.lat,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="指定されたスポットが見つかりません。")
    return {"status": "success", "spot": updated}


@router.delete("/spots/{spot_id}")
async def delete_favorite_spot(spot_id: str) -> dict[str, Any]:
    """ID指定でお気に入りスポットを削除する"""
    deleted = spot_manager.delete_spot(spot_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="指定されたスポットが見つかりません。")
    return {"status": "success", "deleted_id": spot_id}


# ======================================================================
# 4. 住所一括ジオコーディング (AddressGeocoder)
# ======================================================================


@router.post("/geocode")
async def geocode_addresses(req: GeocodeBatchRequest) -> dict[str, Any]:
    """住所リストを一括で緯度経度に変換して GeoJSON を返す"""
    try:
        geojson, summary = address_geocoder.geocode_addresses_to_geojson(
            req.items,
            address_key=req.address_key,
            name_key=req.name_key,
        )
        saved_path = ""
        if req.save_workspace and geojson.get("features"):
            target = _save_geojson_unique(geojson, req.workspace_name)
            saved_path = str(target)

        return {
            "status": "success",
            "summary": summary,
            "saved_path": saved_path,
            "geojson": geojson,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ジオコーディングエラー: {exc}") from exc


# ======================================================================
# 5. ハザードマップ確認 (HazardChecker)
# ======================================================================


@router.get("/hazards/layers")
async def list_hazard_layers() -> dict[str, Any]:
    """backend/data/gis_hazards/ に配置されているハザードレイヤ一覧を返す"""
    layers = hazard_checker.load_hazard_layers()
    return {
        "status": "success",
        "hazard_dir": str(hazard_checker.hazard_dir),
        "count": len(layers),
        "layers": [
            {
                "layer_name": l["layer_name"],
                "feature_count": len(l["features"]),
            }
            for l in layers
        ],
    }


@router.post("/hazards/check")
async def check_hazard_risk(req: HazardCheckRequest) -> dict[str, Any]:
    """自宅・職場など1件以上の座標についてハザード重なり判定を行う"""
    try:
        locations = [loc.model_dump() for loc in req.locations]
        reports, result_geojson = hazard_checker.check_multiple_points(
            locations,
            nearby_radius_m=req.nearby_radius_m,
        )
        return {
            "status": "success",
            "reports": reports,
            "geojson": result_geojson,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ハザード判定エラー: {exc}") from exc


# ======================================================================
# 6. スタンドアロン Web地図 HTML エクスポート (webmap_exporter)
# ======================================================================


@router.post("/export/html")
async def export_webmap_html(req: ExportWebMapRequest) -> dict[str, Any]:
    """GeoJSON と Leaflet を1枚のスタンドアロン HTML として生成・保存する"""
    try:
        saved_path = ""
        if req.save_file:
            path = export_geojson_to_html_file(
                req.geojson,
                filename=req.filename,
                title=req.title,
                description=req.description,
                center_lat=req.center_lat,
                center_lon=req.center_lon,
                zoom=req.zoom,
                enable_historical_overlay=req.enable_historical_overlay,
            )
            saved_path = str(path)
            html_content = path.read_text(encoding="utf-8")
        else:
            html_content = export_geojson_to_html_string(
                req.geojson,
                title=req.title,
                description=req.description,
                center_lat=req.center_lat,
                center_lon=req.center_lon,
                zoom=req.zoom,
                enable_historical_overlay=req.enable_historical_overlay,
            )

        return {
            "status": "success",
            "saved_path": saved_path,
            "html": html_content,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"HTML出力エラー: {exc}") from exc


@router.post("/export/html/preview", response_class=HTMLResponse)
async def preview_webmap_html(req: ExportWebMapRequest) -> HTMLResponse:
    """生成した Web地図 HTML をそのままブラウザ描画用に返す"""
    html_content = export_geojson_to_html_string(
        req.geojson,
        title=req.title,
        description=req.description,
        center_lat=req.center_lat,
        center_lon=req.center_lon,
        zoom=req.zoom,
        enable_historical_overlay=req.enable_historical_overlay,
    )
    return HTMLResponse(content=html_content)