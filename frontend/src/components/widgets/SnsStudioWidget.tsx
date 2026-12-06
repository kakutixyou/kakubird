import React, { useMemo, useState } from "react";

interface FlyerData {
  badge: string;
  headline: string;
  highlights: string[];
  cta: string;
  footer_info: string;
}

interface IndustryPreset {
  label: string;
  icon: string;
  default_theme: ThemeKey;
  catchphrase: string;
  sns_post: string;
  flyer: FlyerData;
}

interface SnsStudioData {
  selected_industry?: string;
  presets?: Record<string, IndustryPreset>;
}

type ThemeKey = "retro_pop" | "modern_clean" | "gourmet_warm" | "neon_creator";
type IconStyleKey = "neon" | "glass" | "badge" | "minimal";
type ViewMode = "sns" | "flyer" | "blog";

const THEMES: Record<
  ThemeKey,
  { name: string; bg: string; card: string; accent: string; text: string }
> = {
  retro_pop: {
    name: "レトロポップ",
    bg: "bg-gradient-to-br from-amber-100 via-orange-50 to-rose-100",
    card: "bg-white/95 border-2 border-orange-400 shadow-[4px_4px_0px_#fb923c]",
    accent: "bg-orange-500 text-white",
    text: "text-slate-800",
  },
  modern_clean: {
    name: "モダン・クリーン",
    bg: "bg-gradient-to-br from-slate-100 via-blue-50 to-indigo-100",
    card: "bg-white/85 backdrop-blur-md border border-blue-200 shadow-lg",
    accent: "bg-indigo-600 text-white",
    text: "text-slate-800",
  },
  gourmet_warm: {
    name: "グルメ・ウォーム",
    bg: "bg-gradient-to-br from-stone-200 via-amber-50 to-orange-100",
    card: "bg-stone-50/95 border border-amber-300 shadow-md",
    accent: "bg-amber-700 text-white",
    text: "text-stone-800",
  },
  neon_creator: {
    name: "ネオン・クリエイター",
    bg: "bg-gradient-to-br from-slate-950 via-indigo-950 to-fuchsia-950",
    card: "bg-slate-900/80 backdrop-blur-md border border-cyan-400/50 shadow-[0_0_20px_rgba(34,211,238,0.25)]",
    accent: "bg-gradient-to-r from-cyan-500 to-fuchsia-500 text-white",
    text: "text-slate-100",
  },
};

const ICON_STYLES: Record<IconStyleKey, { name: string; className: string }> = {
  neon: {
    name: "ネオン枠",
    className:
      "rounded-xl border border-cyan-400 bg-slate-900/80 text-cyan-200 shadow-[0_0_12px_rgba(34,211,238,0.45)]",
  },
  glass: {
    name: "グラス",
    className:
      "rounded-2xl border border-white/40 bg-white/25 backdrop-blur-md shadow-sm",
  },
  badge: {
    name: "ポップバッジ",
    className:
      "rounded-full border-2 border-slate-900 bg-amber-300 text-slate-900 shadow-[2px_2px_0px_#0f172a]",
  },
  minimal: {
    name: "ミニマル",
    className: "rounded-lg border border-slate-300/60 bg-slate-500/10",
  },
};

export default function SnsStudioWidget({
  initialData,
  onOptionSelect,
}: {
  initialData?: SnsStudioData;
  onOptionSelect?: (payload: unknown) => void;
}) {
  const presets = initialData?.presets || {};
  const presetKeys = Object.keys(presets);
  const firstKey = initialData?.selected_industry || presetKeys[0] || "restaurant";

  const [industryKey, setIndustryKey] = useState<string>(firstKey);
  const currentPreset = presets[industryKey];

  const [theme, setTheme] = useState<ThemeKey>(
    currentPreset?.default_theme || "modern_clean"
  );
  const [iconStyle, setIconStyle] = useState<IconStyleKey>("neon");
  const [viewMode, setViewMode] = useState<ViewMode>("flyer");

  // 編集可能なテキスト状態
  const [shopName, setShopName] = useState<string>("サンプル店舗・サービス名");
  const [customSnsText, setCustomSnsText] = useState<string>(
    currentPreset?.sns_post || ""
  );
  const [customHeadline, setCustomHeadline] = useState<string>(
    currentPreset?.flyer?.headline || ""
  );
  const [customCta, setCustomCta] = useState<string>(
    currentPreset?.flyer?.cta || ""
  );
  const [copied, setCopied] = useState(false);

  const activeTheme = THEMES[theme];
  const activeIconClass = ICON_STYLES[iconStyle].className;

  const handleSelectIndustry = (key: string) => {
    setIndustryKey(key);
    const next = presets[key];
    if (!next) return;
    setTheme(next.default_theme || "modern_clean");
    setCustomSnsText(next.sns_post || "");
    setCustomHeadline(next.flyer?.headline || "");
    setCustomCta(next.flyer?.cta || "");
  };

  const blogOutline = useMemo(() => {
    const label = currentPreset?.label || "サービス";
    return [
      `1. 導入：${shopName}（${label}）が選ばれる理由`,
      `2. 目玉ポイント：${customHeadline}`,
      `3. お客様の声・活用シーン紹介`,
      `4. 特典・アクセス案内：${customCta}`,
    ].join("\n");
  }, [currentPreset, shopName, customHeadline, customCta]);

  const handleCopy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // fallback
    }
  };

  const handlePrintFlyer = () => {
    const win = window.open("", "_blank", "width=820,height=1050");
    if (!win) return;
    const highlights = (currentPreset?.flyer?.highlights || [])
      .map((h) => `<li style="margin:8px 0;font-size:18px;">✔ ${h}</li>`)
      .join("");
    win.document.write(`
      <!doctype html>
      <html lang="ja">
        <head>
          <meta charset="utf-8" />
          <title>${shopName} - チラシ印刷</title>
          <style>
            body { font-family: "Hiragino Sans", "Yu Gothic", sans-serif; padding: 36px; color: #1e293b; }
            .sheet { border: 4px solid #0f172a; border-radius: 16px; padding: 32px; max-width: 720px; margin: 0 auto; }
            .badge { display: inline-block; background: #f97316; color: #fff; padding: 6px 14px; border-radius: 999px; font-weight: bold; }
            h1 { font-size: 32px; margin: 16px 0; line-height: 1.3; }
            .cta { margin-top: 24px; padding: 18px; background: #fef3c7; border: 2px dashed #d97706; font-size: 20px; font-weight: bold; text-align: center; }
            .footer { margin-top: 24px; padding-top: 12px; border-top: 1px solid #cbd5e1; font-size: 14px; color: #475569; }
          </style>
        </head>
        <body>
          <div class="sheet">
            <div class="badge">${currentPreset?.flyer?.badge || "お知らせ"}</div>
            <h1>${customHeadline}</h1>
            <p style="font-size:18px;font-weight:bold;">${shopName}</p>
            <ul>${highlights}</ul>
            <div class="cta">🎁 ${customCta}</div>
            <div class="footer">${currentPreset?.flyer?.footer_info || ""}</div>
          </div>
          <script>window.onload = () => window.print();</script>
        </body>
      </html>
    `);
    win.document.close();
  };

  return (
    <div className={`w-full rounded-2xl p-4 transition-all duration-300 ${activeTheme.bg} ${activeTheme.text}`}>
      {/* 上部コントロールバー：テーマ＆アイコンスタイル着せ替え */}
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-xl bg-black/10 p-2.5 backdrop-blur-sm">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs font-bold opacity-80">🎨 背景:</span>
          {(Object.keys(THEMES) as ThemeKey[]).map((tKey) => (
            <button
              key={tKey}
              type="button"
              onClick={() => setTheme(tKey)}
              className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition ${
                theme === tKey
                  ? activeTheme.accent
                  : "bg-white/25 hover:bg-white/40"
              }`}
            >
              {THEMES[tKey].name}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs font-bold opacity-80">✨ アイコン:</span>
          {(Object.keys(ICON_STYLES) as IconStyleKey[]).map((iKey) => (
            <button
              key={iKey}
              type="button"
              onClick={() => setIconStyle(iKey)}
              className={`rounded-lg px-2 py-1 text-xs font-semibold transition ${
                iconStyle === iKey
                  ? activeTheme.accent
                  : "bg-white/25 hover:bg-white/40"
              }`}
            >
              {ICON_STYLES[iKey].name}
            </button>
          ))}
        </div>
      </div>

      {/* 業種メニューアイコン一覧 */}
      <div className="mb-4 grid grid-cols-2 gap-2 sm:grid-cols-3 md:grid-cols-6">
        {presetKeys.map((key) => {
          const item = presets[key];
          const isSelected = key === industryKey;
          return (
            <button
              key={key}
              type="button"
              onClick={() => handleSelectIndustry(key)}
              className={`flex flex-col items-center justify-center gap-1 p-2.5 text-center transition hover:scale-[1.03] ${activeIconClass} ${
                isSelected ? "ring-2 ring-amber-400 scale-[1.03]" : "opacity-80"
              }`}
            >
              <span className="text-2xl">{item.icon}</span>
              <span className="line-clamp-1 text-[11px] font-bold">
                {item.label}
              </span>
            </button>
          );
        })}
      </div>

      {/* メイン2カラム：左＝編集、右＝プレビュー */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* 左カラム：簡単カスタマイズ */}
        <div className={`rounded-xl p-4 lg:col-span-5 ${activeTheme.card}`}>
          <h3 className="mb-3 text-sm font-extrabold">🛠 内容カスタマイズ</h3>

          <label className="mb-1 block text-xs font-bold opacity-75">
            お店・学校・サービス名
          </label>
          <input
            value={shopName}
            onChange={(e) => setShopName(e.target.value)}
            className="mb-3 w-full rounded-lg border border-slate-400/40 bg-transparent px-3 py-1.5 text-sm outline-none focus:border-indigo-500"
          />

          <label className="mb-1 block text-xs font-bold opacity-75">
            チラシ大見出し
          </label>
          <input
            value={customHeadline}
            onChange={(e) => setCustomHeadline(e.target.value)}
            className="mb-3 w-full rounded-lg border border-slate-400/40 bg-transparent px-3 py-1.5 text-sm outline-none focus:border-indigo-500"
          />

          <label className="mb-1 block text-xs font-bold opacity-75">
            特典・行動喚起（CTA）
          </label>
          <input
            value={customCta}
            onChange={(e) => setCustomCta(e.target.value)}
            className="mb-3 w-full rounded-lg border border-slate-400/40 bg-transparent px-3 py-1.5 text-sm outline-none focus:border-indigo-500"
          />

          <label className="mb-1 block text-xs font-bold opacity-75">
            SNS投稿本文（{customSnsText.length}文字）
          </label>
          <textarea
            rows={4}
            value={customSnsText}
            onChange={(e) => setCustomSnsText(e.target.value)}
            className="w-full rounded-lg border border-slate-400/40 bg-transparent p-2.5 text-xs leading-relaxed outline-none focus:border-indigo-500"
          />
        </div>

        {/* 右カラム：モード切替プレビュー */}
        <div className={`rounded-xl p-4 lg:col-span-7 ${activeTheme.card}`}>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div className="flex gap-1.5">
              {(
                [
                  ["flyer", "📄 チラシ"],
                  ["sns", "📱 SNS投稿"],
                  ["blog", "📝 ブログ構成"],
                ] as [ViewMode, string][]
              ).map(([mKey, mLabel]) => (
                <button
                  key={mKey}
                  type="button"
                  onClick={() => setViewMode(mKey)}
                  className={`rounded-lg px-3 py-1.5 text-xs font-bold transition ${
                    viewMode === mKey
                      ? activeTheme.accent
                      : "bg-slate-500/15 hover:bg-slate-500/25"
                  }`}
                >
                  {mLabel}
                </button>
              ))}
            </div>

            <div className="flex gap-1.5">
              {viewMode === "flyer" ? (
                <button
                  type="button"
                  onClick={handlePrintFlyer}
                  className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-emerald-500"
                >
                  🖨 印刷 / PDF保存
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() =>
                    handleCopy(viewMode === "sns" ? customSnsText : blogOutline)
                  }
                  className="rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-sky-500"
                >
                  {copied ? "✅ コピー完了" : "📋 コピー"}
                </button>
              )}

              {onOptionSelect && (
                <button
                  type="button"
                  onClick={() =>
                    onOptionSelect(
                      `「${shopName}」のチラシ内容を8766でQR共有して`
                    )
                  }
                  className="rounded-lg bg-violet-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-violet-500"
                >
                  🔗 QR共有へ
                </button>
              )}
            </div>
          </div>

          {/* チラシプレビュー */}
          {viewMode === "flyer" && (
            <div className="rounded-xl border-2 border-dashed border-current/30 p-4">
              <span className={`inline-block rounded-full px-3 py-0.5 text-xs font-bold ${activeTheme.accent}`}>
                {currentPreset?.flyer?.badge || "おすすめ"}
              </span>
              <h2 className="mt-2 text-xl font-black leading-snug">
                {customHeadline}
              </h2>
              <p className="mt-1 text-xs font-bold opacity-75">{shopName}</p>
              <ul className="mt-3 space-y-1.5 text-sm">
                {(currentPreset?.flyer?.highlights || []).map((h, i) => (
                  <li key={i} className="flex items-start gap-2">
                    <span>✔</span>
                    <span>{h}</span>
                  </li>
                ))}
              </ul>
              <div className="mt-4 rounded-lg bg-amber-400/20 p-3 text-center text-sm font-extrabold">
                🎁 {customCta}
              </div>
              <p className="mt-3 border-t border-current/15 pt-2 text-[11px] opacity-75">
                {currentPreset?.flyer?.footer_info}
              </p>
            </div>
          )}

          {/* SNSプレビュー */}
          {viewMode === "sns" && (
            <div className="rounded-xl border border-current/20 p-4">
              <div className="mb-2 flex items-center gap-2">
                <div className={`flex h-9 w-9 items-center justify-center text-lg ${activeIconClass}`}>
                  {currentPreset?.icon || "📣"}
                </div>
                <div>
                  <div className="text-sm font-bold">{shopName}</div>
                  <div className="text-[11px] opacity-65">たった今 ・ 公開</div>
                </div>
              </div>
              <p className="whitespace-pre-wrap text-sm leading-relaxed">
                {customSnsText}
              </p>
            </div>
          )}

          {/* ブログ構成プレビュー */}
          {viewMode === "blog" && (
            <pre className="whitespace-pre-wrap rounded-xl border border-current/20 p-4 font-sans text-sm leading-relaxed">
              {blogOutline}
            </pre>
          )}
        </div>
      </div>
    </div>
  );
}