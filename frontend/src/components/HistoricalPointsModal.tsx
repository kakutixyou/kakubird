import React, { useMemo } from "react";
import historicalPersonasJson from "../data/historicalPersonas.json";
import type { HistoricalPersonaPoint } from "../types";

const HISTORICAL_DATA = historicalPersonasJson as HistoricalPersonaPoint[];

interface HistoricalPointsModalProps {
  selectedPersonaId: string;
  onSelectPersonaId: (id: string) => void;
  onLaunchBrowser: (personaId: string) => void;
  onClose: () => void;
}

export const HistoricalPointsModal: React.FC<HistoricalPointsModalProps> = ({
  selectedPersonaId,
  onSelectPersonaId,
  onLaunchBrowser,
  onClose,
}) => {
  const sortedPersonas = useMemo(
    () => [...HISTORICAL_DATA].sort((a, b) => a.kana.localeCompare(b.kana, "ja")),
    []
  );

  const currentPersona =
    HISTORICAL_DATA.find((p) => p.id === selectedPersonaId) || HISTORICAL_DATA[0];

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-2 sm:p-4 backdrop-blur-xs"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="bg-gray-900 border border-gray-700 rounded-xl max-w-md w-full p-4 sm:p-5 text-gray-100 shadow-2xl space-y-4"
      >
        <div className="flex items-center justify-between border-b border-gray-800 pb-3">
          <div className="flex items-center gap-2">
            <span className="text-xl">🎓</span>
            <h3 className="font-bold text-base text-amber-300">歴史・偉人 試験ポイント呼び出し</h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="px-2.5 py-1 rounded-lg bg-gray-800 hover:bg-gray-700 text-gray-300 hover:text-white text-xs font-bold"
          >
            ✕ 閉じる
          </button>
        </div>

        <div className="space-y-2">
          <label className="block text-xs text-gray-400">
            現在呼び出し中（または確認したい）人物・スタイルを選択：
          </label>
          <select
            value={selectedPersonaId}
            onChange={(e) => onSelectPersonaId(e.target.value)}
            className="w-full px-3 py-2 rounded-lg bg-gray-800 border border-gray-700 text-sm text-white focus:outline-none focus:border-amber-500"
          >
            {sortedPersonas.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}（{p.category}）
              </option>
            ))}
          </select>
        </div>

        <div className="p-3.5 rounded-lg bg-gray-800/70 border border-gray-700 space-y-1.5">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <span className="font-bold text-sm text-amber-300">{currentPersona.name}</span>
            <span className="text-[10px] px-2 py-0.5 rounded bg-gray-700 text-gray-300">
              {currentPersona.archetype}
            </span>
          </div>

          {currentPersona.isExamTarget ? (
            <p className="text-xs text-gray-300 leading-relaxed">
              試験に出る重要ポイントが <strong>{currentPersona.points.length}件</strong>{" "}
              登録されています。下のボタンを押すと別ブラウザが立ち上がり、50音順リスト（◁ / ▽）からワンクリックで文章をコピーできます。
            </p>
          ) : (
            <div className="text-xs text-indigo-200 bg-indigo-950/60 border border-indigo-800/70 p-2.5 rounded leading-relaxed">
              {currentPersona.aiNote}
            </div>
          )}
        </div>

        <div className="flex items-center justify-end gap-2 pt-2 border-t border-gray-800">
          <button
            type="button"
            onClick={onClose}
            className="px-3.5 py-2 rounded-lg bg-gray-800 hover:bg-gray-700 text-xs text-gray-300 transition-colors"
          >
            キャンセル
          </button>
          <button
            type="button"
            onClick={() => onLaunchBrowser(currentPersona.id)}
            className="px-4 py-2 rounded-lg bg-amber-600 hover:bg-amber-500 text-white text-xs font-bold flex items-center gap-1.5 shadow-lg transition-colors"
          >
            <span>🌐</span>
            <span>新しいブラウザでポイント一覧を開く</span>
          </button>
        </div>
      </div>
    </div>
  );
};
