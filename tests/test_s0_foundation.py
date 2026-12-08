"""S0 工程地基：配置优先级、迁移往返、网关重试与记账、PII、trace。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from jobpilot.config import Settings
from jobpilot.db.base import session_scope
from jobpilot.db.models import LlmCall
from jobpilot.domain.errors import LLMContractError
from jobpilot.domain.events import record
from jobpilot.domain.pii import PIIVault, mask_text
from jobpilot.llm.gateway import Gateway
from jobpilot.llm.prompts import Msg
from jobpilot.llm.schemas import GreetingDraft
from jobpilot.ops.observability import find_trace


class SequenceProvider:
    name = "sequence"

    def __init__(self, outputs: list[str]) -> None:
        self.outputs = outputs
        self.calls = 0
        self.messages: list[Msg] = []

    async def complete(self, model: str, messages: list[Msg], stage: str, timeout: float) -> str:
        self.messages = messages
        output = self.outputs[min(self.calls, len(self.outputs) - 1)]
        self.calls += 1
        return output


def _gateway(provider: SequenceProvider) -> Gateway:
    from jobpilot.config import LLMSettings

    return Gateway(
        settings=LLMSettings(provider="mock", backoff_base_seconds=0.0, max_retries=3),
        provider=provider,
    )


@pytest.mark.REQ_S0_02
def test_config_priority(db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    yaml_file = db / "config.yaml"
    yaml_file.write_text("db_url: sqlite:///yaml.db\nchrome:\n  port: 9333\n", encoding="utf-8")
    monkeypatch.setenv("JOBPILOT_CONFIG_FILE", str(yaml_file))
    monkeypatch.setenv("JOBPILOT_CHROME__PORT", "9444")
    monkeypatch.delenv("JOBPILOT_DB_URL", raising=False)
    settings = Settings()
    assert settings.db_url.endswith("yaml.db")
    assert settings.chrome.port == 9444
    assert Settings().llm.provider == "mock"


@pytest.mark.REQ_S0_04
def test_alembic_roundtrip(db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect

    from alembic import command

    root = Path(__file__).resolve().parent.parent
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    engine = create_engine(f"sqlite:///{db / 'test.db'}")
    assert "jobs" in inspect(engine).get_table_names()
    assert "history" in inspect(engine).get_table_names()


@pytest.mark.REQ_S0_02
@pytest.mark.REQ_S0_03
def test_gateway_retries_then_succeeds_and_accounts(db: Path) -> None:
    provider = SequenceProvider(["not-json", '{"text": 1}', '{"text": "你好"}'])
    result = _gateway(provider).complete_sync(
        tier="light",
        schema=GreetingDraft,
        messages=[Msg(role="user", content='{"data": {}}')],
        trace_id="trace-retry",
        stage="S0",
        prompt_version="greeting@v1",
    )
    assert result.value.text == "你好"
    assert provider.calls == 3
    with session_scope() as session:
        rows = session.query(LlmCall).filter(LlmCall.trace_id == "trace-retry").all()
        assert [row.status for row in rows] == ["schema_error", "schema_error", "ok"]
        assert rows[-1].prompt_version == "greeting@v1"
        assert rows[-1].cost_cny >= 0


@pytest.mark.REQ_S0_02
def test_gateway_failure_carries_raw_output(db: Path) -> None:
    provider = SequenceProvider(["bad", "still-bad", "nope", "never"])
    with pytest.raises(LLMContractError) as exc:
        _gateway(provider).complete_sync(
            tier="light",
            schema=GreetingDraft,
            messages=[Msg(role="user", content="{}")],
            trace_id="trace-fail",
            stage="S0",
            prompt_version="greeting@v1",
        )
    assert exc.value.raw_output
    assert exc.value.trace_id == "trace-fail"
    with session_scope() as session:
        assert session.query(LlmCall).filter(LlmCall.trace_id == "trace-fail").count() == 4


@pytest.mark.REQ_S0_05
def test_pii_masked_before_model_and_logs(db: Path) -> None:
    provider = SequenceProvider(['{"text": "ok"}'])
    gateway = _gateway(provider)
    gateway.complete_sync(
        tier="light",
        schema=GreetingDraft,
        messages=[Msg(role="user", content='{"data": {"phone": "13800001111", "email": "a@b.com"}}')],
        trace_id="trace-pii",
        stage="S0",
        prompt_version="greeting@v1",
    )
    sent = provider.messages[0].content
    assert "13800001111" not in sent
    assert "a@b.com" not in sent
    assert "PHONE" in sent
    vault = PIIVault()
    masked = vault.mask("联系 13800001111 / a@b.com")
    assert "13800001111" not in masked
    assert "13800001111" in vault.reveal(masked)
    assert "13800001111" not in mask_text("联系 13800001111")


@pytest.mark.REQ_S0_06
def test_trace_id_links_history_and_llm_calls(db: Path) -> None:
    provider = SequenceProvider(['{"text": "ok"}'])
    _gateway(provider).complete_sync(
        tier="light",
        schema=GreetingDraft,
        messages=[Msg(role="user", content="{}")],
        trace_id="trace-chain",
        stage="S0",
        prompt_version="greeting@v1",
    )
    record("job-1", "demo_event", {"phone": "13800001111"}, "trace-chain")
    chain = find_trace("trace-chain")
    assert chain["events"][0]["action"] == "demo_event"
    assert chain["llm_calls"][0]["stage"] == "S0"
    assert "13800001111" not in json.dumps(chain, ensure_ascii=False)


@pytest.mark.REQ_S0_07
def test_no_dead_state_fields() -> None:
    from jobpilot.ops.dead_fields import dead_fields

    assert dead_fields() == []
