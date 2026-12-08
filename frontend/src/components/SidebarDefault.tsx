// frontend/src/components/AiChatPanel.tsx
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { CHAT_MODES, useAiChat } from '../hooks/useAiChat';
import AiChatHeader from './AiChatHeader';
import AiChatMessageList from './AiChatMessageList';
import AiChatInput from './AiChatInput';
import MemoryDrawer from './MemoryDrawer';
import ZipUploadModal from './ZipUploadModal';
import ManualEditModal from './ManualEditModal';
import HighRatedModal from './HighRatedModal';
import ShareModal from './sharing/ShareModal';
import ElevatorModal from './widgets/ElevatorModal';
import type { FloorInfo, SavedElevatorBookmark } from './widgets/ElevatorModal';
// サイドメニュー ＆ 専用タブウィジェット
import WorkspaceSideTabs, { WorkspaceMobileTopBar } from './chat/WorkspaceSideTabs';
import type { WorkspaceTabId } from './chat/WorkspaceSideTabs';
import GitHubExplorerWidget from './widgets/GitHubExplorerWidget';
import PosterBuilderPanel from './Builder/PosterBuilderPanel';
// 設定メニュー・サブスク・ガチャモジュール
import {
  GearPopupMenu,
  SettingsSubModals,
  INITIAL_PUBLIC_LINKS,
  exportImportantDataJson,
} from './settings_menu';
import type { GearSubModalType } from './settings_menu';
import {
  SubscriptionModal,
  INITIAL_SUB_STATE,
  GACHA_POOL,
} from './subscription';
import type { SubscriptionState, GachaItem } from './subscription';

const MEMORY_TYPES = [
  'project',
  'rule',
  'knowledge',
  'experience',
  'template',
  'vector',
] as const;

type MemoryType = (typeof MEMORY_TYPES)[number];
type MemoriesState = Record<MemoryType, unknown>;

interface Screenshot {
  id: string;
  filename?: string;
  uri?: string | null;
  mime?: string;
  createdAt?: string;
  dataUrl?: string;
  pending?: boolean;
}

interface VsCodeApi {
  postMessage: (message: unknown) => void;
}

declare global {
  interface Window {
    acquireVsCodeApi?: () => VsCodeApi;
  }
}

interface ChatMessageLike {
  type?: string;
  content?: any;
  text?: any;
  blocks?: unknown[];
}

// ============================================================
// 🎮 将来の Unity Workbench 連携用コントラクト（automation.py / stages.py 準拠）
// ============================================================
export type UnityTemplateId =
  | 'history_encounters'
  | 'village_creatures'
  | 'stage_adventure'
  | 'slowlife_village';

export interface UnityWorkbenchBridgePayload {
  schema: 'to.unity.stages.v1';
  template_id: UnityTemplateId;
  source_tab: WorkspaceTabId;
  plant_count: number;
  selected_plants: string[];
  requested_at: string;
}

const UNITY_QUICK_PRESETS: Array<{
  id: UnityTemplateId;
  label: string;
  prompt: string;
}> = [
  {
    id: 'history_encounters',
    label: '時の回廊（エリア別バトル）',
    prompt: 'Unity Workbenchの history_encounters（to.unity.stages.v1）用にエリアJSONの雛形を作って',
  },
  {
    id: 'village_creatures',
    label: '暮らし＋生き物育成RPG',
    prompt: 'Unity Workbenchの village_creatures（畑・住人・生き物）用にステージJSONの雛形を作って',
  },
  {
    id: 'stage_adventure',
    label: '3Dステージ一括生成',
    prompt: 'Unity Workbenchの stage_adventure 用にタイルマップJSONの雛形を作って',
  },
];

export interface AiChatPanelProps {
  onImportDB?: (historyName: string) => void;
  onCreateDB?: () => void;
  onOpenManualEdit?: (block: unknown) => void;
  /** 将来 Unity Workbench 画面やローカルブリッジへ直接渡すためのフック */
  onUnityBridgeRequest?: (payload: UnityWorkbenchBridgePayload) => void;
}

// ============================================================
// 🌿 画面端ランダム植物オーバーレイ（/plants/plants.json + PNG 対応）
// ============================================================
interface OverlayPlantPreset {
  id: string;
  name: string;
  emoji?: string;
  primary?: string;
  secondary?: string;
  image_url?: string;
  default_size?: number;
  default_rotate?: number;
}

interface PlacedOverlayPlant {
  key: string;
  plant: OverlayPlantPreset;
  src: string;
  fallbackSrc: string;
  left: string;
  top: string;
  rotate: number;
  size: number;
}

const FALLBACK_OVERLAY_PLANTS: OverlayPlantPreset[] = [
  { id: 'lipstick_palm', name: 'ショウジョウヤシ', emoji: '🌴', primary: '#dc2626', secondary: '#22c55e' },
  { id: 'torch_ginger', name: 'トーチジンジャー', emoji: '🌺', primary: '#e11d48', secondary: '#fb7185' },
  { id: 'heliconia_rostrata', name: 'ヘリコニア・ロストラータ', emoji: '🦜', primary: '#ef4444', secondary: '#facc15' },
  { id: 'indian_bodhi', name: 'インドボダイジュ', emoji: '🌳', primary: '#15803d', secondary: '#a3e635' },
  { id: 'isopogon_rose_cone', name: 'イソポゴン・ローズコーン', emoji: '🌿', primary: '#059669', secondary: '#f472b6' },
  { id: 'jade_vine', name: 'ヒスイカズラ', emoji: '💠', primary: '#0d9488', secondary: '#2dd4bf' },
  { id: 'coffee_tree', name: 'コーヒーの木', emoji: '🌱', primary: '#166534', secondary: '#dc2626' },
];

function buildOverlayPlantSvg(plant: OverlayPlantPreset): string {
  const primary = plant.primary || '#16a34a';
  const secondary = plant.secondary || '#4ade80';
  const emoji = plant.emoji || '🌿';
  const svg = `
    <svg xmlns="http://www.w3.org/2000/svg" width="180" height="180" viewBox="0 0 240 240">
      <defs>
        <linearGradient id="g_${plant.id}" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="${primary}" />
          <stop offset="100%" stop-color="${secondary}" />
        </linearGradient>
      </defs>
      <circle cx="120" cy="120" r="96" fill="url(#g_${plant.id})" opacity="0.22" />
      <path d="M120 215 C116 155, 95 110, 50 72 C95 76, 118 105, 120 140 C122 100, 152 68, 196 64 C156 105, 134 150, 120 215 Z" fill="url(#g_${plant.id})" />
      <path d="M120 215 C120 145, 120 90, 120 32" stroke="#ffffff" stroke-width="5" stroke-linecap="round" opacity="0.7" />
      <text x="120" y="138" text-anchor="middle" font-size="64">${emoji}</text>
    </svg>
  `.trim();
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

/** なるべく画面の端っこ（左下・右下・左端・右端・左上・右上）から順に配置座標を生成 */
function generateEdgePlacedPlants(
  count: number,
  seed: number,
  pool: OverlayPlantPreset[],
): PlacedOverlayPlant[] {
  const safeCount = Math.max(0, Math.min(24, Math.floor(count)));
  const sourcePool = pool.length > 0 ? pool : FALLBACK_OVERLAY_PLANTS;
  if (safeCount === 0) return [];

  const edgeSlots: Array<{ x: number; y: number; rotate: number }> = [
    { x: 2, y: 86, rotate: 24 },
    { x: 98, y: 86, rotate: -24 },
    { x: 1.5, y: 58, rotate: 28 },
    { x: 98.5, y: 58, rotate: -28 },
    { x: 2, y: 30, rotate: 22 },
    { x: 98, y: 30, rotate: -22 },
    { x: 1.5, y: 72, rotate: 26 },
    { x: 98.5, y: 72, rotate: -26 },
    { x: 2, y: 44, rotate: 20 },
    { x: 98, y: 44, rotate: -20 },
    { x: 3, y: 94, rotate: 16 },
    { x: 97, y: 94, rotate: -16 },
  ];

  const items: PlacedOverlayPlant[] = [];
  for (let i = 0; i < safeCount; i += 1) {
    const plant = sourcePool[Math.floor(Math.random() * sourcePool.length)];
    const slot =
      i < edgeSlots.length
        ? edgeSlots[i]
        : {
            x: i % 2 === 0 ? 1.5 + (i % 3) * 0.8 : 98.5 - (i % 3) * 0.8,
            y: 18 + ((i * 19) % 76),
            rotate: i % 2 === 0 ? 22 : -22,
          };

    const jitterY = (Math.random() - 0.5) * 4;
    const baseSize = plant.default_size ?? 88;
    const size = Math.max(56, Math.min(140, baseSize + Math.floor((Math.random() - 0.5) * 24)));
    const fallbackSrc = buildOverlayPlantSvg(plant);

    items.push({
      key: `plant-${seed}-${i}-${plant.id}`,
      plant,
      src: plant.image_url || fallbackSrc,
      fallbackSrc,
      left: `${slot.x}%`,
      top: `${Math.max(10, Math.min(95, slot.y + jitterY))}%`,
      rotate: (plant.default_rotate ?? slot.rotate) + Math.round((Math.random() - 0.5) * 10),
      size,
    });
  }
  return items;
}

const createEmptyMemories = (): MemoriesState => ({
  project: null,
  rule: null,
  knowledge: null,
  experience: null,
  template: null,
  vector: null,
});

const HIGH_RATED_TRIGGER =
  /(高評価|ベスト).*(見せ|表示|リスト|一覧)|(見せ|表示).*(高評価|ベスト)/;

const ENV_API_BASE_URL: string = String(
  (import.meta as any).env?.VITE_API_BASE_URL || 'http://localhost:8765',
).replace(/\/+$/, '');

const dataURLToFile = (dataUrl: string, filename: string): File => {
  const [header, encoded] = String(dataUrl).split(',');
  const mimeMatch = header?.match(/:(.*?);/);
  const mime = mimeMatch?.[1] || 'image/png';
  const binary = atob(encoded || '');
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) {
    bytes[index] = binary.charCodeAt(index);
  }
  return new File([bytes], filename, { type: mime });
};

const fileToDataUrl = (file: File): Promise<string> =>
  new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });

const randomSuffix = (): string => Math.random().toString(36).slice(2, 8);

function parseFloor(value: unknown): number | undefined {
  if (typeof value !== 'number' && typeof value !== 'string') return undefined;
  if (typeof value === 'string' && !/^\d+$/.test(value.trim())) return undefined;
  const n = Number(value);
  return Number.isSafeInteger(n) && n >= 1 ? n : undefined;
}

function buildFloorMapFromElevator(
  rawFloors: unknown,
  topicTitle: string,
): Record<number, FloorInfo> | undefined {
  const result: Record<number, FloorInfo> = {};
  const entries = Array.isArray(rawFloors)
    ? rawFloors.map((item, index) => [String(index + 1), item] as const)
    : rawFloors && typeof rawFloors === 'object'
      ? Object.entries(rawFloors)
      : [];

  for (const [key, value] of entries) {
    const rec =
      value && typeof value === 'object' && !Array.isArray(value)
        ? (value as Record<string, unknown>)
        : undefined;
    const floor = parseFloor(rec?.floor ?? key.replace(/F$/i, ''));
    if (floor === undefined) continue;
    result[floor] = {
      title: String(rec?.title || rec?.label || `${floor}F`),
      summary: String(
        rec?.summary ||
          (typeof value === 'string' ? value : '') ||
          `${topicTitle} の ${floor}F コンテンツ`,
      ),
    };
  }
  return Object.keys(result).length ? result : undefined;
}

function resolveMaxFloor(
  rawMax: unknown,
  floorMap?: Record<number, FloorInfo>,
  current?: number,
): number | undefined {
  const candidates = [
    parseFloor(rawMax),
    parseFloor(current),
    ...Object.keys(floorMap ?? {}).map(parseFloor),
  ].filter((n): n is number => n !== undefined);
  return candidates.length ? candidates.reduce((a, b) => Math.max(a, b)) : undefined;
}

export default function AiChatPanel({
  onImportDB,
  onCreateDB,
  onOpenManualEdit,
  onUnityBridgeRequest,
}: AiChatPanelProps): React.ReactElement {
  const {
    messages,
    isLoading,
    latestElevator,
    sendMessage,
    sendImage,
    loadHistory,
    addSystemMessage,
    setIsRagMode,
    forceJsonMode,
    setForceJsonMode,
    chatMode,
    setChatMode,
    modeLabel,
    isAiMode,
    isChatbotMode,
    backendMode,
    isBackendModeConfirmed,
  } = useAiChat({ onImportDB });

  // サイドメニューのタブ状態（default / poster / sns / calendar / raspi / share / github）
  const [activeTab, setActiveTab] = useState<WorkspaceTabId>('default');

  // 📱 スマホ用スライドサイドメニュー状態 ＆ 縦スクロール誤爆防止つきスワイプ検知
  const [isSideMenuOpen, setIsSideMenuOpen] = useState<boolean>(false);
  const touchStartRef = useRef<{ x: number; y: number } | null>(null);

  const handleTouchStart = (e: React.TouchEvent) => {
    const touch = e.touches[0];
    touchStartRef.current = { x: touch.clientX, y: touch.clientY };
  };

  const handleTouchEnd = (e: React.TouchEvent) => {
    if (!touchStartRef.current) return;
    const touch = e.changedTouches[0];
    const deltaX = touch.clientX - touchStartRef.current.x;
    const deltaY = touch.clientY - touchStartRef.current.y;

    // 縦スクロールと区別するため、横移動が縦移動の1.5倍以上のときだけ反応
    if (Math.abs(deltaX) > Math.abs(deltaY) * 1.5) {
      if (deltaX > 60 && touchStartRef.current.x < 48) {
        setIsSideMenuOpen(true);
      } else if (deltaX < -60 && isSideMenuOpen) {
        setIsSideMenuOpen(false);
      }
    }
    touchStartRef.current = null;
  };

  // 🌿 ランダム植物オーバーレイ（初期値 0・Cloudflare public/plants/plants.json 対応）
  const [plantPool, setPlantPool] = useState<OverlayPlantPreset[]>(FALLBACK_OVERLAY_PLANTS);
  const [plantCount, setPlantCount] = useState<number>(0);
  const [plantSeed, setPlantSeed] = useState<number>(1);

  useEffect(() => {
    let cancelled = false;
    fetch('/plants/plants.json')
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (cancelled || !data) return;
        const list = Array.isArray(data) ? data : Array.isArray(data.plants) ? data.plants : [];
        if (list.length > 0) {
          setPlantPool(list as OverlayPlantPreset[]);
        }
      })
      .catch(() => {
        // plants.json 未配置時はフォールバックを使用
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const placedPlants = useMemo(
    () => generateEdgePlacedPlants(plantCount, plantSeed, plantPool),
    [plantCount, plantSeed, plantPool],
  );

  // 🎮 将来の Unity 連携クイックメニュー
  const [isUnityMenuOpen, setIsUnityMenuOpen] = useState<boolean>(false);

  const [panelWidth, setPanelWidth] = useState<'normal' | 'wide'>('normal');
  const [isMemoryOpen, setIsMemoryOpen] = useState<boolean>(false);
  const [isPastingImage] = useState<boolean>(false);
  const [isHighRatedOpen, setIsHighRatedOpen] = useState<boolean>(false);
  const [isShareOpen, setIsShareOpen] = useState<boolean>(false);

  // 🛗 エレベーター状態
  const [isElevatorOpen, setIsElevatorOpen] = useState<boolean>(false);
  const [currentFloor, setCurrentFloor] = useState<number>(1);
  const [maxFloor, setMaxFloor] = useState<number | undefined>(undefined);
  const [elevatorTopic, setElevatorTopic] = useState<string>('To 開発ガイド');
  const [elevatorKnowledgeId, setElevatorKnowledgeId] = useState<string | undefined>(undefined);
  const [elevatorSourcePath, setElevatorSourcePath] = useState<string | undefined>(undefined);
  const [elevatorFloorMap, setElevatorFloorMap] = useState<Record<number, FloorInfo> | undefined>(
    undefined,
  );

  useEffect(() => {
    if (!latestElevator || typeof latestElevator !== 'object') return;
    const ev = latestElevator as Record<string, unknown>;
    const nextTopic = String(ev.topic || ev.title || ev.knowledge_id || '知識エレベーター');
    const nextId = typeof ev.knowledge_id === 'string' ? ev.knowledge_id.trim() || undefined : undefined;
    const nextSource = typeof ev.source_path === 'string' ? ev.source_path.trim() || undefined : undefined;
    const nextCurrent = parseFloor(ev.current_floor) ?? 1;
    const mappedFloors = buildFloorMapFromElevator(ev.floors, nextTopic);
    const nextMax = resolveMaxFloor(ev.max_floor, mappedFloors, parseFloor(ev.current_floor));

    setElevatorTopic(nextTopic);
    setElevatorKnowledgeId(nextId);
    setElevatorSourcePath(nextSource);
    setElevatorFloorMap(mappedFloors);
    setMaxFloor(nextMax);
    setCurrentFloor(nextCurrent);
  }, [latestElevator]);

  const [zipModalState, setZipModalState] = useState<{ isOpen: boolean; file: File | null }>({
    isOpen: false,
    file: null,
  });
  const [editModalState, setEditModalState] = useState<{ isOpen: boolean; blockData: unknown }>({
    isOpen: false,
    blockData: null,
  });

  const [screenshots, setScreenshots] = useState<Screenshot[]>([]);
  const [memories, setMemories] = useState<MemoriesState>(createEmptyMemories);
  const savingIdsRef = useRef<Set<string>>(new Set());
  void savingIdsRef;

  // ⚙️ メニュー ＆ サブスク管理State
  const [isGearMenuOpen, setIsGearMenuOpen] = useState<boolean>(false);
  const [activeSettingsModal, setActiveSettingsModal] = useState<GearSubModalType>(null);
  const [subState, setSubState] = useState<SubscriptionState>(INITIAL_SUB_STATE);
  const [subToast, setSubToast] = useState<string | null>(null);
  const [personalIntelEnabled, setPersonalIntelEnabled] = useState<boolean>(true);
  const [watermarkEnabled, setWatermarkEnabled] = useState<boolean>(true);
  const [publicLinks, setPublicLinks] = useState(INITIAL_PUBLIC_LINKS);

  useEffect(() => {
    const handleGlobalGearClick = (e: MouseEvent) => {
      const target = e.target as HTMLElement | null;
      if (!target) return;
      const text = (target.textContent || '').trim();
      if (text === '⚙️' || target.closest('[data-gear-trigger="true"]')) {
        e.stopPropagation();
        setIsGearMenuOpen((prev) => !prev);
      }
    };
    document.addEventListener('click', handleGlobalGearClick);
    return () => document.removeEventListener('click', handleGlobalGearClick);
  }, []);

  useEffect(() => {
    fetch(`${ENV_API_BASE_URL}/api/to/subscription/status`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data && data.plan) setSubState((prev) => ({ ...prev, ...data }));
      })
      .catch(() => {});
  }, []);

  const [vscode] = useState<VsCodeApi | null>(() => {
    if (typeof window !== 'undefined' && typeof window.acquireVsCodeApi === 'function') {
      try {
        return window.acquireVsCodeApi();
      } catch {}
    }
    return null;
  });
  void vscode;

  const handleChargeDeposit = async (amount: number) => {
    if (amount < 50) {
      setSubToast('🚫 日本円のカード決済は最低50円からの制限があるため、1円単発のカード決済は拒否されます！');
      return;
    }
    if (subState.user_wallet_jpy < amount) {
      setSubToast('⚠️ ユーザー財布の所持金が不足しています！');
      return;
    }
    try {
      const res = await fetch(`${ENV_API_BASE_URL}/api/to/subscription/checkout`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'charge_deposit', charge_amount_jpy: amount }),
      });
      if (res.ok) {
        const data = await res.json();
        setSubState((prev) => ({ ...prev, ...data.state }));
        setSubToast(data.message);
        return;
      }
    } catch {}

    const fee = Math.max(1, Math.round(amount * 0.036));
    const net = amount - fee;
    setSubState((prev) => ({
      ...prev,
      user_wallet_jpy: prev.user_wallet_jpy - amount,
      app_deposit_jpy: prev.app_deposit_jpy + amount,
      gateway_fee_jpy: prev.gateway_fee_jpy + fee,
      operator_revenue_jpy: prev.operator_revenue_jpy + net,
    }));
    setSubToast(`💳 ¥${amount}をチャージしました！（手数料3.6%: ¥${fee} / 運営売上: +¥${net}）`);
  };

  const handleSubscribeOneYen = async (method: 'demo_instant' | 'deposit_wallet') => {
    if (method === 'deposit_wallet' && subState.app_deposit_jpy < 1) {
      setSubToast('⚠️ デポジット残高が0ptです。先に+¥50または+¥100チャージを押してください！');
      return;
    }
    try {
      const res = await fetch(`${ENV_API_BASE_URL}/api/to/subscription/checkout`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'subscribe_1yen', payment_method: method }),
      });
      if (res.ok) {
        const data = await res.json();
        setSubState((prev) => ({ ...prev, ...data.state }));
        setSubToast(data.message);
        return;
      }
    } catch {}

    setSubState((prev) => ({
      ...prev,
      plan: 'pro_1yen',
      price_jpy: 1,
      gacha_tickets: prev.gacha_tickets + 10,
      user_wallet_jpy: method === 'demo_instant' ? prev.user_wallet_jpy - 1 : prev.user_wallet_jpy,
      app_deposit_jpy: method === 'deposit_wallet' ? prev.app_deposit_jpy - 1 : prev.app_deposit_jpy,
      operator_revenue_jpy:
        method === 'demo_instant' ? prev.operator_revenue_jpy + 1 : prev.operator_revenue_jpy,
    }));
    setSubToast('🎉 月額1円サブスク登録完了！ガチャ券10枚が追加付与されました！');
  };

  const handlePullGacha = async (count: number) => {
    if (subState.gacha_tickets < count) {
      setSubToast(`⚠️ ガチャ券が足りません（所持: ${subState.gacha_tickets}枚）`);
      return;
    }
    try {
      const res = await fetch(`${ENV_API_BASE_URL}/api/to/subscription/gacha-pull`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ count }),
      });
      if (res.ok) {
        const data = await res.json();
        setSubState((prev) => ({ ...prev, ...data.state }));
        setSubToast(data.message);
        return;
      }
    } catch {}

    const pulled: GachaItem[] = Array.from(
      { length: count },
      () => GACHA_POOL[Math.floor(Math.random() * GACHA_POOL.length)],
    );
    setSubState((prev) => ({
      ...prev,
      gacha_tickets: prev.gacha_tickets - count,
      gacha_inventory: [...pulled, ...prev.gacha_inventory],
    }));
    setSubToast(`🎰 ${count}回ガチャを引きました！`);
  };

  const handleSend = (text: unknown) => {
    if (typeof text === 'string') {
      if (HIGH_RATED_TRIGGER.test(text)) {
        setIsHighRatedOpen(true);
        addSystemMessage('⭐ 高評価リストを開きました。');
        return;
      }

      if (/(サブスク|定期購入|ガチャ券|1円決済)/.test(text)) {
        setActiveSettingsModal('subscription');
        addSystemMessage('💳 定期購入の管理を開きました。');
        return;
      }

      if (/(ポスター|チラシ).*(作|開|画面)/.test(text)) {
        setActiveTab('poster');
        addSystemMessage('🎨 Wordポスター作成パネルを開きました。');
        return;
      }
    }
    return sendMessage(text);
  };

  // 🎮 将来の Unity Workbench 連携トリガー
  const handleTriggerUnityBridge = (templateId: UnityTemplateId, fallbackPrompt: string) => {
    setIsUnityMenuOpen(false);
    const payload: UnityWorkbenchBridgePayload = {
      schema: 'to.unity.stages.v1',
      template_id: templateId,
      source_tab: activeTab,
      plant_count: plantCount,
      selected_plants: Array.from(new Set(placedPlants.map((p) => p.plant.id))),
      requested_at: new Date().toISOString(),
    };

    if (onUnityBridgeRequest) {
      onUnityBridgeRequest(payload);
      addSystemMessage(`🎮 Unity Workbench (${templateId}) へ連携データを送信しました。`);
      return;
    }

    setActiveTab('default');
    handleSend(fallbackPrompt);
  };

  const handleSelectFloor = (floor: number, info: FloorInfo, isTopFloor: boolean) => {
    setCurrentFloor(floor);
    setIsElevatorOpen(false);
    const topNote = isTopFloor ? '（最上階）' : '';
    handleSend(
      `エレベーターで${floor}F「${info.title}」${topNote}へ移動しました。この階層の内容を案内してください。`,
    );
  };

  const handleSelectSavedElevator = (
    bookmark: SavedElevatorBookmark,
    floor: number,
    info: FloorInfo,
    isTopFloor: boolean,
  ) => {
    setCurrentFloor(floor);
    setMaxFloor(resolveMaxFloor(bookmark.maxFloor, bookmark.floorMap, floor));
    setElevatorTopic(bookmark.topicTitle);
    setElevatorKnowledgeId(bookmark.knowledgeId);
    setElevatorSourcePath(bookmark.sourcePath);
    setElevatorFloorMap(bookmark.floorMap);
    setIsElevatorOpen(false);

    const topNote = isTopFloor ? '（最上階）' : '';
    handleSend(
      `保存済みエレベーター「${bookmark.topicTitle}」の${floor}F「${info.title}」${topNote}へ移動しました。この階層の内容を案内してください。`,
    );
  };

  const handleChatModeChange = (nextMode: string) => {
    if (isLoading || nextMode === chatMode) return;
    setChatMode(nextMode);
    addSystemMessage(
      nextMode === CHAT_MODES.AI
        ? 'AIモードを選択しました。'
        : 'チャットボットモードを選択しました。',
    );
  };

  const backendModeLabel = backendMode === CHAT_MODES.CHATBOT ? 'チャットボット' : 'AI';

  const saveMemory = async (type: MemoryType, payload: unknown) => {
    const key = `ai_mem_${type}`;
    const savedAt = new Date().toISOString();
    try {
      localStorage.setItem(key, JSON.stringify({ payload, updatedAt: savedAt }));
      setMemories((prev) => ({
        ...prev,
        [type]: { id: `${type}-${Date.now()}`, payload, pending: false, createdAt: savedAt },
      }));
      addSystemMessage(`ローカルに${type}メモリを保存しました。`);
    } catch {
      addSystemMessage(`${type}メモリの保存に失敗しました。`);
    }
  };

  const saveScreenshot = async (file: File | null | undefined) => {
    if (!file) return;
    try {
      const tempId = `shot-temp-${Date.now()}-${randomSuffix()}`;
      const filename = file.name || `screenshot-${Date.now()}.png`;
      const dataUrl = await fileToDataUrl(file);
      const storageKey = `ai_screenshot_${tempId}`;
      localStorage.setItem(storageKey, dataUrl);
      setScreenshots((prev) => [
        {
          id: `local-${tempId}`,
          filename,
          uri: storageKey,
          mime: file.type || 'image/png',
          createdAt: new Date().toISOString(),
          dataUrl,
          pending: false,
        },
        ...prev,
      ]);
      addSystemMessage(`スクリーンショットを保存しました: ${filename}`);
    } catch {
      addSystemMessage('スクリーンショットの保存に失敗しました。');
    }
  };

  const handleDeleteScreenshot = (screenshotId: string) => {
    setScreenshots((prev) => prev.filter((s) => s.id !== screenshotId));
  };

  const handleUseScreenshot = (screenshot: Screenshot | null | undefined) => {
    if (!screenshot?.dataUrl) return;
    const file = dataURLToFile(screenshot.dataUrl, screenshot.filename || 'screenshot.png');
    sendImage(file);
    addSystemMessage('スクリーンショットを解析に送信しました。');
  };

  const handleImageUpload = (file: File) => {
    void saveScreenshot(file);
    sendImage(file);
  };

  const openManualEdit = (block: unknown) => {
    if (onOpenManualEdit) {
      onOpenManualEdit(block);
      return;
    }
    setEditModalState({ isOpen: true, blockData: block });
  };

  const handleOptionSelect = (selectedOptions: unknown) => {
    if (typeof selectedOptions === 'string' && selectedOptions.trim()) {
      setActiveTab('default');
      handleSend(selectedOptions);
      return;
    }
    if (
      typeof selectedOptions === 'object' &&
      selectedOptions !== null &&
      (selectedOptions as any).action === 'send_chat'
    ) {
      setActiveTab('default');
      handleSend((selectedOptions as any).text);
      return;
    }
    const options: string[] = Array.isArray(selectedOptions) ? (selectedOptions as string[]) : [];
    addSystemMessage(`選択結果: ${options.join(', ')}`);
    if (options.includes('自分で編集')) {
      const latestUiCodeMessage = [...(messages as unknown as ChatMessageLike[])]
        .reverse()
        .find((m) => m.type === 'ui_code');
      const firstBlock =
        latestUiCodeMessage?.content?.blocks?.[0] ??
        latestUiCodeMessage?.blocks?.[0] ??
        latestUiCodeMessage?.text?.blocks?.[0];
      if (firstBlock) openManualEdit(firstBlock);
    }
  };

  return (
    <div
      onTouchStart={handleTouchStart}
      onTouchEnd={handleTouchEnd}
      className={`relative flex h-[100dvh] w-full overflow-hidden border-l bg-white transition-all duration-300 dark:bg-slate-900 ${
        isPastingImage
          ? 'ring-4 ring-blue-500 shadow-[0_0_40px_rgba(59,130,246,0.3)]'
          : 'border-slate-200 dark:border-slate-800'
      }`}
    >
      {/* 📱 モバイル用：スライドメニュー表示時の背景オーバーレイ */}
      {isSideMenuOpen && (
        <div
          onClick={() => setIsSideMenuOpen(false)}
          className="fixed inset-0 z-30 bg-black/40 md:hidden"
          aria-hidden="true"
        />
      )}

      {/* 左：サイドメニュータブ（PCは常時表示 / スマホは左からスライドイン） */}
      <div
        className={`fixed inset-y-0 left-0 z-40 transition-transform duration-200 ease-out md:static md:translate-x-0 ${
          isSideMenuOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <WorkspaceSideTabs
          activeTab={activeTab}
          onSelectTab={(tab) => {
            setActiveTab(tab);
            setIsSideMenuOpen(false);
          }}
          onQuickPrompt={(prompt) => {
            setActiveTab('default');
            setIsSideMenuOpen(false);
            handleSend(prompt);
          }}
          onCloseMobile={() => setIsSideMenuOpen(false)}
        />
      </div>

      {/* 右：メインワークスペース */}
      <div className="relative flex min-w-0 flex-1 flex-col overflow-hidden">
        {/* 📱 スマホ最上部バー：常に「🐟 To Workspace」と開閉ボタンを表示 */}
        <WorkspaceMobileTopBar
          isOpen={isSideMenuOpen}
          onToggle={() => setIsSideMenuOpen((prev) => !prev)}
        />

        {/* 上部ツールバー：スマホでは横スライド（1行固定） */}
        <section className="relative z-20 shrink-0 border-b border-slate-200 bg-slate-50 px-2 py-1.5 sm:px-3 sm:py-2 dark:border-slate-700 dark:bg-slate-950">
          <div className="flex flex-nowrap items-center gap-2 overflow-x-auto md:flex-wrap md:justify-between">
            <div className="flex shrink-0 items-center gap-2">
              <div className="inline-flex shrink-0 rounded-lg bg-slate-200 p-1 dark:bg-slate-800" role="group">
                <button
                  type="button"
                  disabled={isLoading}
                  onClick={() => handleChatModeChange(CHAT_MODES.AI)}
                  className={`rounded-md px-3 py-1 text-xs font-semibold transition sm:py-1.5 sm:text-sm ${
                    isAiMode ? 'bg-blue-600 text-white shadow' : 'text-slate-600 dark:text-slate-300'
                  }`}
                >
                  AI
                </button>
                <button
                  type="button"
                  disabled={isLoading}
                  onClick={() => handleChatModeChange(CHAT_MODES.CHATBOT)}
                  className={`rounded-md px-3 py-1 text-xs font-semibold transition sm:py-1.5 sm:text-sm ${
                    isChatbotMode
                      ? 'bg-emerald-600 text-white shadow'
                      : 'text-slate-600 dark:text-slate-300'
                  }`}
                >
                  チャットボット
                </button>
              </div>
            </div>

            <div className="flex shrink-0 flex-nowrap items-center gap-2 text-xs md:flex-wrap">
              {/* 🌿 ランダム植物配置コントロール（初期値0） */}
              <div className="flex shrink-0 items-center gap-1 rounded-md border border-emerald-300/70 bg-emerald-50 px-2 py-0.5 text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300">
                <span className="font-semibold">🌿 植物</span>
                <input
                  type="number"
                  min={0}
                  max={24}
                  value={plantCount}
                  onChange={(e) => {
                    const n = parseInt(e.target.value, 10);
                    setPlantCount(Number.isNaN(n) ? 0 : Math.max(0, Math.min(24, n)));
                  }}
                  aria-label="画面に配置する植物の数"
                  className="w-12 rounded border border-emerald-300 bg-white px-1.5 py-0.5 text-center font-mono text-xs text-slate-900 dark:border-emerald-700 dark:bg-slate-900 dark:text-slate-100"
                />
                {plantCount > 0 && (
                  <button
                    type="button"
                    onClick={() => setPlantSeed((s) => s + 1)}
                    title="植物をランダムに再配置"
                    className="rounded px-1 py-0.5 hover:bg-emerald-200/70 dark:hover:bg-emerald-800/70"
                  >
                    🎲
                  </button>
                )}
              </div>

              {/* 🎮 将来の Unity Workbench 連携メニュー */}
              <div className="relative shrink-0">
                <button
                  type="button"
                  onClick={() => setIsUnityMenuOpen((prev) => !prev)}
                  className="rounded-md bg-violet-100 px-2 py-1 font-semibold text-violet-700 hover:bg-violet-200 dark:bg-violet-950 dark:text-violet-300"
                  title="Unity Workbench (to.unity.stages.v1) 連携"
                >
                  🎮 Unity
                </button>
                {isUnityMenuOpen && (
                  <div className="absolute right-0 z-50 mt-1 w-56 rounded-xl border border-slate-200 bg-white p-1.5 shadow-xl dark:border-slate-700 dark:bg-slate-900">
                    <div className="px-2 py-1 text-[10px] font-bold text-slate-400">
                      Unity Workbench 連携 (stages.v1)
                    </div>
                    {UNITY_QUICK_PRESETS.map((preset) => (
                      <button
                        key={preset.id}
                        type="button"
                        onClick={() => handleTriggerUnityBridge(preset.id, preset.prompt)}
                        className="block w-full rounded-lg px-2.5 py-1.5 text-left text-xs text-slate-700 hover:bg-violet-50 dark:text-slate-200 dark:hover:bg-slate-800"
                      >
                        {preset.label}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <button
                type="button"
                onClick={() => setIsHighRatedOpen(true)}
                className="shrink-0 rounded-md bg-amber-100 px-2 py-1 font-semibold text-amber-700 dark:bg-amber-950 dark:text-amber-300"
              >
                ⭐ 高評価
              </button>
              <button
                type="button"
                disabled={isLoading}
                onClick={() => setIsShareOpen(true)}
                className="shrink-0 rounded-md bg-emerald-100 px-2 py-1 font-semibold text-emerald-700 hover:bg-emerald-200 dark:bg-emerald-950 dark:text-emerald-300 disabled:opacity-50"
              >
                🛡️ 共有
              </button>
              <button
                type="button"
                onClick={() => setIsGearMenuOpen((prev) => !prev)}
                className="shrink-0 rounded-md bg-indigo-100 px-2 py-1 font-semibold text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300"
              >
                ⚙️ 設定・サブスク (🎫{subState.gacha_tickets})
              </button>
              <button
                type="button"
                disabled={maxFloor === undefined}
                onClick={() => setIsElevatorOpen(true)}
                className="ml-auto flex shrink-0 items-center gap-1.5 rounded-lg border border-amber-400/60 bg-slate-900 px-2.5 py-1 font-mono text-xs font-bold text-amber-300 shadow-sm hover:bg-slate-800 transition-colors"
                title={`エレベーター（${elevatorTopic}）`}
              >
                <span>🛗</span>
                <span>{currentFloor}F</span>
                <span className="text-[10px] text-slate-400">
                  / {maxFloor === undefined ? '未設定' : `${maxFloor}F`}
                </span>
              </button>
              <span className="shrink-0 rounded-full bg-white px-2 py-1 text-slate-600 shadow-sm dark:bg-slate-800 dark:text-slate-300">
                選択: {modeLabel}
              </span>
              <span className="shrink-0 rounded-full bg-amber-100 px-2 py-1 text-amber-700 dark:bg-amber-950 dark:text-amber-300">
                Backend: {backendModeLabel}
                {isBackendModeConfirmed ? '・同期済み' : '・次回送信で同期'}
              </span>
            </div>
          </div>
        </section>

        <div className="relative z-20 shrink-0">
          <AiChatHeader
            panelWidth={panelWidth}
            setPanelWidth={setPanelWidth}
            onCreateDB={onCreateDB}
            onLoadHistory={loadHistory}
            onOpenMemory={() => setIsMemoryOpen(true)}
            onDownloadZip={() => console.log('ZIPダウンロード')}
            onUploadImage={handleImageUpload}
            onUploadZip={(file: File) => setZipModalState({ isOpen: true, file })}
            onSaveProjectMemory={(metadata: unknown) => saveMemory('project', metadata)}
            onSaveRuleMemory={(rule: unknown) => saveMemory('rule', rule)}
          />
        </div>

        {/* コンテンツ領域（チャット / ポスター / GitHub） */}
        <div className="relative flex min-h-0 flex-1 flex-col overflow-hidden">
          {activeTab === 'github' ? (
            <div className="relative z-10 flex-1 min-h-0 overflow-y-auto p-4">
              <GitHubExplorerWidget
                onOptionSelect={(prompt) => {
                  setActiveTab('default');
                  handleSend(prompt);
                }}
              />
            </div>
          ) : activeTab === 'poster' ? (
            <div className="relative z-10 flex-1 min-h-0 overflow-y-auto p-4">
              <PosterBuilderPanel apiBaseUrl={ENV_API_BASE_URL} />
            </div>
          ) : (
            <>
              {/* メッセージ表示エリア（植物オーバーレイはここだけに収めて送信ボタンに被らせない） */}
              <div className="relative flex min-h-0 flex-1 flex-col overflow-hidden">
                <div className="relative z-10 flex flex-1 min-h-0 flex-col overflow-y-auto">
                  <AiChatMessageList
                    messages={messages}
                    isLoading={isLoading}
                    onOptionSelect={handleOptionSelect}
                    onOpenManualEdit={openManualEdit}
                    apiBaseUrl={ENV_API_BASE_URL}
                  />
                </div>

                {placedPlants.length > 0 && (
                  <div
                    aria-hidden="true"
                    className="pointer-events-none absolute inset-0 z-20 overflow-hidden"
                  >
                    {placedPlants.map((item) => (
                      <img
                        key={item.key}
                        src={item.src}
                        alt={item.plant.name}
                        onError={(e) => {
                          const img = e.currentTarget;
                          if (img.src !== item.fallbackSrc) {
                            img.src = item.fallbackSrc;
                          }
                        }}
                        style={{
                          position: 'absolute',
                          left: item.left,
                          top: item.top,
                          width: `${item.size}px`,
                          transform: `translate(-50%, -50%) rotate(${item.rotate}deg)`,
                          opacity: 0.85,
                        }}
                        className="select-none drop-shadow-md transition-all duration-300"
                      />
                    ))}
                  </div>
                )}
              </div>

              {/* 入力欄：iOS等の下部ホームバー回避 */}
              <div className="relative z-20 shrink-0 border-t border-slate-200 bg-white pb-[env(safe-area-inset-bottom)] dark:border-slate-800 dark:bg-slate-900">
                <AiChatInput
                  onSend={handleSend}
                  isLoading={isLoading}
                  onSendImage={handleImageUpload}
                  forceJsonMode={forceJsonMode}
                  setForceJsonMode={setForceJsonMode}
                />
              </div>
            </>
          )}
        </div>
      </div>

      {/* 各種ドロワー・モーダル */}
      <MemoryDrawer
        isOpen={isMemoryOpen}
        onClose={() => setIsMemoryOpen(false)}
        screenshots={screenshots}
        memories={memories}
        onUseScreenshot={handleUseScreenshot}
        onDeleteScreenshot={handleDeleteScreenshot}
        onSaveMemory={saveMemory}
      />

      <ZipUploadModal
        isOpen={zipModalState.isOpen}
        file={zipModalState.file}
        onClose={() => setZipModalState({ isOpen: false, file: null })}
        onComplete={() => {
          addSystemMessage('📁 ZIPプロジェクトを記憶しました。');
          setIsRagMode(true);
        }}
      />

      <ManualEditModal
        isOpen={editModalState.isOpen}
        blockData={editModalState.blockData}
        onClose={() => setEditModalState({ isOpen: false, blockData: null })}
        onSave={() => {
          setEditModalState({ isOpen: false, blockData: null });
          addSystemMessage('手動編集を保存しました。');
        }}
      />

      <HighRatedModal isOpen={isHighRatedOpen} onClose={() => setIsHighRatedOpen(false)} />

      {isShareOpen && (
        <ShareModal
          isOpen={isShareOpen}
          messages={messages}
          apiBaseUrl={ENV_API_BASE_URL}
          onClose={() => setIsShareOpen(false)}
        />
      )}

      <GearPopupMenu
        isOpen={isGearMenuOpen}
        plan={subState.plan}
        personalIntelEnabled={personalIntelEnabled}
        watermarkEnabled={watermarkEnabled}
        publicLinksCount={publicLinks.length}
        onClose={() => setIsGearMenuOpen(false)}
        onSelectModal={(m) => setActiveSettingsModal(m)}
        onDownloadData={() => exportImportantDataJson({ subscription: subState, memories })}
      />

      <SubscriptionModal
        isOpen={activeSettingsModal === 'subscription'}
        subState={subState}
        subToast={subToast}
        onClose={() => setActiveSettingsModal(null)}
        onClearToast={() => setSubToast(null)}
        onChargeDeposit={handleChargeDeposit}
        onSubscribeOneYen={handleSubscribeOneYen}
        onCancelSubscription={() =>
          setSubState((prev) => ({ ...prev, plan: 'free', price_jpy: 0 }))
        }
        onPullGacha={handlePullGacha}
      />

      <ElevatorModal
        isOpen={isElevatorOpen}
        currentFloor={currentFloor}
        maxFloor={maxFloor ?? 1}
        topicTitle={elevatorTopic}
        knowledgeId={elevatorKnowledgeId}
        sourcePath={elevatorSourcePath}
        floorMap={elevatorFloorMap}
        onSelectFloor={handleSelectFloor}
        onSelectSavedElevator={handleSelectSavedElevator}
        onClose={() => setIsElevatorOpen(false)}
      />

      <SettingsSubModals
        activeModal={activeSettingsModal}
        selectedModel={subState.selected_model}
        personalIntelEnabled={personalIntelEnabled}
        watermarkEnabled={watermarkEnabled}
        publicLinks={publicLinks}
        onClose={() => setActiveSettingsModal(null)}
        onOpenSubscription={() => setActiveSettingsModal('subscription')}
        onTogglePersonalIntel={setPersonalIntelEnabled}
        onToggleWatermark={setWatermarkEnabled}
        onDeletePublicLink={(id) => setPublicLinks((prev) => prev.filter((x) => x.id !== id))}
      />
    </div>
  );
}
