import React from "react";
import clsx from "clsx";
import type { SubscriptionState } from "../types";

interface SubscriptionModalProps {
  subState: SubscriptionState;
  subToast: string | null;
  onClearToast: () => void;
  onChargeDeposit: (amount: number) => void;
  onSubscribeOneYen: (method: "demo_instant" | "deposit_wallet") => void;
  onCancelSubscription: () => void;
  onPullGacha: (count: number) => void;
  onClose: () => void;
}

export const SubscriptionModal: React.FC<SubscriptionModalProps> = ({
  subState,
  subToast,
  onClearToast,
  onChargeDeposit,
  onSubscribeOneYen,
  onCancelSubscription,
  onPullGacha,
  onClose,
}) => {
  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-2 sm:p-4 backdrop-blur-sm overflow-y-auto"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="bg-gray-900 border border-amber-500/40 rounded-2xl max-w-4xl w-full p-4 sm:p-5 text-gray-100 shadow-2xl space-y-5 max-h-[94vh] overflow-y-auto"
      >
        {/* モーダルヘッダー */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-gray-800 pb-3">
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-xl">👑</span>
              <h3 className="font-extrabold text-base sm:text-lg text-amber-400">
                定期購入の管理（ローカル擬似決済 ＆ ガチャ券10枚シミュレーター）
              </h3>
              <span
                className={clsx(
                  "px-2.5 py-0.5 rounded-full text-xs font-bold",
                  subState.plan === "pro_1yen"
                    ? "bg-amber-500/20 border border-amber-400/50 text-amber-300"
                    : "bg-emerald-500/20 border border-emerald-500/40 text-emerald-300"
                )}
              >
                {subState.plan === "pro_1yen"
                  ? "👑 Proプラン契約中 (月額1円)"
                  : "🌱 無料プラン契約中 (0円)"}
              </span>
            </div>
            <p className="text-xs text-gray-400 mt-1">
              無料プランでガチャ券10枚、月額1円サブスクでさらにガチャ券10枚を付与！実際のお金の動き（50円下限・手数料3.6% vs ローカル0円決済）もここで実験できます。
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="px-3 py-1.5 rounded-lg bg-gray-800 hover:bg-gray-700 text-xs text-gray-300 font-bold"
          >
            ✕ 閉じる
          </button>
        </div>

        {/* トースト通知 */}
        {subToast && (
          <div className="rounded-xl bg-emerald-950/80 border border-emerald-500/50 px-4 py-2.5 text-xs text-emerald-200 flex items-center justify-between">
            <span>{subToast}</span>
            <button
              type="button"
              onClick={onClearToast}
              className="text-emerald-300 hover:text-white font-bold ml-3"
            >
              閉じる
            </button>
          </div>
        )}

        {/* 1. お金のやり取り可視化モニター */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 bg-gray-950 border border-gray-800 rounded-xl p-3.5">
          <div className="p-2.5 rounded-lg bg-gray-900 border border-sky-500/30">
            <div className="text-[11px] text-sky-300 font-bold">👛 ① ユーザー財布 (所持金)</div>
            <div className="text-xl font-extrabold text-white mt-1">
              ¥{subState.user_wallet_jpy.toLocaleString()}
            </div>
            <div className="text-[10px] text-gray-400 mt-0.5">初期残高 ¥1,000</div>
          </div>

          <div className="p-2.5 rounded-lg bg-gray-900 border border-indigo-500/30">
            <div className="text-[11px] text-indigo-300 font-bold">🏦 ② アプリ内デポジット残高</div>
            <div className="text-xl font-extrabold text-indigo-300 mt-1">
              {subState.app_deposit_jpy.toLocaleString()} pt
            </div>
            <div className="flex flex-wrap gap-1 mt-1.5">
              <button
                type="button"
                onClick={() => onChargeDeposit(50)}
                className="px-2 py-0.5 rounded bg-indigo-600 hover:bg-indigo-500 text-white text-[10px] font-bold"
              >
                +¥50チャージ
              </button>
              <button
                type="button"
                onClick={() => onChargeDeposit(100)}
                className="px-2 py-0.5 rounded bg-indigo-600 hover:bg-indigo-500 text-white text-[10px] font-bold"
              >
                +¥100
              </button>
              <button
                type="button"
                onClick={() => onChargeDeposit(1)}
                className="px-1.5 py-0.5 rounded bg-rose-950 border border-rose-700 text-rose-300 text-[10px]"
                title="1円直接カード決済エラーの実験"
              >
                ¥1実験
              </button>
            </div>
          </div>

          <div className="p-2.5 rounded-lg bg-gray-900 border border-rose-500/30">
            <div className="text-[11px] text-rose-300 font-bold">🏢 ③ 決済代行手数料 (3.6%)</div>
            <div className="text-xl font-extrabold text-rose-400 mt-1">
              ¥{subState.gateway_fee_jpy.toLocaleString()}
            </div>
            <div className="text-[10px] text-gray-400 mt-0.5">ローカル決済時は ¥0</div>
          </div>

          <div className="p-2.5 rounded-lg bg-gray-900 border border-emerald-500/30">
            <div className="text-[11px] text-emerald-300 font-bold">💰 ④ 運営金庫 (純売上)</div>
            <div className="text-xl font-extrabold text-emerald-400 mt-1">
              ¥{subState.operator_revenue_jpy.toLocaleString()}
            </div>
            <div className="text-[10px] text-gray-400 mt-0.5">あなたの手取り累計</div>
          </div>
        </div>

        {/* 2. 無料プラン vs 月額1円Proプラン ＆ ガチャコーナー */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="rounded-xl bg-gray-950 border border-gray-800 p-4 space-y-3">
            <div className="text-xs font-bold text-amber-300">
              📋 プラン比較 ＆ ガチャ券10枚特典（無料10枚 ＋ 1円Pro10枚）
            </div>

            <div className="p-3 rounded-lg bg-gray-900 border border-emerald-500/40 flex items-center justify-between">
              <div>
                <div className="text-xs font-bold text-emerald-300">🌱 無料プラン (Free - ¥0/月)</div>
                <div className="text-[11px] text-gray-400">初回ガチャ券10枚配布済・標準ローカルAI</div>
              </div>
              <span className="text-[11px] font-bold text-emerald-400">✅ 10枚受取済</span>
            </div>

            <div className="p-3 rounded-lg bg-gray-900 border border-amber-500/50 space-y-2.5">
              <div className="flex items-center justify-between">
                <div>
                  <div className="text-xs font-bold text-amber-300">👑 Pro 1円サブスク (¥1/月)</div>
                  <div className="text-[11px] text-gray-400">
                    契約ごとにゲームシミュレーション用ガチャ券10枚を追加プレゼント！
                  </div>
                </div>
                <span className="text-sm font-extrabold text-amber-300">¥1 / 月</span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => onSubscribeOneYen("demo_instant")}
                  className="py-2 px-3 rounded-lg bg-gradient-to-r from-amber-500 to-orange-500 hover:from-amber-400 hover:to-orange-400 text-gray-950 text-xs font-extrabold shadow"
                >
                  ⚡ ① ローカル1円決済 (+🎫10枚)
                </button>
                <button
                  type="button"
                  onClick={() => onSubscribeOneYen("deposit_wallet")}
                  className="py-2 px-3 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-bold shadow"
                >
                  🏦 ② デポジットから1円 (+🎫10枚)
                </button>
              </div>

              {subState.plan === "pro_1yen" && (
                <button
                  type="button"
                  onClick={onCancelSubscription}
                  className="w-full py-1.5 rounded-lg border border-gray-700 hover:border-rose-600 text-[11px] text-gray-300 hover:text-rose-300"
                >
                  無料プランへ解約する（ガチャ券は維持されます）
                </button>
              )}
            </div>
          </div>

          <div className="rounded-xl bg-gray-950 border border-indigo-500/40 p-4 flex flex-col justify-between space-y-3">
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold text-indigo-300">
                  🎰 ゲームシミュレーション連動ガチャ
                </span>
                <span className="px-2.5 py-0.5 rounded-full bg-amber-500/20 border border-amber-500/40 text-amber-300 text-xs font-extrabold">
                  🎫 所持: {subState.gacha_tickets}枚
                </span>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => onPullGacha(1)}
                  className="py-2 rounded-lg bg-gray-800 hover:bg-gray-700 text-xs font-bold text-white"
                >
                  🎫 1回引く (1枚)
                </button>
                <button
                  type="button"
                  onClick={() => onPullGacha(10)}
                  className="py-2 rounded-lg bg-gradient-to-r from-indigo-600 to-amber-500 hover:from-indigo-500 hover:to-amber-400 text-xs font-extrabold text-white shadow"
                >
                  ✨ 10連ガチャ (10枚)
                </button>
              </div>

              <div className="space-y-1.5 max-h-40 overflow-y-auto pr-1 pt-1">
                {subState.gacha_inventory.length === 0 ? (
                  <div className="text-[11px] text-gray-500 text-center py-6">
                    無料特典の10枚で今すぐ「✨ 10連ガチャ」を引けます！
                  </div>
                ) : (
                  subState.gacha_inventory.slice(0, 8).map((item, idx) => (
                    <div
                      key={`${item.id}_${idx}`}
                      className="p-2 rounded bg-gray-900 border border-gray-800 flex items-center justify-between text-[11px]"
                    >
                      <div>
                        <span className="font-bold text-amber-300 mr-1">[{item.rarity}]</span>
                        <span className="font-semibold text-white">{item.name}</span>
                        <div className="text-[10px] text-gray-400">{item.effect}</div>
                      </div>
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-gray-800 text-indigo-300 shrink-0">
                        {item.genre}
                      </span>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        </div>

        {/* 3. 直近の取引台帳 */}
        <div className="rounded-xl bg-gray-950 border border-gray-800 p-3.5 space-y-2">
          <div className="text-xs font-bold text-gray-300">📒 お金のやり取り・ガチャ券取引台帳</div>
          <div className="space-y-1.5 max-h-36 overflow-y-auto text-xs">
            {subState.transactions.map((tx) => (
              <div
                key={tx.id}
                className="p-2 rounded bg-gray-900/80 border border-gray-800 flex flex-wrap items-center justify-between gap-2"
              >
                <div>
                  <span className="text-[10px] text-gray-500 mr-2">{tx.timestamp}</span>
                  <span className="font-bold text-white">{tx.title}</span>
                  <div className="text-[11px] text-gray-400">{tx.note}</div>
                </div>
                <div className="flex items-center gap-3 font-mono text-[11px]">
                  <span className="text-sky-300">支払:¥{tx.amount_jpy}</span>
                  <span className="text-rose-400">手数料:¥{tx.fee_jpy}</span>
                  <span className="text-emerald-400">売上:+¥{tx.net_revenue_jpy}</span>
                  {tx.tickets_delta !== 0 && (
                    <span className="text-amber-300 font-bold">
                      🎫{tx.tickets_delta > 0 ? `+${tx.tickets_delta}` : tx.tickets_delta}枚
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
