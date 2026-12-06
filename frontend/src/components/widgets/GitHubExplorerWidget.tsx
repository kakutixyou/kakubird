// frontend/src/components/widgets/GithubExplorerWidget.tsx
import React, { useMemo, useState } from "react";

// ==========================================
// 1. 型定義
// ==========================================

export type ApiLanguageFilter = "all" | "Python" | "Go" | "TypeScript/JS" | "OpenAPI/Config";

export interface ApiFileItem {
  path: string;
  language: string;
  category: string;
  html_url: string;
}

export interface RepoShowcaseItem {
  name?: string;
  full_name: string;
  description: string;
  language: string;
  stars: number;
  url: string;
  updated_at?: string;
}

export interface LiveGithubStats {
  login?: string;
  public_repos?: number;
  followers?: number;
  html_url?: string;
}

export interface GitHubExplorerData {
  mode?: "repo_scan" | "showcase" | "guide" | string;
  repo?: string;
  default_branch?: string;
  repo_url?: string;
  description?: string;
  api_files?: ApiFileItem[];
  items?: RepoShowcaseItem[];
  live_stats?: LiveGithubStats;
  markdown?: string;
}

export interface GitHubExplorerWidgetProps {
  initialData?: Partial<GitHubExplorerData>;
  onOptionSelect?: (prompt: string) => void;
}

// ==========================================
// 2. デモ用初期データ（バックエンド未接続時も即プレビュー可能）
// ==========================================

const FALLBACK_GITHUB_DATA: GitHubExplorerData = {
  mode: "repo_scan",
  repo: "sample-user/to-ai-project",
  default_branch: "main",
  repo_url: "https://github.com/sample-user/to-ai-project",
  description: "FastAPI + Go + React で構築されたローカルAIワークスペース",
  api_files: [
    {
      path: "backend/api/ai_server.py",
      language: "Python",
      category: "FastAPI / Flask / Server",
      html_url: "https://github.com/sample-user/to-ai-project/blob/main/backend/api/ai_server.py",
    },
    {
      path: "backend/api/routes_chat.py",
      language: "Python",
      category: "FastAPI / Flask / Server",
      html_url: "https://github.com/sample-user/to-ai-project/blob/main/backend/api/routes_chat.py",
    },
    {
      path: "tools/VSCode/main.go",
      language: "Go",
      category: "net/http / Gin / Echo",
      html_url: "https://github.com/sample-user/to-ai-project/blob/main/tools/VSCode/main.go",
    },
    {
      path: "frontend/src/components/sharing/ShareApi.ts",
      language: "TypeScript/JS",
      category: "Express / Next.js / API Client",
      html_url: "https://github.com/sample-user/to-ai-project/blob/main/frontend/src/components/sharing/ShareApi.ts",
    },
  ],
};

// ==========================================
// 3. 補助バッジコンポーネント
// ==========================================

function LanguageBadge({ language }: { language: string }): React.ReactElement {
  const styles: Record<string, string> = {
    Python:
      "bg-sky-50 text-sky-700 border-sky-200 dark:bg-sky-950/50 dark:text-sky-300 dark:border-sky-800",
    Go:
      "bg-cyan-50 text-cyan-700 border-cyan-200 dark:bg-cyan-950/50 dark:text-cyan-300 dark:border-cyan-800",
    "TypeScript/JS":
      "bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-950/50 dark:text-amber-300 dark:border-amber-800",
    "OpenAPI/Config":
      "bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-800",
  };
  const cls =
    styles[language] ||
    "bg-slate-100 text-slate-700 border-slate-300 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700";

  return (
    <span className={`inline-flex items-center rounded-md border px-2 py-0.5 text-[11px] font-semibold ${cls}`}>
      {language}
    </span>
  );
}

// ==========================================
// 4. メインコンポーネント
// ==========================================

export default function GitHubExplorerWidget({
  initialData,
  onOptionSelect,
}: GitHubExplorerWidgetProps): React.ReactElement {
  const data: GitHubExplorerData = useMemo(() => {
    const hasContent =
      (initialData?.api_files && initialData.api_files.length > 0) ||
      (initialData?.items && initialData.items.length > 0) ||
      Boolean(initialData?.markdown);
    return hasContent ? { ...initialData } : FALLBACK_GITHUB_DATA;
  }, [initialData]);

  const mode = data.mode || "repo_scan";
  const apiFiles = data.api_files || [];
  const showcaseItems = data.items || [];

  const [langFilter, setLangFilter] = useState<ApiLanguageFilter>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");

  // 言語ごとの件数集計
  const langStats = useMemo(() => {
    const counts = { total: apiFiles.length, Python: 0, Go: 0, "TypeScript/JS": 0, "OpenAPI/Config": 0 };
    for (const f of apiFiles) {
      if (f.language in counts) {
        counts[f.language as keyof typeof counts] += 1;
      }
    }
    return counts;
  }, [apiFiles]);

  // フィルタ＆パス検索後のファイル一覧
  const filteredFiles = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return apiFiles.filter((f) => {
      const matchLang = langFilter === "all" || f.language === langFilter;
      const matchQuery = !q || f.path.toLowerCase().includes(q) || f.category.toLowerCase().includes(q);
      return matchLang && matchQuery;
    });
  }, [apiFiles, langFilter, searchQuery]);

  return (
    <div className="w-full space-y-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-800 dark:bg-slate-900">
      {/* 1. ヘッダー & 統計サマリーバー */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-3 dark:border-slate-800">
        <div>
          <div className="flex items-center gap-2">
            <span className="text-lg">🐙</span>
            <h3 className="text-base font-bold text-slate-900 dark:text-slate-100">
              {mode === "repo_scan"
                ? `API構造スキャン: ${data.repo || "Repository"}`
                : mode === "showcase"
                ? "Public リポジトリ紹介"
                : "GitHub ＆ API 活用ガイド"}
            </h3>
          </div>
          {data.description && (
            <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
              {data.description}
            </p>
          )}
        </div>

        {/* モード別の統計バッジ */}
        {mode === "repo_scan" && (
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <div className="rounded-lg bg-slate-50 px-3 py-1.5 dark:bg-slate-800">
              <span className="text-slate-500 dark:text-slate-400">検出API: </span>
              <span className="font-bold text-slate-900 dark:text-white">{langStats.total}件</span>
            </div>
            <div className="rounded-lg bg-sky-50 px-3 py-1.5 dark:bg-sky-950/40">
              <span className="text-sky-600 dark:text-sky-300">Python: </span>
              <span className="font-bold text-sky-700 dark:text-sky-200">{langStats.Python}</span>
            </div>
            <div className="rounded-lg bg-cyan-50 px-3 py-1.5 dark:bg-cyan-950/40">
              <span className="text-cyan-600 dark:text-cyan-300">Go: </span>
              <span className="font-bold text-cyan-700 dark:text-cyan-200">{langStats.Go}</span>
            </div>
            {data.repo_url && (
              <a
                href={data.repo_url}
                target="_blank"
                rel="noopener noreferrer"
                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200"
              >
                GitHub ↗
              </a>
            )}
          </div>
        )}
      </div>

      {/* 2. モードA: APIファイル自動検出ビュー */}
      {mode === "repo_scan" && (
        <>
          {/* フィルタタブ & パス検索バー */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-1.5">
              {(
                [
                  { id: "all", label: `すべて (${langStats.total})` },
                  { id: "Python", label: `Python (${langStats.Python})` },
                  { id: "Go", label: `Go (${langStats.Go})` },
                  { id: "TypeScript/JS", label: `TS/JS (${langStats["TypeScript/JS"]})` },
                  { id: "OpenAPI/Config", label: `OpenAPI (${langStats["OpenAPI/Config"]})` },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setLangFilter(tab.id)}
                  className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                    langFilter === tab.id
                      ? "bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900"
                      : "bg-slate-100 text-slate-600 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-300"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="ファイル名で絞り込み (例: routes_)"
              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-slate-800 outline-none focus:border-indigo-500 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100 sm:w-56"
            />
          </div>

          {/* 検出ファイル一覧 */}
          {filteredFiles.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-xs text-slate-500 dark:border-slate-700 dark:text-slate-400">
              条件に一致するAPI関連ファイルはありませんでした。
            </div>
          ) : (
            <div className="max-h-80 space-y-2 overflow-y-auto pr-1">
              {filteredFiles.map((file, idx) => (
                <div
                  key={`${file.path}-${idx}`}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50/60 p-3 transition hover:border-indigo-300 dark:border-slate-800 dark:bg-slate-950/40 dark:hover:border-indigo-700"
                >
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <LanguageBadge language={file.language} />
                      <a
                        href={file.html_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="break-all font-mono text-xs font-bold text-slate-800 hover:text-indigo-600 hover:underline dark:text-slate-100 dark:hover:text-indigo-400"
                      >
                        {file.path}
                      </a>
                    </div>
                    <div className="text-[11px] text-slate-500 dark:text-slate-400">
                      分類: {file.category}
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5">
                    {onOptionSelect && (
                      <button
                        type="button"
                        onClick={() =>
                          onOptionSelect(`${file.html_url} を読んでAPIの使い方を日本語で解説して`)
                        }
                        className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500"
                      >
                        📖 AI解説
                      </button>
                    )}
                    <a
                      href={file.html_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300"
                    >
                      開く ↗
                    </a>
                  </div>
                </div>
              ))}
            </div>
          )}
        </>
      )}

      {/* 3. モードB: Publicリポジトリ紹介カード（2選） */}
      {mode === "showcase" && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {showcaseItems.map((item, idx) => (
            <div
              key={`${item.full_name}-${idx}`}
              className="flex flex-col justify-between rounded-xl border border-slate-200 bg-slate-50/50 p-3.5 dark:border-slate-800 dark:bg-slate-950/40"
            >
              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <a
                    href={item.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="truncate text-sm font-bold text-indigo-600 hover:underline dark:text-indigo-400"
                  >
                    📦 {item.full_name}
                  </a>
                  <LanguageBadge language={item.language || "Multi"} />
                </div>
                <p className="text-xs leading-relaxed text-slate-600 dark:text-slate-300">
                  {item.description}
                </p>
              </div>

              <div className="mt-3 flex items-center justify-between border-t border-slate-200/70 pt-2.5 text-xs dark:border-slate-800">
                <span className="text-slate-500 dark:text-slate-400">
                  ⭐ {item.stars} {item.updated_at ? `・ 更新 ${item.updated_at}` : ""}
                </span>
                {onOptionSelect && (
                  <button
                    type="button"
                    onClick={() =>
                      onOptionSelect(`${item.full_name} のAPIファイルを検出して`)
                    }
                    className="rounded-lg bg-indigo-600 px-3 py-1 text-xs font-semibold text-white hover:bg-indigo-500"
                  >
                    🔎 APIスキャン
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* 4. モードC: GitHub 解説 ＆ リアルタイムAPI統計 */}
      {mode !== "repo_scan" && mode !== "showcase" && (
        <div className="space-y-3">
          {data.live_stats?.login && (
            <div className="flex flex-wrap items-center gap-2 rounded-xl bg-indigo-50/70 p-3 text-xs dark:bg-indigo-950/40">
              <span className="font-bold text-indigo-700 dark:text-indigo-300">
                ⚡ Live API ({data.live_stats.login}):
              </span>
              <span className="rounded bg-white px-2 py-0.5 font-semibold dark:bg-slate-800">
                公開リポジトリ {data.live_stats.public_repos ?? 0} 件
              </span>
              <span className="rounded bg-white px-2 py-0.5 font-semibold dark:bg-slate-800">
                フォロワー {data.live_stats.followers ?? 0} 人
              </span>
            </div>
          )}
          {data.markdown && (
            <div className="whitespace-pre-wrap rounded-xl border border-slate-200 bg-slate-50/60 p-3.5 text-xs leading-relaxed text-slate-700 dark:border-slate-800 dark:bg-slate-950/40 dark:text-slate-200">
              {data.markdown}
            </div>
          )}
        </div>
      )}
    </div>
  );
}