#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
backend/api/services/handlers/ChatHandler/lab_simulator.py
仮想Ubuntuラボ・ステートフルシミュレーター（tools/lab_terminal_simulator.py のフォールバック兼標準実装）
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class VirtualLabState:
    role: str = "user"
    current_step: int = 1
    installed_packages: List[str] = field(default_factory=list)
    network_mode: str = "NAT"
    static_ip: Optional[str] = None

    @property
    def prompt_symbol(self) -> str:
        return "#" if self.role == "root" else "$"

    @property
    def prompt_prefix(self) -> str:
        user_name = "root" if self.role == "root" else "analyst"
        return f"{user_name}@ubuntu-lab:~{self.prompt_symbol}"


class LabTerminalSimulator:
    """ホストOSに触れずにUbuntu解析環境構築コマンドを疑似体験するシミュレーター"""

    DEFAULT_STEPS: List[Dict[str, Any]] = [
        {
            "step": 1,
            "trigger_command": "sudo apt update",
            "required_role": "user",
            "mock_output": "Hit:1 http://archive.ubuntu.com/ubuntu bionic InRelease\nReading package lists... Done",
            "explanation": "パッケージリストを最新状態に更新しました。",
            "to_model_note": "まずは目録を最新にするんですね！基本の第一歩、覚えました📝",
        },
        {
            "step": 2,
            "trigger_command": "sudo apt install python-pip",
            "required_role": "user",
            "mock_output": "Setting up python-pip (9.0.1-2) ...",
            "explanation": "Pythonパッケージ管理ツール（pip）を導入しました。",
            "to_model_note": "これでPython用の解析パーツを集められますね✨",
        },
        {
            "step": 3,
            "trigger_command": "sudo python -m pip install --upgrade pip",
            "aliases": ["sudo python-m pip install --upgrade pip"],
            "required_role": "user",
            "mock_output": "Successfully installed pip-20.3.4",
            "explanation": "pip自体を最新バージョンへ引き上げました。",
            "to_model_note": "道具箱そのものも最新版にしておくのがコツですね！",
        },
        {
            "step": 4,
            "trigger_command": "sudo python -m pip install pefile",
            "aliases": ["sudo apt install yara", "sudo apt install wireshark", "sudo apt install upx"],
            "required_role": "user",
            "mock_output": "Successfully installed analysis packages (pefile, yara, wireshark, upx)",
            "explanation": "PE構造解析（pefile）や通信監視ツール群を導入しました。",
            "to_model_note": "MZヘッダや通信を調べる道具が揃いました！",
        },
        {
            "step": 5,
            "trigger_command": "sudo su",
            "required_role": "user",
            "next_role": "root",
            "mock_output": "root@ubuntu-lab:/home/analyst#",
            "explanation": "一般ユーザー（$）から root（#）へ権限を切り替えました。",
            "to_model_note": "プロンプトが『#』に変わりました！慎重にいきます！",
        },
        {
            "step": 6,
            "trigger_command": "apt install inetsim",
            "aliases": ["inetsim.list", "apt-key add", "apt update"],
            "required_role": "root",
            "mock_output": "Setting up inetsim (1.3.2) ...",
            "explanation": "ダミーインターネット局『INetSim』の導入が完了しました。",
            "to_model_note": "ダミー局が完成しました！あとは通信の隔離ですね！",
        },
        {
            "step": 7,
            "trigger_command": "set-network host-only",
            "aliases": ["host-only", "ホストオンリー", "sudo gedit /etc/network/interfaces"],
            "required_role": "any",
            "mock_output": "[VM Settings Updated] Network -> Host-Only (192.168.1.100)",
            "explanation": "ネットワークをHost-Onlyに隔離し、固定IP（192.168.1.100）を設定しました。",
            "to_model_note": "🎉 安全な隔離ラボ環境が完成しました🛡️",
        },
    ]

    def __init__(self) -> None:
        self.state = VirtualLabState()

    def execute_mock_command(
        self, raw_input: str, simulation_data: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        cleaned_cmd = raw_input.strip().lstrip("$#").strip()
        steps = (
            simulation_data.get("simulation_steps")
            if isinstance(simulation_data, dict) and simulation_data.get("simulation_steps")
            else self.DEFAULT_STEPS
        ) or self.DEFAULT_STEPS

        if cleaned_cmd.lower() in ("reset-lab", "ラボ初期化"):
            self.state = VirtualLabState()
            return {
                "matched": True,
                "command": cleaned_cmd,
                "prompt": self.state.prompt_prefix,
                "terminal_output": "Virtual Ubuntu Lab reset to Step 1.",
                "explanation": "ラボの状態を初期状態にリセットしました。",
                "to_model_note": "まっさらな状態に戻しました✨",
                "state": self._export_state(),
            }

        if cleaned_cmd.lower() == "exit" and self.state.role == "root":
            self.state.role = "user"
            return {
                "matched": True,
                "command": cleaned_cmd,
                "prompt": self.state.prompt_prefix,
                "terminal_output": "exit\nanalyst@ubuntu-lab:~$",
                "explanation": "rootモードを終了し、通常ユーザー（$）に戻りました。",
                "to_model_note": "特権作業が終わったらすぐ『$』に戻るのが鉄則ですね！",
                "state": self._export_state(),
            }

        for step_info in steps:
            if self._is_command_match(cleaned_cmd, step_info):
                return self._process_step(cleaned_cmd, step_info)

        return {
            "matched": False,
            "command": cleaned_cmd,
            "prompt": self.state.prompt_prefix,
            "terminal_output": f"mock-bash: '{cleaned_cmd}' は現在の学習ステップ外のコマンドです。",
            "explanation": "まずは `sudo apt update` や `sudo su` などを試してみてください。",
            "to_model_note": "学習ステップにあるコマンドから順番に試してみましょう！",
            "state": self._export_state(),
        }

    def _is_command_match(self, user_cmd: str, step_info: Dict[str, Any]) -> bool:
        norm_user = " ".join(user_cmd.lower().split()).replace("python-m", "python -m")
        candidates = [step_info.get("trigger_command", "")] + list(step_info.get("aliases", []))
        for target in candidates:
            norm_target = " ".join(str(target).lower().split())
            if norm_target and (norm_user == norm_target or norm_target in norm_user):
                return True
        return False

    def _process_step(self, cmd: str, step_info: Dict[str, Any]) -> Dict[str, Any]:
        req_role = step_info.get("required_role", "user")
        if req_role == "root" and self.state.role != "root" and not cmd.lower().startswith("sudo"):
            return {
                "matched": True,
                "command": cmd,
                "prompt": self.state.prompt_prefix,
                "terminal_output": "E: Could not open lock file - open (13: Permission denied)",
                "explanation": "root権限が必要です。先に `sudo su` で切り替えてください。",
                "to_model_note": "権限エラーが出ました！先に `sudo su` で『#』に変身しましょう！",
                "state": self._export_state(),
            }

        prompt_before = self.state.prompt_prefix
        if "next_role" in step_info:
            self.state.role = step_info["next_role"]
        if "install" in cmd:
            tokens = [t for t in cmd.split() if not t.startswith("-")]
            if tokens and tokens[-1] not in self.state.installed_packages:
                self.state.installed_packages.append(tokens[-1])
        if "host-only" in cmd.lower():
            self.state.network_mode = "Host-Only"
            self.state.static_ip = "192.168.1.100"

        self.state.current_step = max(self.state.current_step, int(step_info.get("step", 1)) + 1)
        return {
            "matched": True,
            "command": cmd,
            "prompt": prompt_before,
            "terminal_output": step_info.get("mock_output", "Done."),
            "explanation": step_info.get("explanation", ""),
            "to_model_note": step_info.get("to_model_note", ""),
            "state": self._export_state(),
        }

    def _export_state(self) -> Dict[str, Any]:
        return {
            "role": self.state.role,
            "prompt": self.state.prompt_prefix,
            "current_step": self.state.current_step,
            "installed_packages": list(self.state.installed_packages),
            "network_mode": self.state.network_mode,
            "static_ip": self.state.static_ip,
        }