import React from "react";
import clsx from "clsx";
import sidebarDefaultsJson from "../data/sidebarDefaults.json";
import type { PublicLinkItem, SettingsModalType, SkillItem } from "../types";

const SKILLS = sidebarDefaultsJson.skills as SkillItem[];
const THEMES = sidebarDefaultsJson.themes as string[];

const MODAL_TITLES: Record<Exclude<SettingsModalType, "subscription">, string> = {
  personal_intelligence: "🧠 パーソナルインテリジェンス設定",
  skills: "🧩 スキル (Skills) 管理",
  gemini: "✨ Gemini ＆ AIモデル連携",
  theme: "🎨 テーマ設定",
  tasks: "✅ タスクの設定",
  browser: "🌐 ブラウザ連携設定",
  watermark: "🔍 電子透かし (SynthID / LSBステガノグラフィー)",
  download_data: "📥 大事なデータのダウンロード（一括バックアップ）",
  public_links: "🔗 公開リンクの管理",
};

interface SettingsDetailModalProps {
  activeModal: Exclude<SettingsModalType, "subscription">;
  selectedModel: string;
  personalIntelEnabled: boolean;
  onChangePersonalIntel: (enabled: boolean) => void;
  watermarkEnabled: boolean;
  onChangeWatermark: (enabled: boolean) => void;
  currentThemeName: string;
  onSelectTheme: (theme: string) => void;
  publicLinks: PublicLinkItem[];
  onDeletePublicLink: (id: string) => void;
  onOpenSubscription: () => void;
  onOpenTasksPage: () => void;
  onLaunchPointsBrowser: () => void;
  onDownloadData: () => void;
  onClose: () => void;
}

export const SettingsDetailModal: React.FC<SettingsDetailModalProps> = ({
  activeModal,
  selectedModel,
  personalIntelEnabled,
  onChangePersonalIntel,
  watermarkEnabled,
  onChangeWatermark,
  currentThemeName,
  onSelectTheme,
  publicLinks,
  onDeletePublicLink,
  onOpenSubscription,
  onOpenTasksPage,
  onLaunchPointsBrowser,
  onDownloadData,
  onClose,
}) => {
  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-2 sm:p-4 backdrop-blur-xs"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="bg-gray-900 border border-gray-700 rounded-2xl max-w-lg w-full p-4 sm:p-5 text-gray-100 shadow-2xl space-y-4 max-h-[92vh] overflow-y-auto"
      >
        <div className="flex items-center justify-between border-b border-gray-800 pb-3">
          <h3 className="font-bold text-base text-amber-300">{MODAL_TITLES[activeModal]}</h3>
          <button
            type="button"
            onClick={onClose}
            className="px-2.5 py-1 rounded-lg bg-gray-800 hover:bg-gray-700 text-gray-300 hover:text-white text-xs font-bold"
          >
            ✕ 閉じる
          </button>
        </div>

        {activeModal === "personal_intelligence" && (
          <div className="space-y-3 text-xs text-gray-300">
            <p>
              過去の会話履歴・AI学習メモ・高評価リスト（ダジャレ判定含む）・価値観レーダー診断の結果を回答へ自動反映します。
            </p>
            <label className="flex items-center justify-between p-3 rounded-xl bg-gray-800 border border-gray-700 cursor-pointer">
              <span className="font-bold text-white">パーソナルインテリジェンスを有効化</span>
              <input
                type="checkbox"
                checked={personalIntelEnabled}
                onChange={(e) => onChangePersonalIntel(e.target.checked)}
                className="w-4 h-4 accent-emerald-500"
              />
            </label>
          </div>
        )}

        {activeModal === "skills" && (
          <div className="space-y-2 text-xs">
            {SKILLS.map((sk) => (
              <div
                key={sk.name}
                className="p-2.5 rounded-lg bg-gray-800 border border-gray-700 flex items-center justify-between gap-2"
              >
                <span className="font-semibold text-white">{sk.name}</span>
                <span className="text-[11px] px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-300 font-bold shrink-0">
                  {sk.status}
                </span>
              </div>
            ))}
          </div>
        )}

        {activeModal === "gemini" && (
          <div className="space-y-3 text-xs text-gray-300">
            <p>
              現在選択中の推論モデル: <strong className="text-amber-300">{selectedModel}</strong>
            </p>
            <div className="p-3 rounded-lg bg-gray-800 border border-gray-700 space-y-1.5">
              <div>
                ・無料枠: <code className="text-emerald-300">to_model_local</code> /{" "}
                <code className="text-emerald-300">ollama_qwen_local</code>
              </div>
              <div>
                ・1円Pro枠: <code className="text-amber-300">to_model_pro_hybrid</code> /{" "}
                <code className="text-amber-300">to_model_ultra_agent</code>
              </div>
            </div>
            <button
              type="button"
              onClick={onOpenSubscription}
              className="w-full py-2 rounded-lg bg-amber-600 hover:bg-amber-500 text-white font-bold"
            >
              定期購入の管理（モデル切替）へ移動
            </button>
          </div>
        )}

        {activeModal === "theme" && (
          <div className="space-y-2.5 text-xs">
            {THEMES.map((theme) => (
              <button
                key={theme}
                type="button"
                onClick={() => onSelectTheme(theme)}
                className={clsx(
                  "w-full p-3 rounded-lg border text-left flex items-center justify-between",
                  currentThemeName === theme
                    ? "bg-blue-600/20 border-blue-500 text-white font-bold"
                    : "bg-gray-800 border-gray-700 text-gray-300 hover:bg-gray-750"
                )}
              >
                <span>{theme}</span>
                <span>{currentThemeName === theme ? "適用中" : "選択"}</span>
              </button>
            ))}
          </div>
        )}

        {activeModal === "tasks" && (
          <div className="space-y-3 text-xs text-gray-300">
            <p>
              バックグラウンドAIタスク（RAGインデックス作成・OCR解析・自己分析）の実行状態を確認します。
            </p>
            <button
              type="button"
              onClick={onOpenTasksPage}
              className="w-full py-2 rounded-lg bg-blue-600 hover:bg-blue-500 text-white font-bold"
            >
              AIメモリー＆タスク画面を開く
            </button>
          </div>
        )}

        {activeModal === "browser" && (
          <div className="space-y-3 text-xs text-gray-300">
            <p>
              50音順の歴史・偉人ポイント専用サブブラウザや、SSRF保護つきリモートAPIプローバーを起動できます。
            </p>
            <button
              type="button"
              onClick={onLaunchPointsBrowser}
              className="w-full py-2 rounded-lg bg-amber-600 hover:bg-amber-500 text-white font-bold"
            >
              🌐 歴史・偉人ポイント一覧ブラウザを別窓で開く
            </button>
          </div>
        )}

        {activeModal === "watermark" && (
          <div className="space-y-3 text-xs text-gray-300">
            <p>
              生成した画像・図解OCRチャンク・2D→3D変換用PSDファイル（<code>psd_handler.py</code>
              ）にLSBステガノグラフィー（電子透かし・AI意図メタデータ）を埋め込み・検証します。
            </p>
            <label className="flex items-center justify-between p-3 rounded-xl bg-gray-800 border border-gray-700 cursor-pointer">
              <span className="font-bold text-white">LSB電子透かし・メタデータ自動付与</span>
              <input
                type="checkbox"
                checked={watermarkEnabled}
                onChange={(e) => onChangeWatermark(e.target.checked)}
                className="w-4 h-4 accent-emerald-500"
              />
            </label>
          </div>
        )}

        {activeModal === "download_data" && (
          <div className="space-y-3 text-xs text-gray-300">
            <p>
              AI学習メモ、歴史ポイント、サブスクリプション＆ローカル擬似決済の取引台帳、ガチャ所持ユニット一覧を1つのJSONファイルとして手元にダウンロード保存できます。
            </p>
            <button
              type="button"
              onClick={onDownloadData}
              className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-bold shadow-lg"
            >
              📥 今すぐ大事なデータをJSONでダウンロード保存
            </button>
          </div>
        )}

        {activeModal === "public_links" && (
          <div className="space-y-2.5 text-xs">
            {publicLinks.map((lnk) => (
              <div
                key={lnk.id}
                className="p-3 rounded-lg bg-gray-800 border border-gray-700 flex items-center justify-between gap-2"
              >
                <div className="truncate">
                  <div className="font-bold text-white">{lnk.title}</div>
                  <div className="text-[11px] text-blue-400 truncate">{lnk.url}</div>
                </div>
                <button
                  type="button"
                  onClick={() => onDeletePublicLink(lnk.id)}
                  className="px-2 py-1 rounded bg-rose-950/80 border border-rose-700 text-rose-300 text-[10px] shrink-0"
                >
                  削除
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
