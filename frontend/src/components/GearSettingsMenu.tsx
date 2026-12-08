import React from "react";
import type { SettingsModalType } from "../types";

interface GearSettingsMenuProps {
  watermarkEnabled: boolean;
  publicLinksCount: number;
  onSelectModal: (modal: SettingsModalType) => void;
  onClose: () => void;
}

export const GearSettingsMenu: React.FC<GearSettingsMenuProps> = ({
  watermarkEnabled,
  publicLinksCount,
  onSelectModal,
  onClose,
}) => {
  return (
    <div className="absolute bottom-14 left-2 right-2 md:right-auto md:w-72 rounded-2xl bg-gray-950 border border-gray-700 shadow-2xl py-2 z-50 text-gray-100 space-y-0.5 max-h-[75vh] overflow-y-auto">
      <div className="px-3.5 py-2 border-b border-gray-800 flex items-center justify-between">
        <span className="font-bold text-xs text-amber-400">⚙️ その他の設定メニュー</span>
        <button
          type="button"
          onClick={onClose}
          className="text-gray-400 hover:text-white text-sm px-1"
          aria-label="設定メニューを閉じる"
        >
          ✕
        </button>
      </div>

      {/* 使用量上限 (無限大) */}
      <div className="px-3.5 py-2.5 flex items-center justify-between bg-gray-900/60 border-b border-gray-800/80">
        <div className="flex items-center gap-2.5">
          <span className="text-base">♾️</span>
          <div>
            <div className="text-xs font-bold text-white">使用量上限</div>
            <div className="text-[10px] text-emerald-400">ローカル＆ハイブリッド無制限</div>
          </div>
        </div>
        <span className="px-2 py-0.5 rounded-full bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 font-extrabold text-xs">
          ∞ 無限大
        </span>
      </div>

      {/* アップグレード機能はないです */}
      <div className="px-3.5 py-2 flex items-center justify-between text-gray-400 bg-gray-900/30 border-b border-gray-800/60">
        <div className="flex items-center gap-2.5">
          <span className="text-base">🚫</span>
          <div>
            <div className="text-xs font-medium text-gray-300">アップグレード機能はないです</div>
            <div className="text-[10px] text-gray-500">高額プランなし（無料/1円で全開放）</div>
          </div>
        </div>
        <span className="text-[10px] text-gray-500">固定</span>
      </div>

      <button
        type="button"
        onClick={() => onSelectModal("theme")}
        className="w-full px-3.5 py-2 text-left hover:bg-gray-800 flex items-center justify-between transition"
      >
        <div className="flex items-center gap-2.5">
          <span className="text-base">🎨</span>
          <div>
            <div className="text-xs font-medium text-gray-200">テーマ</div>
            <div className="text-[10px] text-gray-400">Default / Future Purple / Alexandros</div>
          </div>
        </div>
        <span className="text-[10px] text-gray-400">変更</span>
      </button>

      <button
        type="button"
        onClick={() => onSelectModal("tasks")}
        className="w-full px-3.5 py-2 text-left hover:bg-gray-800 flex items-center justify-between transition"
      >
        <div className="flex items-center gap-2.5">
          <span className="text-base">✅</span>
          <div>
            <div className="text-xs font-medium text-gray-200">タスクの設定</div>
            <div className="text-[10px] text-gray-400">バックグラウンドAIタスク管理</div>
          </div>
        </div>
        <span className="text-[10px] text-gray-400">管理</span>
      </button>

      <button
        type="button"
        onClick={() => onSelectModal("browser")}
        className="w-full px-3.5 py-2 text-left hover:bg-gray-800 flex items-center justify-between transition"
      >
        <div className="flex items-center gap-2.5">
          <span className="text-base">🌐</span>
          <div>
            <div className="text-xs font-medium text-gray-200">ブラウザ連携</div>
            <div className="text-[10px] text-gray-400">50音順サブブラウザ・SSRF安全検証</div>
          </div>
        </div>
        <span className="text-[10px] text-gray-400">開く</span>
      </button>

      <button
        type="button"
        onClick={() => onSelectModal("watermark")}
        className="w-full px-3.5 py-2 text-left hover:bg-gray-800 flex items-center justify-between transition"
      >
        <div className="flex items-center gap-2.5">
          <span className="text-base">🔍</span>
          <div>
            <div className="text-xs font-medium text-gray-200">電子透かし (LSB / SynthID)</div>
            <div className="text-[10px] text-gray-400">画像・PSDステガノグラフィー検証</div>
          </div>
        </div>
        <span className="text-[10px] text-emerald-400">
          {watermarkEnabled ? "有効" : "無効"}
        </span>
      </button>

      <button
        type="button"
        onClick={() => onSelectModal("public_links")}
        className="w-full px-3.5 py-2 text-left hover:bg-gray-800 flex items-center justify-between transition"
      >
        <div className="flex items-center gap-2.5">
          <span className="text-base">🔗</span>
          <div>
            <div className="text-xs font-medium text-gray-200">公開リンクの管理</div>
            <div className="text-[10px] text-gray-400">共有URL・スナップショット一覧</div>
          </div>
        </div>
        <span className="text-[10px] text-gray-400">{publicLinksCount}件</span>
      </button>
    </div>
  );
};
