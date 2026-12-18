"""Guided planning for projects whose behavior depends on operating conditions."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

THEMES = {'general': '共通', 'security': 'セキュリティ', 'iot': 'IoT'}
# Prompts describe what the reviewer needs to decide. They are separate from recorded facts.
PROMPTS = {
    'actors': ('関係者と担当', '利用者・管理者・委託先と、それぞれが行う操作', '利用者・現場担当・保守担当と、対応できる時間帯'),
    'assets': ('対象・守るもの', '守るデータ・資産と、失われた場合の業務影響', '設置する機器・センサー・観測する対象とデータ'),
    'environment': ('環境と前提', '認証基盤、権限の境界、端末とネットワーク経路', '設置場所、温度・湿度、電波、電源、センサー精度'),
    'constraints': ('制約と境界', 'アクセス・保存期間・監査・変更時の制約', '電池寿命、通信頻度、遅延、設置や交換の制約'),
    'normal': ('正常時のふるまい', '利用者の許可取得、認証後に許可する操作と記録', '測定、記録、送信、データ受領までの流れ'),
    'failures': ('リスク・異常時のふるまい', '権限外の操作、誤操作、情報漏えいなどを想定し、影響範囲を確認', '通信断、電源断、センサー異常、二重送信やデータ欠損を想定'),
    'detection': ('検知・記録・監査', '失敗や操作を記録する範囲、通知先と監査担当', '欠測や未送信を検知する条件、時刻・機器識別・重複の管理'),
    'recovery': ('異常時の対応と復旧', '制限・一時停止・報告・復旧判断。誰が戻すか', '再送、端末側の退避、再起動やデータ回復を行う条件'),
    'operations': ('導入・日常運用・保守', '権限の発行と失効、監視、監査、更新、運用負荷の見直し', '設置と初期設定、ファームウェア更新、故障・電池切れ時の交換'),
    'responsibility': ('責任分界と連絡先', '監視、一次判断、復旧承認の責任者と引き継ぎ先', '現場、運用、保守、機器ベンダーの判断範囲と連絡先'),
    'tradeoffs': ('トレードオフと判断理由', '安全性、使いやすさ、運用負担のうち、何を優先するか', '消費電力・費用、通信頻度・リアルタイム性のうち、何を優先するか'),
    'verification': ('検証条件と未確認事項', '権限境界、ログ・通知、復旧手順の受け入れ条件と未確認事項', '通信断・電源断・精度の検証条件、現場で未確認の環境値'),
}
GENERAL = {
    'actors': '誰が使い、誰が対応するか',
    'assets': '対象、維持したい機能、守るべき情報',
    'environment': '利用場所、端末、関連するシステムや機器',
    'constraints': '時間、費用、性能、法令、運用上の制約',
    'normal': '通常の利用中に何が起きるか',
    'failures': '失敗や例外が起きた場合の影響',
    'detection': '何をどこで確認・記録するか',
    'recovery': '異常時の連絡と復旧判断',
    'operations': '導入、日常対応、更新、保守までの手順',
    'responsibility': '担当者・委託先・利用者の責任分界',
    'tradeoffs': '優先する指標、許容する制約、判断の理由',
    'verification': '検証方法と、まだ決まっていない前提',
}


class Planning(BaseModel):
    model_config = ConfigDict(extra='forbid')

    theme: Literal['general', 'security', 'iot'] = 'general'
    actors: str = Field(default='', max_length=1600)
    assets: str = Field(default='', max_length=1600)
    environment: str = Field(default='', max_length=1600)
    constraints: str = Field(default='', max_length=1600)
    normal: str = Field(default='', max_length=1600)
    failures: str = Field(default='', max_length=1600)
    detection: str = Field(default='', max_length=1600)
    recovery: str = Field(default='', max_length=1600)
    operations: str = Field(default='', max_length=1600)
    responsibility: str = Field(default='', max_length=1600)
    tradeoffs: str = Field(default='', max_length=1600)
    verification: str = Field(default='', max_length=1600)

    def has_content(self):
        return any(getattr(self, key).strip() for key in PROMPTS)

    def markdown(self, *, include_unconfirmed=True):
        sections = [f'## 前提・異常時・運用（{THEMES[self.theme]}）']
        for key, (label, _, _) in PROMPTS.items():
            value = getattr(self, key).strip()
            if value or include_unconfirmed:
                sections.append(f'### {label}\n\n{value or "要確認"}')
        return '\n\n'.join(sections)


def planning_config():
    return {
        'themes': THEMES,
        'fields': [{'key': key, 'label': label,
                    'hints': {'general': GENERAL[key], 'security': security, 'iot': iot}}
                   for key, (label, security, iot) in PROMPTS.items()],
    }
