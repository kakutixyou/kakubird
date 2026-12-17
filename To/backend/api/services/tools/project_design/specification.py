"""Saved hardware topology and source observations for the proposal workspace."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Layer = Literal['application', 'domain', 'infrastructure', 'unassigned']
Role = Literal['boundary', 'entity', 'control', 'unassigned']

LAYER_NAMES = {
    'application': 'アプリケーション',
    'domain': 'ドメイン',
    'infrastructure': 'インフラ',
    'unassigned': '未分類',
}
ROLE_NAMES = {
    'boundary': 'バウンダリ', 'entity': 'エンティティ',
    'control': 'コントロール', 'unassigned': '未分類',
}
HARDWARE_NAMES = {
    'client': '端末', 'server': 'サーバー', 'network': 'ネットワーク機器',
    'storage': 'ストレージ', 'controller': '制御装置',
    'sensor': 'センサー', 'actuator': 'アクチュエーター', 'other': 'その他',
}


class DesignModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Device(DesignModel):
    id: str = Field(pattern=r'^hw_[A-Za-z0-9_]{1,48}$')
    name: str = Field(min_length=1, max_length=100)
    kind: Literal['client', 'server', 'network', 'storage', 'controller', 'sensor', 'actuator', 'other']
    location: str = Field(default='', max_length=100)
    workload: str = Field(default='', max_length=200)
    requirements: str = Field(default='', max_length=600)


class Connection(DesignModel):
    source: str
    target: str
    interface: str = Field(min_length=1, max_length=100)
    bidirectional: bool = False


class Hardware(DesignModel):
    devices: list[Device] = Field(default_factory=list, max_length=24)
    connections: list[Connection] = Field(default_factory=list, max_length=60)

    @model_validator(mode='after')
    def verify_topology(self):
        ids = {device.id for device in self.devices}
        if len(ids) != len(self.devices):
            raise ValueError('機器IDが重複しています')
        links = set()
        for link in self.connections:
            if link.source not in ids or link.target not in ids or link.source == link.target:
                raise ValueError('ハードウェアの接続先を確認してください')
            pair = tuple(sorted((link.source, link.target))) if link.bidirectional else (link.source, link.target)
            key = (pair, link.interface.strip(), link.bidirectional)
            if not key[1] or key in links:
                raise ValueError('接続方式の空欄または重複があります')
            links.add(key)
        return self


class SourceFinding(DesignModel):
    kind: Literal['class', 'interface', 'struct', 'enum', 'trait', 'function', 'route']
    name: str = Field(min_length=1, max_length=150)
    line: int = Field(ge=1)
    signature: str = Field(default='', max_length=160)
    layer: Layer = 'unassigned'
    role: Role = 'unassigned'
    reason: str = Field(default='', max_length=140)
    references: list[str] = Field(default_factory=list, max_length=12)
    members: list[str] = Field(default_factory=list, max_length=16)


class SourceFile(DesignModel):
    path: str = Field(min_length=1, max_length=180)
    language: Literal['Python', 'Rust', 'Kotlin']
    imports: list[str] = Field(default_factory=list, max_length=30)
    findings: list[SourceFinding] = Field(default_factory=list, max_length=40)
    diagnostics: list[str] = Field(default_factory=list, max_length=6)


class TimingPoint(DesignModel):
    time_ms: int = Field(ge=0, le=86_400_000)
    value: str = Field(min_length=1, max_length=40)


class TimingSignal(DesignModel):
    name: str = Field(min_length=1, max_length=70)
    points: list[TimingPoint] = Field(default_factory=list, max_length=24)

    @model_validator(mode='after')
    def verify_order(self):
        times = [point.time_ms for point in self.points]
        if times and (times[0] != 0 or times != sorted(set(times))):
            raise ValueError('信号の時刻は 0 ms から始め、重複せず昇順で指定してください')
        if any(not point.value.strip() for point in self.points):
            raise ValueError('信号の値を入力してください')
        return self
