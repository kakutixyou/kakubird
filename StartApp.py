# StartApp.py
"""Start the main To backend, frontend, and 8766 Share Public Server on Windows."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional, Sequence

BACKEND_HOST = "127.0.0.1"
BACKEND_PORT = 8765
SHARE_HOST = "0.0.0.0"
SHARE_PROBE_HOST = "127.0.0.1"
SHARE_PORT = 8766
PREFERRED_FRONTEND_PORT = 5173
FRONTEND_PORT_SEARCH_LIMIT = 10
FRONTEND_HOST = "127.0.0.1"

# KnowledgeやHandlerの初期読込に時間がかかるため、Backendは長めに待つ。
BACKEND_STARTUP_TIMEOUT_SEC = 120
SHARE_STARTUP_TIMEOUT_SEC = 30
FRONTEND_STARTUP_TIMEOUT_SEC = 90


@dataclass(frozen=True)
class HttpProbeResult:
    ready: bool
    status: Optional[int] = None
    content_type: str = ""
    body_preview: str = ""
    error: str = ""


def is_port_in_use(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.25)
        return sock.connect_ex((host, port)) == 0


def kill_process_on_port(port: int) -> None:
    """Windowsのnetstatとtaskkillを使って指定ポートを使用中のプロセスを強制終了する"""
    try:
        result = subprocess.run(["netstat", "-ano"], capture_output=True, text=True)
        pids_to_kill = set()

        for line in result.stdout.splitlines():
            if f":{port}" in line and "LISTENING" in line:
                parts = line.strip().split()
                if len(parts) >= 5:
                    pid = parts[-1]
                    if pid != "0":
                        pids_to_kill.add(pid)

        for pid in pids_to_kill:
            print(f"[*] ゾンビプロセス (PID: {pid}) とその子プロセスを強制終了しています...")
            subprocess.run(["taskkill", "/F", "/T", "/PID", pid], capture_output=True)

        # OSがポートを完全に解放するまで最大5秒（0.5秒×10回）待機する
        for _ in range(10):
            if not is_port_in_use("127.0.0.1", port):
                break
            time.sleep(0.5)

    except Exception as e:
        print(f"[WARN] プロセスの終了処理中にエラーが発生しました: {e}")


def find_available_port(start_port: int, attempts: int) -> int:
    for port in range(start_port, start_port + attempts):
        if not is_port_in_use(FRONTEND_HOST, port):
            return port
    raise RuntimeError(
        "Frontend用の空きポートが見つかりません: "
        f"{start_port}-{start_port + attempts - 1}"
    )


def build_child_environment(
    additions: Optional[Mapping[str, str]] = None,
) -> dict[str, str]:
    environment = os.environ.copy()
    environment.setdefault("PYTHONUTF8", "1")
    environment.setdefault("PYTHONUNBUFFERED", "1")
    for name, value in (additions or {}).items():
        environment[str(name)] = str(value)
    return environment


def start_new_terminal(
    title: str,
    command: Sequence[str],
    cwd: Path,
    *,
    environment: Optional[Mapping[str, str]] = None,
    startup_note: Optional[str] = None,
) -> subprocess.Popen[bytes]:
    command_line = subprocess.list2cmdline([str(value) for value in command])
    child_environment = build_child_environment(environment)
    terminal_steps = [f"title {title}"]

    if startup_note:
        # Keep Unicode text out of the cmd.exe command line.
        child_environment["TO_TERMINAL_STARTUP_NOTE"] = startup_note
        print_note = subprocess.list2cmdline([
            sys.executable,
            "-c",
            "import os; print(os.environ['TO_TERMINAL_STARTUP_NOTE'], flush=True)",
        ])
        terminal_steps.append(print_note)

    terminal_steps.append(command_line)
    terminal_command = " && ".join(terminal_steps)

    print(f"[*] Launching {title}...")
    print(f"    - 実行フォルダ: {cwd}")
    print(f"    - コマンド: {command_line}")
    if environment:
        for name, value in environment.items():
            print(f"    - 環境変数: {name}={value}")
    print()

    return subprocess.Popen(
        f'cmd.exe /d /k "{terminal_command}"',
        cwd=str(cwd),
        env=child_environment,
        creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
    )


def find_frontend_directory(base_dir: Path) -> Path:
    candidates = (
        base_dir / "frontend",
        base_dir / "frontend" / "layer_one",
        base_dir / "frontend" / "webview-ui",
        base_dir / "webview-ui",
    )
    checked: list[str] = []

    for candidate in candidates:
        package_json = candidate / "package.json"
        index_html = candidate / "index.html"
        checked.append(str(candidate))
        if package_json.is_file() and index_html.is_file():
            return candidate.resolve()

    raise FileNotFoundError(
        "Viteのルートを特定できません。package.jsonとindex.htmlが同じ場所に必要です。\n"
        + "\n".join(f"    - {path}" for path in checked)
    )


def validate_frontend(frontend_dir: Path) -> list[str]:
    errors: list[str] = []
    package_path = frontend_dir / "package.json"
    index_path = frontend_dir / "index.html"

    try:
        package_data = json.loads(package_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"package.jsonを読み込めません: {exc}"]

    scripts = package_data.get("scripts", {})
    if not isinstance(scripts, dict) or not str(scripts.get("dev", "")).strip():
        errors.append('package.jsonに scripts.dev（例: "vite"）がありません。')

    dependencies = {
        **(package_data.get("dependencies", {}) or {}),
        **(package_data.get("devDependencies", {}) or {}),
    }
    for package_name in ("vite", "react", "react-dom"):
        if package_name not in dependencies:
            errors.append(f"package.jsonに{package_name}がありません。")

    try:
        index_text = index_path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        return errors + [f"index.htmlを読み込めません: {exc}"]

    normalized = index_text.replace("'", '"').lower()
    if 'id="root"' not in normalized:
        errors.append('index.htmlに <div id="root"></div> がありません。')

    entry_candidates = (
        "src/main.tsx",
        "src/main.jsx",
        "src/main.ts",
        "src/main.js",
    )
    existing_entries = [
        relative for relative in entry_candidates if (frontend_dir / relative).is_file()
    ]
    if not existing_entries:
        errors.append("Reactのエントリがありません: src/main.tsx または src/main.jsx")
    elif not any(f"/src/{Path(path).name.lower()}" in normalized for path in existing_entries):
        errors.append("index.htmlのmodule scriptが実在するmainファイルを参照していません。")

    app_candidates = (
        "src/App.tsx",
        "src/App.jsx",
        "src/app.tsx",
        "src/app.jsx",
    )
    if not any((frontend_dir / relative).is_file() for relative in app_candidates):
        errors.append("src/App.tsxまたはsrc/App.jsxがありません。")

    return errors


def probe_http(
    url: str,
    *,
    required_markers: Sequence[str] = (),
    timeout: float = 1.5,
) -> HttpProbeResult:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "To-StartApp/2.0",
            "Cache-Control": "no-cache",
        },
    )

    try:
        with opener.open(request, timeout=timeout) as response:
            status = int(response.getcode())
            content_type = str(response.headers.get("Content-Type", ""))
            body = response.read(256_000).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return HttpProbeResult(
            ready=False,
            status=exc.code,
            error=f"HTTP {exc.code}",
        )
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return HttpProbeResult(ready=False, error=str(exc))

    lowered = body.lower().replace("'", '"')
    missing_markers = [
        marker for marker in required_markers if marker.lower() not in lowered
    ]
    if status != 200:
        return HttpProbeResult(
            ready=False,
            status=status,
            content_type=content_type,
            body_preview=body[:300],
            error=f"HTTP {status}",
        )
    if missing_markers:
        return HttpProbeResult(
            ready=False,
            status=status,
            content_type=content_type,
            body_preview=body[:300],
            error=f"必要なHTML要素がありません: {missing_markers}",
        )
    return HttpProbeResult(
        ready=True,
        status=status,
        content_type=content_type,
        body_preview=body[:300],
    )


def wait_for_http(
    url: str,
    timeout_sec: int,
    *,
    required_markers: Sequence[str] = (),
) -> HttpProbeResult:
    deadline = time.monotonic() + timeout_sec
    last_result = HttpProbeResult(ready=False, error="まだ確認していません。")
    while time.monotonic() < deadline:
        last_result = probe_http(url, required_markers=required_markers)
        if last_result.ready:
            return last_result
        time.sleep(0.5)
    return last_result


def print_probe_failure(label: str, url: str, result: HttpProbeResult) -> None:
    print(f"[ERROR] {label}を確認できませんでした: {url}")
    print(f"        status={result.status} error={result.error}")
    if result.body_preview:
        compact = " ".join(result.body_preview.split())[:300]
        print(f"        response={compact}")


def open_browser_url(url: str) -> bool:
    errors: list[str] = []

    startfile = getattr(os, "startfile", None)
    if callable(startfile):
        try:
            startfile(url)
            print("[OK] 既定ブラウザをWindows経由で開きました。")
            return True
        except OSError as exc:
            errors.append(f"os.startfile: {exc}")

    try:
        if webbrowser.open_new_tab(url):
            print("[OK] 既定ブラウザをwebbrowser経由で開きました。")
            return True
        errors.append("webbrowser: ブラウザ起動要求が受理されませんでした。")
    except webbrowser.Error as exc:
        errors.append(f"webbrowser: {exc}")

    try:
        result = subprocess.run(
            ["cmd.exe", "/d", "/c", "start", "", url],
            check=False,
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode == 0:
            print("[OK] 既定ブラウザをcmd start経由で開きました。")
            return True
        errors.append(f"cmd start: returncode={result.returncode}")
    except (OSError, subprocess.SubprocessError) as exc:
        errors.append(f"cmd start: {exc}")

    try:
        subprocess.Popen(
            ["explorer.exe", url],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        print("[OK] URLをExplorer経由で開きました。")
        return True
    except OSError as exc:
        errors.append(f"explorer.exe: {exc}")

    print("[ERROR] ブラウザを自動で開けませんでした。")
    for error in errors:
        print(f"    - {error}")
    print("[ACTION] 次のURLをブラウザへ貼り付けてください。")
    print(f"         {url}")
    return False


def main() -> int:
    if os.name != "nt":
        print("[ERROR] このStartApp.pyはWindows用です。")
        return 1

    base_dir = Path(__file__).resolve().parent
    backend_dir = (base_dir / "backend").resolve()
    backend_entry = backend_dir / "api" / "ai_server.py"
    # 315行目付近
    share_entry = backend_dir / "api" / "services" / "Share" / "share_public_server.py"

    try:
        frontend_dir = find_frontend_directory(base_dir)
    except FileNotFoundError as exc:
        print(f"[ERROR] {exc}")
        return 1

    backend_base_url = f"http://{BACKEND_HOST}:{BACKEND_PORT}"
    backend_probe_url = f"{backend_base_url}/docs"
    share_base_url = f"http://{SHARE_PROBE_HOST}:{SHARE_PORT}"
    share_probe_url = f"{share_base_url}/api/share/public-keys"
    project_zip_output_root = (base_dir / "generated_zips").resolve()

    print("===")
    print("  Starting Main To Application")
    print("  Tokyo_hackson_23 plugin: disabled")
    print(f"  Backend URL: {backend_base_url}")
    print(f"  Share Server URL: http://{SHARE_HOST}:{SHARE_PORT} (local: {share_base_url})")
    print(f"  Frontend root: {frontend_dir}")
    print(f"  ZIP output: {project_zip_output_root}")
    print("===\n")

    if not backend_entry.is_file():
        print(f"[ERROR] Backend entryが見つかりません: {backend_entry}")
        return 1

    frontend_errors = validate_frontend(frontend_dir)
    if frontend_errors:
        print("[ERROR] Frontend構成に問題があります。")
        for error in frontend_errors:
            print(f"    - {error}")
        return 1

    # pnpmを優先して探索し、無ければnpmへフォールバックする
    pm_command = shutil.which("pnpm.cmd") or shutil.which("pnpm")
    is_pnpm = bool(pm_command)

    if not pm_command:
        pm_command = shutil.which("npm.cmd") or shutil.which("npm")
        if not pm_command:
            print("[ERROR] pnpm または npm が見つかりません。Node.jsをインストールしてください。")
            return 1

    pm_name = "pnpm" if is_pnpm else "npm"

    if not (frontend_dir / "node_modules").is_dir():
        print("[ERROR] frontend/node_modulesがありません。")
        print(f"        cd {frontend_dir}")
        print(f"        {pm_name} install")
        return 1

    try:
        frontend_port = find_available_port(
            PREFERRED_FRONTEND_PORT,
            FRONTEND_PORT_SEARCH_LIMIT,
        )
    except RuntimeError as exc:
        print(f"[ERROR] {exc}")
        return 1

    if frontend_port != PREFERRED_FRONTEND_PORT:
        print(
            f"[WARN] Port {PREFERRED_FRONTEND_PORT} は使用中です。"
            f"Frontendをport {frontend_port}で起動します。\n"
        )

    frontend_url = f"http://{FRONTEND_HOST}:{frontend_port}/"

    print("[*] Backend / Share Server (8766) / Frontendターミナルを先に起動します。\n")

    # 1. Backend terminal - ゾンビプロセスの自動キルを実行
    if is_port_in_use(BACKEND_HOST, BACKEND_PORT):
        print(f"[*] Port {BACKEND_PORT} が使用中です。残存プロセスのお掃除を開始します...")
        kill_process_on_port(BACKEND_PORT)

        if is_port_in_use(BACKEND_HOST, BACKEND_PORT):
            print(f"[ERROR] Port {BACKEND_PORT} の解放に失敗しました。PCを再起動してください。")
            return 1

    start_new_terminal(
        title="To Main Backend",
        command=[
            sys.executable,
            "-m",
            "uvicorn",
            "api.ai_server:app",
            "--host",
            BACKEND_HOST,
            "--port",
            str(BACKEND_PORT),
            # "--reload",
        ],
        cwd=backend_dir,
        environment={
            "TO_BACKEND_HOST": BACKEND_HOST,
            "TO_BACKEND_PORT": str(BACKEND_PORT),
            "PROJECT_ZIP_OUTPUT_ROOT": str(project_zip_output_root),
        },
    )

    # 2. Share Public Server (8766) terminal - 別ウィンドウでログ表示しつつ起動
    share_started = False
    if share_entry.is_file():
        if is_port_in_use(SHARE_PROBE_HOST, SHARE_PORT):
            print(f"[*] Port {SHARE_PORT} が使用中です。残存プロセスのお掃除を開始します...")
            kill_process_on_port(SHARE_PORT)

        if is_port_in_use(SHARE_PROBE_HOST, SHARE_PORT):
            print(f"[WARN] Port {SHARE_PORT} の解放に失敗したため、共有サーバーの起動をスキップします。\n")
        else:
            start_new_terminal(
                title="To Share Public Server (8766)",
                command=[
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "backend.api.services.Share.share_public_server:app",
                    "--host",
                    SHARE_HOST,
                    "--port",
                    str(SHARE_PORT),
                ],
                cwd=base_dir,
                startup_note=(
                    "昔は8766用のターミナルを新しく作り、次のコマンドを書き込んでいました。\n"
                    "  python -m uvicorn backend.api.share_public_server:app "
                    "--host 127.0.0.1 --port 8766\n"
                    f"今回はStartApp.pyから自動起動します（--host {SHARE_HOST} "
                    f"--port {SHARE_PORT}）。"
                ),
            )
            share_started = True
    else:
        print(f"[WARN] Share Public Serverが見つかりません（スキップ）: {share_entry}\n")

    # 3. Frontend terminal - npmとpnpmで引数の渡し方を最適化
    frontend_command = [pm_command, "run", "dev"]
    if not is_pnpm:
        frontend_command.append("--")

    frontend_command.extend([
        "--force",
        "--host",
        FRONTEND_HOST,
        "--port",
        str(frontend_port),
        "--strictPort",
    ])

    start_new_terminal(
        title="To Main Frontend",
        command=frontend_command,
        cwd=frontend_dir,
        environment={"VITE_API_BASE_URL": backend_base_url},
    )

    print("[OK] 各ターミナルの起動要求を完了しました。\n")

    # Frontend 起動待ち
    print(f"[*] FrontendのHTMLを検証しています: {frontend_url}")
    frontend_result = wait_for_http(
        frontend_url,
        FRONTEND_STARTUP_TIMEOUT_SEC,
        required_markers=('id="root"',),
    )
    if not frontend_result.ready:
        print_probe_failure("Frontend", frontend_url, frontend_result)
        print("        'To Main Frontend'ウィンドウのログを確認してください。")
        return 1

    browser_url = f"{frontend_url}?started={int(time.time())}"
    print(f"[OK] Frontend HTMLを確認しました: {frontend_url}")
    print(f"[OK] Frontend API Base URL: {backend_base_url}")
    print(f"[*] メイン画面を開きます: {browser_url}")
    browser_opened = open_browser_url(browser_url)
    if not browser_opened:
        return 1

    # Share Public Server (8766) 起動待ち
    if share_started:
        print(f"[*] Share Public Server (8766) の起動を待っています: {share_probe_url}")
        share_result = wait_for_http(
            share_probe_url,
            SHARE_STARTUP_TIMEOUT_SEC,
            required_markers=("Ed25519",),
        )
        if share_result.ready:
            print(f"[OK] Share Public Server (8766) を確認しました: {share_base_url}\n")
        else:
            print_probe_failure("Share Public Server (8766)", share_probe_url, share_result)
            print("        'To Share Public Server (8766)'ウィンドウのログを確認してください。\n")

    # Backend 起動待ち
    print(f"[*] Backendの起動を待っています: {backend_probe_url}")
    backend_result = wait_for_http(
        backend_probe_url,
        BACKEND_STARTUP_TIMEOUT_SEC,
        required_markers=("swagger",),
    )
    if not backend_result.ready:
        print_probe_failure("Backend", backend_probe_url, backend_result)
        print("        Frontendは起動済みですが、APIはまだ利用できません。")
        print("        'To Main Backend'ウィンドウの最後のエラーを確認してください。")
        return 1
    print(f"[OK] Backendを確認しました: {backend_base_url}\n")

    print("\n===")
    print("  Base Backend / Share Server (8766) / Base Frontend を起動しました。")
    print("  画面が白い場合はF12 Consoleの最初の赤いエラーを確認してください。")
    print("===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
