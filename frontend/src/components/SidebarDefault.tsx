// SidebarDefault.tsx
import React, { useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import clsx from "clsx";

import navItemsJson from "./sidebar/data/navItems.json";
import sidebarDefaultsJson from "./sidebar/data/sidebarDefaults.json";
import type { NavItem, PublicLinkItem, SettingsModalType } from "./sidebar/types";
import { useSwipeToClose } from "./sidebar/hooks/useSwipeToClose";
import { useSidebarData } from "./sidebar/hooks/useSidebarData";
import { launchPointsBrowser } from "./sidebar/utils/launchPointsBrowser";
import { GearSettingsMenu } from "./sidebar/components/GearSettingsMenu";
import { SubscriptionModal } from "./sidebar/components/SubscriptionModal";
import { SettingsDetailModal } from "./sidebar/components/SettingsDetailModal";
import { HistoricalPointsModal } from "./sidebar/components/HistoricalPointsModal";

export type { HistoricalPersonaPoint } from "./sidebar/types";

const NAV_ITEMS = navItemsJson as NavItem[];
const DEFAULT_PUBLIC_LINKS = sidebarDefaultsJson.defaultPublicLinks as PublicLinkItem[];
const SKILLS_COUNT = sidebarDefaultsJson.skills.length;

export default function SidebarDefault(): React.ReactElement {
  const navigate = useNavigate();

  // モバイル開閉 / PC開閉 / PC折りたたみ（アイコンのみ表示）
  const [isMobileOpen, setIsMobileOpen] = useState(false);
  const [isDesktopOpen, setIsDesktopOpen] = useState<boolean>(() => {
    try {
      return localStorage.getItem("sidebar_desktop_open") !== "false";
    } catch {
      return true;
    }
  });
  const [isCollapsed, setIsCollapsed] = useState<boolean>(() => {
    try {
      return localStorage.getItem("sidebar_collapsed") === "true";
    } catch {
      return false;
    }
  });

  // モーダル・設定メニューの状態
  const [isPointModalOpen, setIsPointModalOpen] = useState(false);
  const [selectedPersonaId, setSelectedPersonaId] = useState<string>("fujiwara_seika");
  const [isGearMenuOpen, setIsGearMenuOpen] = useState(false);
  const [activeSettingsModal, setActiveSettingsModal] = useState<SettingsModalType | null>(null);

  // ローカル設定トグル
  const [personalIntelEnabled, setPersonalIntelEnabled] = useState(true);
  const [watermarkEnabled, setWatermarkEnabled] = useState(true);
  const [currentThemeName, setCurrentThemeName] = useState("Default (標準テーマ)");
  const [publicLinks, setPublicLinks] = useState<PublicLinkItem[]>(DEFAULT_PUBLIC_LINKS);

  // メモ・サブスク・ガチャ・API同期ロジック
  const {
    memos,
    subState,
    subToast,
    setSubToast,
    handleChargeDeposit,
    handleSubscribeOneYen,
    handleCancelSubscription,
    handlePullGacha,
    handleDownloadImportantData,
  } = useSidebarData();

  // スマホ用：左スワイプでサイドバーを閉じる制御
  const { isSwiping, swipeStyle, touchHandlers } = useSwipeToClose({
    enabled: isMobileOpen,
    onClose: () => setIsMobileOpen(false),
    threshold: 80,
  });

  const setDesktopOpenPersisted = (next: boolean) => {
    setIsDesktopOpen(next);
    try {
      localStorage.setItem("sidebar_desktop_open", String(next));
    } catch {}
  };

  const toggleCollapse = () => {
    setIsCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem("sidebar_collapsed", String(next));
      } catch {}
      return next;
    });
  };

  const handleCloseSidebar = () => {
    setIsGearMenuOpen(false);
    setIsMobileOpen(false);
    setDesktopOpenPersisted(false);
  };

  const handleOpenSidebar = () => {
    setIsMobileOpen(true);
    setDesktopOpenPersisted(true);
  };

  const openSettingsModal = (modal: SettingsModalType) => {
    setIsGearMenuOpen(false);
    setIsMobileOpen(false);
    setActiveSettingsModal(modal);
  };

  const handleLaunchPoints = (targetId: string) => {
    if (launchPointsBrowser(targetId)) {
      setIsPointModalOpen(false);
    }
  };

  return (
    <>
      {/* サイドバー展開ボタン（スマホ常時 + PCでサイドバーを閉じている時に表示） */}
      <button
        type="button"
        onClick={handleOpenSidebar}
        aria-label="サイドバーを開く"
        className={clsx(
          "fixed top-3 left-3 z-40 px-3 py-2 bg-gray-900/95 hover:bg-gray-800 border border-gray-700 text-white rounded-lg shadow-lg items-center gap-1.5 text-sm font-bold transition-colors",
          isDesktopOpen ? "flex md:hidden" : "flex"
        )}
      >
        <span>☰</span>
        <span className="text-xs">メニュー</span>
      </button>

      {/* スマホ用背景オーバーレイ */}
      {isMobileOpen && (
        <div
          className="md:hidden fixed inset-0 bg-black/60 z-40 backdrop-blur-xs"
          onClick={() => setIsMobileOpen(false)}
        />
      )}

      {/* サイドバー本体（スマホ時は92vw＋左スワイプ対応、PC時は開閉＆w-64↔w-16折りたたみ対応） */}
      <aside
        {...touchHandlers}
        style={swipeStyle}
        className={clsx(
          "fixed inset-y-0 left-0 z-50 bg-gray-900 text-gray-100 flex flex-col h-[100dvh] flex-shrink-0 border-r border-gray-800",
          !isSwiping && "transition-all duration-300 ease-in-out",
          isDesktopOpen ? "md:relative md:translate-x-0" : "md:hidden",
          isCollapsed ? "w-[92vw] max-w-md md:w-16" : "w-[92vw] max-w-md md:w-64",
          isMobileOpen ? "translate-x-0" : "-translate-x-full"
        )}
      >
        {/* ヘッダー：Logo + 折りたたみ/閉じるボタン */}
        <div
          className={clsx(
            "p-3.5 sm:p-4 border-b border-gray-800 flex items-center gap-2",
            isCollapsed ? "justify-between md:flex-col md:px-2" : "justify-between"
          )}
        >
          <div className={clsx("flex items-center gap-2", isCollapsed && "md:hidden")}>
            <span className="text-2xl">✨</span>
            <span className="font-bold text-lg whitespace-nowrap">Project To</span>
          </div>

          <div className="flex items-center gap-1">
            {/* デスクトップ用 折りたたみトグル */}
            <button
              type="button"
              onClick={toggleCollapse}
              className="hidden md:flex items-center justify-center w-8 h-8 rounded-md text-gray-400 hover:text-white hover:bg-gray-800 transition-colors"
              title={isCollapsed ? "サイドバーを展開" : "アイコンのみに折りたたむ"}
              aria-label={isCollapsed ? "サイドバーを展開" : "サイドバーを折りたたむ"}
            >
              {isCollapsed ? "»" : "«"}
            </button>

            {/* PC・スマホ共通 サイドバーを閉じるボタン */}
            <button
              type="button"
              onClick={handleCloseSidebar}
              title="サイドバーを閉じる"
              aria-label="サイドバーを閉じる"
              className={clsx(
                "rounded-lg bg-gray-800 hover:bg-gray-700 border border-gray-700 text-gray-200 hover:text-white text-xs font-bold flex items-center justify-center gap-1 transition-colors",
                isCollapsed ? "px-2.5 py-1.5 md:w-8 md:h-8 md:p-0" : "px-2.5 py-1.5"
              )}
            >
              <span>✕</span>
              <span className={clsx(isCollapsed && "md:hidden")}>閉じる</span>
            </button>
          </div>
        </div>

        {/* New Chat */}
        <div className={clsx("p-3 sm:p-4 pb-2", isCollapsed && "md:px-2")}>
          <button
            type="button"
            onClick={() => {
              setIsMobileOpen(false);
              navigate("/");
            }}
            title="新しいチャット"
            className="flex items-center justify-center gap-2 w-full py-2.5 bg-blue-600 hover:bg-blue-500 text-white rounded-lg font-medium transition-colors"
          >
            <span className="text-xl leading-none">+</span>
            <span className={clsx(isCollapsed && "md:hidden")}>新しいチャット</span>
          </button>
        </div>

        {/* Body (スクロール領域) */}
        <div className="flex-1 overflow-y-auto flex flex-col px-2.5 sm:px-2 space-y-4">
          {/* 偉人・日本史・世界史 試験ポイント呼び出し */}
          <div className={clsx("mt-2", isCollapsed ? "px-0.5 md:px-0" : "px-0.5")}>
            <button
              type="button"
              onClick={() => {
                setIsMobileOpen(false);
                setIsPointModalOpen(true);
              }}
              title="偉人・歴史ポイント呼出（50音順）"
              className={clsx(
                "w-full py-2.5 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-300 text-xs font-bold flex items-center transition-all shadow-sm",
                isCollapsed ? "px-3 justify-between md:px-0 md:justify-center" : "px-3 justify-between"
              )}
            >
              <span className="flex items-center gap-1.5">
                <span className="text-base">🎓</span>
                <span className={clsx(isCollapsed && "md:hidden")}>偉人・歴史ポイント呼出</span>
              </span>
              <span
                className={clsx(
                  "text-[10px] bg-amber-500/30 text-amber-200 px-1.5 py-0.5 rounded",
                  isCollapsed && "md:hidden"
                )}
              >
                50音順
              </span>
            </button>
          </div>

          {/* クイック設定 */}
          <div className="border-t border-gray-800 pt-3">
            <div
              className={clsx(
                "text-xs font-bold text-amber-400/90 px-2 mb-2 tracking-wider",
                isCollapsed && "md:hidden"
              )}
            >
              ⚡ クイック設定
            </div>
            <div className="space-y-1">
              <button
                type="button"
                onClick={() => openSettingsModal("subscription")}
                title="定期購入の管理・ガチャ券"
                className={clsx(
                  "w-full px-3 py-2 rounded-md text-left bg-amber-500/10 hover:bg-amber-500/20 border border-amber-500/30 flex items-center transition-colors",
                  isCollapsed ? "justify-between md:justify-center md:px-0" : "justify-between"
                )}
              >
                <span className="flex items-center gap-2.5 text-xs font-bold text-amber-300">
                  <span className="text-base w-5 text-center shrink-0">💳</span>
                  <span className={clsx(isCollapsed && "md:hidden")}>定期購入・ガチャ券</span>
                </span>
                <span
                  className={clsx(
                    "text-[10px] px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-200 font-bold shrink-0",
                    isCollapsed && "md:hidden"
                  )}
                >
                  🎫 {subState.gacha_tickets}枚
                </span>
              </button>

              <button
                type="button"
                onClick={() => openSettingsModal("gemini")}
                title="Gemini 連携設定"
                className={clsx(
                  "w-full px-3 py-2 rounded-md text-left hover:bg-gray-800 flex items-center transition-colors",
                  isCollapsed ? "justify-between md:justify-center md:px-0" : "justify-between"
                )}
              >
                <span className="flex items-center gap-2.5 text-xs font-medium text-gray-200">
                  <span className="text-base w-5 text-center shrink-0">✨</span>
                  <span className={clsx(isCollapsed && "md:hidden")}>Gemini 連携設定</span>
                </span>
                <span className={clsx("text-[10px] text-indigo-300 shrink-0", isCollapsed && "md:hidden")}>
                  モデル
                </span>
              </button>

              <button
                type="button"
                onClick={() => openSettingsModal("skills")}
                title="スキル (Skills)"
                className={clsx(
                  "w-full px-3 py-2 rounded-md text-left hover:bg-gray-800 flex items-center transition-colors",
                  isCollapsed ? "justify-between md:justify-center md:px-0" : "justify-between"
                )}
              >
                <span className="flex items-center gap-2.5 text-xs font-medium text-gray-200">
                  <span className="text-base w-5 text-center shrink-0">🧩</span>
                  <span className={clsx(isCollapsed && "md:hidden")}>スキル (Skills)</span>
                </span>
                <span className={clsx("text-[10px] text-blue-400 shrink-0", isCollapsed && "md:hidden")}>
                  {SKILLS_COUNT}個有効
                </span>
              </button>

              <button
                type="button"
                onClick={() => openSettingsModal("personal_intelligence")}
                title="パーソナルインテリジェンス"
                className={clsx(
                  "w-full px-3 py-2 rounded-md text-left hover:bg-gray-800 flex items-center transition-colors",
                  isCollapsed ? "justify-between md:justify-center md:px-0" : "justify-between"
                )}
              >
                <span className="flex items-center gap-2.5 text-xs font-medium text-gray-200">
                  <span className="text-base w-5 text-center shrink-0">🧠</span>
                  <span className={clsx(isCollapsed && "md:hidden")}>パーソナル知能</span>
                </span>
                <span
                  className={clsx(
                    "text-[10px] font-bold shrink-0",
                    personalIntelEnabled ? "text-emerald-400" : "text-gray-500",
                    isCollapsed && "md:hidden"
                  )}
                >
                  {personalIntelEnabled ? "ON" : "OFF"}
                </span>
              </button>

              <button
                type="button"
                onClick={() => openSettingsModal("download_data")}
                title="大事なデータのダウンロード"
                className={clsx(
                  "w-full px-3 py-2 rounded-md text-left hover:bg-gray-800 flex items-center transition-colors",
                  isCollapsed ? "justify-between md:justify-center md:px-0" : "justify-between"
                )}
              >
                <span className="flex items-center gap-2.5 text-xs font-medium text-emerald-300">
                  <span className="text-base w-5 text-center shrink-0">📥</span>
                  <span className={clsx(isCollapsed && "md:hidden")}>データ一括保存</span>
                </span>
                <span className={clsx("text-[10px] text-emerald-400 shrink-0", isCollapsed && "md:hidden")}>
                  JSON
                </span>
              </button>
            </div>
          </div>

          {/* AI学習メモ */}
          <div className={clsx("border-t border-gray-800 pt-3", isCollapsed && "md:hidden")}>
            <div className="flex items-center justify-between px-2 mb-1.5">
              <span className="text-xs font-bold text-emerald-400 tracking-wider flex items-center gap-1">
                📝 AI学習メモ・ノート
              </span>
              <NavLink
                to="/memory"
                onClick={() => setIsMobileOpen(false)}
                className="text-[10px] text-gray-400 hover:text-emerald-300 underline"
              >
                すべて見る
              </NavLink>
            </div>
            <div className="space-y-1">
              {memos.map((memo) => (
                <button
                  key={memo.id}
                  type="button"
                  onClick={() => {
                    setIsMobileOpen(false);
                    navigate("/memory");
                  }}
                  className="w-full text-left px-2.5 py-2 rounded bg-gray-800/40 hover:bg-gray-800 text-xs text-gray-300 hover:text-emerald-300 transition-colors flex items-center justify-between group"
                >
                  <span className="truncate">📌 {memo.title}</span>
                  {memo.date && (
                    <span className="text-[10px] text-gray-500 group-hover:text-gray-400 shrink-0 ml-1">
                      {memo.date}
                    </span>
                  )}
                </button>
              ))}
            </div>
          </div>

          {/* 最近のチャット */}
          <div className={clsx(isCollapsed && "md:hidden")}>
            <div className="text-xs font-bold text-gray-500 px-2 mb-1.5 tracking-wider">
              最近のチャット
            </div>
            <div className="space-y-1" />
          </div>

          {/* システムメニュー */}
          <nav className="border-t border-gray-800 pt-3 pb-2">
            <div
              className={clsx(
                "text-xs font-bold text-gray-500 px-2 mb-2 tracking-wider",
                isCollapsed && "md:hidden"
              )}
            >
              システムメニュー
            </div>
            {NAV_ITEMS.map((item) => (
              <NavLink
                key={item.path}
                to={item.path}
                end={item.exact}
                title={item.label}
                onClick={() => setIsMobileOpen(false)}
                className={({ isActive }) =>
                  clsx(
                    "flex items-center gap-3 px-3 py-2.5 rounded-md text-sm transition-colors mb-0.5",
                    isCollapsed && "md:justify-center md:px-0",
                    isActive
                      ? "bg-blue-600/15 text-blue-400 font-medium"
                      : "text-gray-300 hover:bg-gray-800 hover:text-white"
                  )
                }
              >
                <span className="text-base w-5 text-center shrink-0">{item.icon}</span>
                <div className={clsx(isCollapsed && "md:hidden")}>
                  <div className="leading-tight">{item.label}</div>
                  {item.sub && <div className="text-[10px] opacity-50 mt-0.5">{item.sub}</div>}
                </div>
              </NavLink>
            ))}
          </nav>
        </div>

        {/* Footer + その他設定ポップアップ */}
        <div
          className={clsx(
            "relative p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] border-t border-gray-800 text-xs text-gray-400 flex items-center bg-gray-900",
            isCollapsed ? "justify-between md:justify-center md:px-2" : "justify-between"
          )}
        >
          <div className={clsx("flex items-center gap-2", isCollapsed && "md:hidden")}>
            <span>Project To v1.0</span>
            <button
              type="button"
              onClick={() => openSettingsModal("subscription")}
              className="cursor-pointer px-1.5 py-0.5 rounded bg-amber-500/20 border border-amber-500/40 text-amber-300 text-[10px] font-bold hover:bg-amber-500/30"
              title="クリックしてサブスク・ガチャ券を確認"
            >
              🎫 {subState.gacha_tickets}枚
            </button>
          </div>

          <button
            type="button"
            onClick={() => setIsGearMenuOpen((prev) => !prev)}
            className={clsx(
              "px-2 py-1.5 rounded-lg transition-colors flex items-center gap-1 text-sm",
              isGearMenuOpen
                ? "bg-blue-600 text-white shadow-lg"
                : "hover:bg-gray-800 text-gray-300 hover:text-white"
            )}
            title="その他の設定メニューを開く"
          >
            <span>⚙️</span>
            <span className="text-xs md:hidden">その他設定</span>
          </button>

          {isGearMenuOpen && (
            <GearSettingsMenu
              watermarkEnabled={watermarkEnabled}
              publicLinksCount={publicLinks.length}
              onSelectModal={openSettingsModal}
              onClose={() => setIsGearMenuOpen(false)}
            />
          )}
        </div>
      </aside>

      {/* サブスク・ガチャモーダル */}
      {activeSettingsModal === "subscription" && (
        <SubscriptionModal
          subState={subState}
          subToast={subToast}
          onClearToast={() => setSubToast(null)}
          onChargeDeposit={handleChargeDeposit}
          onSubscribeOneYen={handleSubscribeOneYen}
          onCancelSubscription={handleCancelSubscription}
          onPullGacha={handlePullGacha}
          onClose={() => setActiveSettingsModal(null)}
        />
      )}

      {/* その他設定モーダル */}
      {activeSettingsModal && activeSettingsModal !== "subscription" && (
        <SettingsDetailModal
          activeModal={activeSettingsModal}
          selectedModel={subState.selected_model}
          personalIntelEnabled={personalIntelEnabled}
          onChangePersonalIntel={setPersonalIntelEnabled}
          watermarkEnabled={watermarkEnabled}
          onChangeWatermark={setWatermarkEnabled}
          currentThemeName={currentThemeName}
          onSelectTheme={(theme) => {
            setCurrentThemeName(theme);
            navigate("/settings-api");
            setActiveSettingsModal(null);
          }}
          publicLinks={publicLinks}
          onDeletePublicLink={(id) =>
            setPublicLinks((prev) => prev.filter((item) => item.id !== id))
          }
          onOpenSubscription={() => setActiveSettingsModal("subscription")}
          onOpenTasksPage={() => {
            setActiveSettingsModal(null);
            navigate("/memory");
          }}
          onLaunchPointsBrowser={() => {
            setActiveSettingsModal(null);
            handleLaunchPoints(selectedPersonaId);
          }}
          onDownloadData={() =>
            handleDownloadImportantData({
              personalIntelEnabled,
              watermarkEnabled,
              currentThemeName,
            })
          }
          onClose={() => setActiveSettingsModal(null)}
        />
      )}

      {/* 歴史・偉人ポイント呼び出しモーダル */}
      {isPointModalOpen && (
        <HistoricalPointsModal
          selectedPersonaId={selectedPersonaId}
          onSelectPersonaId={setSelectedPersonaId}
          onLaunchBrowser={handleLaunchPoints}
          onClose={() => setIsPointModalOpen(false)}
        />
      )}
    </>
  );
}
