from api.services.handlers.ChatHandler.workplace_commands import (
    WORKPLACE_COMMANDS,
    build_workplace_command_prompt,
    resolve_workplace_command,
)


def test_workplace_command_aliases_are_explicit_and_unique():
    aliases = [
        alias
        for command in WORKPLACE_COMMANDS
        for alias in command.aliases
    ]

    assert len(aliases) == 6
    assert len({alias.casefold() for alias in aliases}) == len(aliases)
    assert resolve_workplace_command("議事録にして") is None
    assert resolve_workplace_command("/unknown 内容") is None


def test_minutes_command_preserves_input_and_missing_facts_policy():
    resolved = resolve_workplace_command("/議事録 昨日の会議。担当者は未定。")

    assert resolved is not None
    command, user_input = resolved
    assert command.name == "minutes"
    assert user_input == "昨日の会議。担当者は未定。"

    prompt = build_workplace_command_prompt(command, user_input)
    assert "## 決定事項" in prompt
    assert "## 未決事項" in prompt
    assert "未確認" in prompt
    assert "昨日の会議。担当者は未定。" in prompt


def test_task_command_keeps_negation_and_does_not_execute_work():
    command, user_input = resolve_workplace_command(
        "/タスク化 テスト以外のファイルを一覧にして"
    )

    prompt = build_workplace_command_prompt(command, user_input)
    assert "否定や除外条件を保持" in prompt
    assert "実際にファイルを変更したりコマンドを実行したりせず" in prompt
    assert "テスト以外のファイルを一覧にして" in prompt


def test_reply_command_accepts_english_alias_and_avoids_invented_promises():
    command, user_input = resolve_workplace_command(
        "/REPLY 納期を2日延ばしたい。丁寧に。"
    )

    assert command.name == "reply"
    prompt = build_workplace_command_prompt(command, user_input)
    assert "約束、日付、事実は追加しない" in prompt
    assert "納期を2日延ばしたい。丁寧に。" in prompt


def test_empty_input_requests_use_of_available_context():
    command, user_input = resolve_workplace_command("/議事録")

    prompt = build_workplace_command_prompt(command, user_input)
    assert "利用可能な会話履歴があれば、それを対象にしてください。" in prompt

