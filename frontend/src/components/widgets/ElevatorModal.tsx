// frontend/src/components/widgets/ElevatorModal.tsx
import React, { useEffect, useState } from 'react';

export interface FloorInfo {
  title: string;
  summary: string;
  focusFiles?: string[];
}

export interface MonitorSlide {
  badge: string;
  file?: string;
  text: string;
}

export interface SavedElevatorBookmark {
  id: string;
  topicTitle: string;
  knowledgeId?: string;
  sourcePath?: string;
  currentFloor: number;
  maxFloor: number;
  floorMap: Record<number, FloorInfo>;
  savedAt: string;
}

export interface ElevatorModalProps {
  isOpen: boolean;
  currentFloor: number;
  maxFloor?: number;
  topicTitle?: string;
  knowledgeId?: string;
  sourcePath?: string;
  floorMap?: Record<number, FloorInfo>;
  monitorSlides?: MonitorSlide[];
  onSelectFloor: (floor: number, info: FloorInfo, isTopFloor: boolean) => void;
  onSelectSavedElevator?: (
    bookmark: SavedElevatorBookmark,
    floor: number,
    info: FloorInfo,
    isTopFloor: boolean,
  ) => void;
  onClose: () => void;
}

const SAVED_ELEVATORS_STORAGE_KEY = 'to_saved_elevators_v1';

const DEFAULT_FLOOR_MAP: Record<number, FloorInfo> = {
  1: { title: '基礎・入口', summary: '用語や全体像をざっくり把握するフロア', focusFiles: ['StartApp.py'] },
  2: { title: '環境・構成', summary: 'フォルダー構成や起動フローを確認するフロア', focusFiles: ['AiChatPanel.tsx'] },
  3: { title: '入出力とUI', summary: 'チャット入力・ブロック表示の仕組み', focusFiles: ['AiChatInput.tsx', 'BlockDispatcher.tsx'] },
  4: { title: '状態と文脈', summary: 'セッション記憶と作業ワークスペースの管理', focusFiles: ['ContextManager.py'] },
  5: { title: '知識ルーティング', summary: '質問に合うJSONやテンプレートを自動選択', focusFiles: ['KnowledgeRouter.py', 'KnowledgeLoader.py'] },
  6: { title: 'ツール連携', summary: '計算・ファイル生成など道具箱の登録と実行', focusFiles: ['ToolRegistry.py'] },
  7: { title: '文法・意図解析', summary: '「あのあれ」等の指示語解決と意図分類', focusFiles: ['GrammarEngine.py'] },
  8: { title: '根拠と検証', summary: '矛盾チェック・ハルシネーション検知', focusFiles: ['evidence_manager.py', 'hallucination_checker.py'] },
  9: { title: 'モデル推論', summary: '自作Transformerによるトークン生成・サンプリング', focusFiles: ['models.py', 'generation_engine.py'] },
  10: { title: '最上階（到達点）', summary: 'Toの知識上限。比較学習や外部AI連携への分岐点', focusFiles: ['train_llm.py', 'regression_test_engine.py'] },
};

const DEFAULT_MONITOR_SLIDES: MonitorSlide[] = [
  {
    badge: '注目 .py',
    file: 'engine/KnowledgeRouter.py',
    text: '質問文とシグナルから最適な知識JSONをローカルで高速選定します。',
  },
  {
    badge: '注目 .tsx',
    file: 'components/AiChatMessageList.tsx',
    text: '応答タイプに応じて専用ウィジェットやコードブロックへ振り分けます。',
  },
  {
    badge: '運用のヒント',
    text: '気になるトピックは「⭐ 保存」しておくと、後からいつでも該当階へ戻れます。',
  },
];

function readSavedElevators(): SavedElevatorBookmark[] {
  if (typeof window === 'undefined') return [];
  try {
    const raw = window.localStorage.getItem(SAVED_ELEVATORS_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function writeSavedElevators(items: SavedElevatorBookmark[]): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(SAVED_ELEVATORS_STORAGE_KEY, JSON.stringify(items));
  } catch (err) {
    console.warn('[ElevatorModal] 保存済みエレベーターの書き込みに失敗しました:', err);
  }
}

export default function ElevatorModal({
  isOpen,
  currentFloor,
  maxFloor,
  topicTitle = 'To 開発ガイド',
  knowledgeId,
  sourcePath,
  floorMap,
  monitorSlides = DEFAULT_MONITOR_SLIDES,
  onSelectFloor,
  onSelectSavedElevator,
  onClose,
}: ElevatorModalProps): React.ReactElement | null {
  const [savedList, setSavedList] = useState<SavedElevatorBookmark[]>(() =>
    readSavedElevators(),
  );
  const [viewMode, setViewMode] = useState<'panel' | 'saved'>('panel');
  const [selectedBookmark, setSelectedBookmark] = useState<SavedElevatorBookmark | null>(null);
  const [toastMessage, setToastMessage] = useState<string | null>(null);

  // 現在モーダル上に表示する対象（保存済みから切り替えた場合はそちらを優先）
  const activeTopicTitle = selectedBookmark?.topicTitle ?? topicTitle;
  const activeMaxFloor = selectedBookmark?.maxFloor ?? maxFloor;
  const activeCurrentFloor = selectedBookmark?.currentFloor ?? currentFloor;
  const activeFloorMap = selectedBookmark?.floorMap ?? floorMap ?? (knowledgeId ? {} : DEFAULT_FLOOR_MAP);
  const activeKnowledgeId = selectedBookmark?.knowledgeId ?? knowledgeId;
  const activeSourcePath = selectedBookmark?.sourcePath ?? sourcePath;

  const validFloor = (n: unknown): n is number =>
    typeof n === 'number' && Number.isSafeInteger(n) && n >= 1;
  const safeMax = [activeMaxFloor, ...Object.keys(activeFloorMap).map(Number)]
    .filter(validFloor).reduce((max, n) => Math.max(max, n), 1);
  const safeCurrent = validFloor(activeCurrentFloor)
    ? Math.min(safeMax, activeCurrentFloor) : 1;
  const PAGE_SIZE = 20;
  const pageCount = Math.ceil(safeMax / PAGE_SIZE);
  const [floorPage, setFloorPage] = useState(0);
  const safePage = Math.min(Math.max(0, floorPage), pageCount - 1);

  const [displayFloor, setDisplayFloor] = useState<number>(safeCurrent);
  const [hoveredFloor, setHoveredFloor] = useState<number | null>(null);
  const [slideIndex, setSlideIndex] = useState<number>(0);
  const [doorPhase, setDoorPhase] = useState<'closed' | 'moving' | 'opening'>('closed');
  const [direction, setDirection] = useState<'up' | 'down' | 'idle'>('idle');

  // モーダルを開いたときに状態をリセット
  useEffect(() => {
    if (isOpen) {
      setSavedList(readSavedElevators());
      setSelectedBookmark(null);
      setViewMode('panel');
      setToastMessage(null);
      setDisplayFloor(safeCurrent);
      setHoveredFloor(null);
      setDoorPhase('closed');
      setDirection('idle');
    }
  }, [isOpen]);

  // 保存済みエレベーターへ切り替えたときも表示階を同期
  useEffect(() => {
    setDisplayFloor(safeCurrent);
    setHoveredFloor(null);
    setFloorPage(Math.floor((safeMax - safeCurrent) / PAGE_SIZE));
  }, [safeCurrent, safeMax, selectedBookmark?.id, isOpen, activeKnowledgeId]);

  // 時間経過でモニターの注目情報をローテーション
  useEffect(() => {
    if (!isOpen || monitorSlides.length <= 1) return;
    const timer = window.setInterval(() => {
      setSlideIndex((prev) => (prev + 1) % monitorSlides.length);
    }, 4000);
    return () => window.clearInterval(timer);
  }, [isOpen, monitorSlides.length]);

  if (!isOpen) return null;

  const currentBookmarkId = activeKnowledgeId || activeSourcePath || activeTopicTitle;
  const isAlreadySaved = savedList.some((item) => item.id === currentBookmarkId);

  const showToast = (msg: string) => {
    setToastMessage(msg);
    window.setTimeout(() => {
      setToastMessage((prev) => (prev === msg ? null : prev));
    }, 2200);
  };

  const getFloorInfo = (floor: number): FloorInfo =>
    activeFloorMap[floor] || {
      title: `レベル ${floor}`,
      summary: `${activeTopicTitle} の ${floor}F コンテンツ`,
    };

  const handleToggleSaveCurrent = () => {
    const existingIndex = savedList.findIndex((item) => item.id === currentBookmarkId);

    // すでに保存済みで同じ階なら解除、階が進んでいれば現在階を上書き更新
    if (existingIndex >= 0 && savedList[existingIndex].currentFloor === displayFloor) {
      const next = savedList.filter((item) => item.id !== currentBookmarkId);
      setSavedList(next);
      writeSavedElevators(next);
      showToast('保存リストから外しました');
      return;
    }

    const compactFloorMap: Record<number, FloorInfo> = { ...activeFloorMap };

    const newItem: SavedElevatorBookmark = {
      id: currentBookmarkId,
      topicTitle: activeTopicTitle,
      knowledgeId: activeKnowledgeId,
      sourcePath: activeSourcePath,
      currentFloor: displayFloor,
      maxFloor: safeMax,
      floorMap: compactFloorMap,
      savedAt: new Date().toISOString(),
    };

    const next = [newItem, ...savedList.filter((item) => item.id !== currentBookmarkId)].slice(
      0,
      30,
    );
    setSavedList(next);
    writeSavedElevators(next);
    showToast(existingIndex >= 0 ? `現在階（${displayFloor}F）で更新しました` : `「${activeTopicTitle}」を保存しました`);
  };

  const handleDeleteBookmark = (id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    const next = savedList.filter((item) => item.id !== id);
    setSavedList(next);
    writeSavedElevators(next);
    if (selectedBookmark?.id === id) {
      setSelectedBookmark(null);
    }
    showToast('削除しました');
  };

  const handleLoadBookmark = (bookmark: SavedElevatorBookmark) => {
    setSelectedBookmark(bookmark);
    setViewMode('panel');
    showToast(`「${bookmark.topicTitle}」(${bookmark.currentFloor}F/${bookmark.maxFloor}F) を呼び出しました`);
  };

  const triggerOpenDoorAndClose = (callback?: () => void) => {
    if (doorPhase === 'opening') return;
    setDoorPhase('opening');
    window.setTimeout(() => {
      callback?.();
      onClose();
    }, 450);
  };

  const handleFloorClick = (targetFloor: number) => {
    if (doorPhase !== 'closed' || !validFloor(targetFloor) || targetFloor > safeMax) return;
    if (Object.keys(activeFloorMap).length > 0 && !activeFloorMap[targetFloor]) return;
    // 同じ階でも教材を再取得する。

    // 別の階を押した場合は短い移動演出のあとに扉を開けて閉じる
    setDirection(targetFloor > safeCurrent ? 'up' : targetFloor < safeCurrent ? 'down' : 'idle');
    setDoorPhase('moving');
    setDisplayFloor(targetFloor);

    // 保存済みリストにあるトピックなら、最後に開いた階も自動更新
    if (savedList.some((item) => item.id === currentBookmarkId)) {
      const updated = savedList.map((item) =>
        item.id === currentBookmarkId
          ? { ...item, currentFloor: targetFloor, savedAt: new Date().toISOString() }
          : item,
      );
      setSavedList(updated);
      writeSavedElevators(updated);
    }

    window.setTimeout(() => {
      const info = getFloorInfo(targetFloor);
      const isTop = targetFloor >= safeMax;
      triggerOpenDoorAndClose(() => {
        if (selectedBookmark && onSelectSavedElevator) {
          onSelectSavedElevator(
            { ...selectedBookmark, currentFloor: targetFloor },
            targetFloor,
            info,
            isTop,
          );
        } else {
          onSelectFloor(targetFloor, info, isTop);
        }
      });
    }, 320);
  };

  const activeSlide = monitorSlides[slideIndex % Math.max(1, monitorSlides.length)];
  const previewFloor = hoveredFloor ?? displayFloor;
  const previewInfo = getFloorInfo(previewFloor);
  const isTopReached = displayFloor >= safeMax;

  // 階数ボタン一覧（上が大きい数字になるよう降順・2列表示）
  const pageTop = safeMax - safePage * PAGE_SIZE;
  const pageBottom = Math.max(1, pageTop - PAGE_SIZE + 1);
  const floors = Array.from({ length: pageTop - pageBottom + 1 }, (_, i) => pageTop - i);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 backdrop-blur-xs p-4"
      onClick={() => triggerOpenDoorAndClose()}
    >
      <div
        className="relative w-full max-w-md max-h-[90vh] overflow-y-auto rounded-2xl border-2 border-slate-600 bg-slate-900 text-slate-100 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* 扉アニメーション用オーバーレイ */}
        <div className="pointer-events-none absolute inset-0 z-20 flex overflow-hidden">
          <div
            className={`h-full w-1/2 border-r border-slate-500/40 bg-linear-to-r from-slate-800 via-slate-700 to-slate-800 transition-transform duration-500 ease-in-out ${
              doorPhase === 'opening' ? '-translate-x-full opacity-90' : '-translate-x-full opacity-0'
            }`}
          />
          <div
            className={`h-full w-1/2 border-l border-slate-500/40 bg-linear-to-l from-slate-800 via-slate-700 to-slate-800 transition-transform duration-500 ease-in-out ${
              doorPhase === 'opening' ? 'translate-x-full opacity-90' : 'translate-x-full opacity-0'
            }`}
          />
        </div>

        {/* 本体コンテンツ */}
        <div
          className={`transition-all duration-400 ${
            doorPhase === 'opening' ? 'scale-105 opacity-0' : 'scale-100 opacity-100'
          }`}
        >
          {/* 上部インフォメーションモニター */}
          <div className="border-b border-slate-700 bg-slate-950 p-4">
            <div className="flex items-center justify-between gap-2">
              <div className="flex min-w-0 items-center gap-2">
                <span
                  className="truncate max-w-[195px] rounded border border-amber-500/40 bg-amber-500/20 px-2 py-0.5 font-mono text-[10px] font-bold text-amber-300"
                  title={activeTopicTitle}
                >
                  {activeTopicTitle}
                </span>
                <span className="shrink-0 text-[11px] text-slate-400">
                  MAX {safeMax}F
                </span>
              </div>

              {/* LED階数ディスプレイ */}
              <div className="flex shrink-0 items-center gap-1.5 rounded-lg border border-emerald-500/30 bg-black px-3 py-1 font-mono">
                <span className="text-xs text-amber-400">
                  {direction === 'up' ? '▲' : direction === 'down' ? '▼' : '●'}
                </span>
                <span className="text-lg font-extrabold tracking-widest text-emerald-400">
                  {String(displayFloor).padStart(2, '0')}F
                </span>
              </div>
            </div>

            {/* ツールバー（⭐保存 / 📚保存済み切替 / 今の会話へ戻す） */}
            <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={handleToggleSaveCurrent}
                  className={`rounded-md border px-2 py-1 text-[11px] font-semibold transition ${
                    isAlreadySaved
                      ? 'border-amber-400/60 bg-amber-500/20 text-amber-300 hover:bg-amber-500/30'
                      : 'border-slate-700 bg-slate-800 text-slate-200 hover:border-amber-400 hover:text-amber-300'
                  }`}
                >
                  {isAlreadySaved ? '⭐ 保存済み' : '☆ このエレベーターを保存'}
                </button>

                <button
                  type="button"
                  onClick={() => setViewMode((prev) => (prev === 'panel' ? 'saved' : 'panel'))}
                  className={`rounded-md border px-2 py-1 text-[11px] font-semibold transition ${
                    viewMode === 'saved'
                      ? 'border-cyan-400 bg-cyan-500/20 text-cyan-200'
                      : 'border-slate-700 bg-slate-800 text-slate-200 hover:border-cyan-400 hover:text-cyan-300'
                  }`}
                >
                  📚 保存済み ({savedList.length})
                </button>
              </div>

              {selectedBookmark && (
                <button
                  type="button"
                  onClick={() => {
                    setSelectedBookmark(null);
                    setViewMode('panel');
                  }}
                  className="text-[10px] text-cyan-300 underline hover:text-cyan-200"
                >
                  今の会話へ戻す
                </button>
              )}
            </div>

            {toastMessage && (
              <div className="mt-2 rounded-lg border border-emerald-500/40 bg-emerald-950/70 px-2.5 py-1 text-[11px] text-emerald-300">
                {toastMessage}
              </div>
            )}

            {/* モニター画面（パネルモード時のみ表示） */}
            {viewMode === 'panel' && (
              <div className="mt-3 min-h-[76px] rounded-xl border border-slate-800 bg-slate-900/90 p-3">
                {hoveredFloor !== null ? (
                  <div className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-bold text-cyan-300">
                        {hoveredFloor}F：{previewInfo.title}
                      </span>
                      {hoveredFloor === safeCurrent && (
                        <span className="text-[10px] text-emerald-400">現在階</span>
                      )}
                    </div>
                    <p className="text-xs text-slate-300 leading-relaxed">
                      {previewInfo.summary}
                    </p>
                    {previewInfo.focusFiles && previewInfo.focusFiles.length > 0 && (
                      <div className="flex flex-wrap gap-1 pt-1">
                        {previewInfo.focusFiles.map((f) => (
                          <span
                            key={f}
                            className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-indigo-300"
                          >
                            {f}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="space-y-1">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="font-bold text-amber-300">
                        📺 {activeSlide?.badge || 'インフォメーション'}
                      </span>
                      {activeSlide?.file && (
                        <span className="font-mono text-[10px] text-cyan-300">
                          {activeSlide.file}
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-slate-300 leading-relaxed">
                      {activeSlide?.text || previewInfo.summary}
                    </p>
                    {isTopReached && (
                      <p className="pt-1 text-[10px] text-amber-400">
                        ※ 最上階（{safeMax}F）です。ここから先はGemini等の外部AIへ相談するのもおすすめです。
                      </p>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* メイン領域: 階数選択パネル OR 保存済みエレベーター一覧 */}
          <div className="p-4 space-y-3">
            {viewMode === 'saved' ? (
              <div className="space-y-2.5">
                <div className="flex items-center justify-between text-xs font-bold text-slate-300">
                  <span>📚 保存済みエレベーター</span>
                  <span className="text-[10px] font-normal text-slate-400">
                    クリックで呼び出し
                  </span>
                </div>

                {savedList.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-slate-700 bg-slate-950/60 p-6 text-center text-xs text-slate-400">
                    まだ保存されたエレベーターはありません。
                    <br />
                    上の「☆ このエレベーターを保存」から登録できます。
                  </div>
                ) : (
                  <div className="max-h-64 space-y-2 overflow-y-auto pr-1">
                    {savedList.map((item) => {
                      const isSelected = selectedBookmark?.id === item.id;
                      return (
                        <div
                          key={item.id}
                          onClick={() => handleLoadBookmark(item)}
                          className={`flex cursor-pointer items-center justify-between gap-2 rounded-xl border px-3 py-2.5 transition ${
                            isSelected
                              ? 'border-cyan-400 bg-cyan-950/50'
                              : 'border-slate-700 bg-slate-800/80 hover:border-amber-400 hover:bg-slate-800'
                          }`}
                        >
                          <div className="min-w-0 flex-1">
                            <div className="truncate text-xs font-bold text-slate-100">
                              🛗 {item.topicTitle}
                            </div>
                            <div className="mt-0.5 flex items-center gap-2 text-[10px] text-slate-400">
                              <span className="font-mono text-amber-300">
                                {item.currentFloor}F / {item.maxFloor}F
                              </span>
                              <span>・</span>
                              <span>
                                {new Date(item.savedAt).toLocaleDateString('ja-JP', {
                                  month: 'numeric',
                                  day: 'numeric',
                                  hour: '2-digit',
                                  minute: '2-digit',
                                })}
                              </span>
                            </div>
                          </div>

                          <button
                            type="button"
                            onClick={(e) => handleDeleteBookmark(item.id, e)}
                            title="保存リストから削除"
                            className="shrink-0 rounded-md border border-slate-600 px-2 py-1 text-[10px] text-slate-400 hover:border-rose-400 hover:text-rose-300 transition"
                          >
                            🗑️
                          </button>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            ) : (
              <>
                <div className="text-center text-xs font-bold tracking-wide text-slate-300">
                  何階に上がりますか？
                </div>

                {pageCount > 1 && (
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <button type="button" disabled={safePage === 0}
                      className="rounded border px-2 py-1 disabled:opacity-40"
                      onClick={() => { setFloorPage(safePage - 1); setHoveredFloor(null); }}>上の階</button>
                    <span>{pageBottom}〜{pageTop}F / {safeMax}F</span>
                    <button type="button" disabled={safePage >= pageCount - 1}
                      className="rounded border px-2 py-1 disabled:opacity-40"
                      onClick={() => { setFloorPage(safePage + 1); setHoveredFloor(null); }}>下の階</button>
                  </div>
                )}
                <div className="grid grid-cols-2 gap-2.5 max-h-[40vh] overflow-y-auto">
                  {floors.map((floor) => {
                    const isCurrent = floor === safeCurrent;
                    const info = getFloorInfo(floor);
                    const unavailable = Object.keys(activeFloorMap).length > 0 && !activeFloorMap[floor];
                    return (
                      <button
                        key={floor}
                        type="button"
                        onMouseEnter={() => setHoveredFloor(floor)}
                        onMouseLeave={() => setHoveredFloor(null)}
                        disabled={unavailable || doorPhase !== 'closed'}
                        onClick={() => handleFloorClick(floor)}
                        className={`group flex items-center justify-between rounded-xl border px-3 py-2 text-left transition-all disabled:opacity-40 ${
                          isCurrent
                            ? 'border-amber-400 bg-amber-500/20 text-amber-200 shadow-[0_0_12px_rgba(251,191,36,0.25)]'
                            : 'border-slate-700 bg-slate-800/80 text-slate-200 hover:border-cyan-400 hover:bg-slate-800'
                        }`}
                      >
                        <span className="flex items-center gap-2">
                          <span
                            className={`flex h-7 w-7 items-center justify-center rounded-full border font-mono text-xs font-extrabold ${
                              isCurrent
                                ? 'border-amber-300 bg-amber-400 text-slate-950'
                                : 'border-slate-500 bg-slate-900 text-slate-200 group-hover:border-cyan-300 group-hover:text-cyan-300'
                            }`}
                          >
                            {floor}
                          </span>
                          <span className="truncate text-xs font-semibold max-w-[105px]">
                            {unavailable ? '未登録' : info.title}
                          </span>
                        </span>
                        {isCurrent && (
                          <span className="text-[10px] font-bold text-amber-300">NOW</span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </>
            )}

            {/* 下部操作ボタン（開くボタン） */}
            <div className="flex items-center justify-between pt-2 border-t border-slate-800">
              <span className="text-[10px] text-slate-400">
                {viewMode === 'saved'
                  ? '選択するとそのトピックの階数パネルへ戻ります'
                  : '同じ階または「開く」で扉が開きます'}
              </span>
              <button
                type="button"
                onClick={() => triggerOpenDoorAndClose()}
                className="flex items-center gap-1.5 rounded-lg border border-slate-600 bg-slate-800 px-3.5 py-1.5 text-xs font-bold text-slate-100 hover:border-emerald-400 hover:text-emerald-300 transition-colors"
              >
                <span>◀ ▶</span>
                <span>開く</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}