from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass(slots=True)
class AgentRequest:
    agent_name: str
    objective: str
    context_summary: str
    crop_id: str | None = None
    job_id: str | None = None
    artifact_paths: list[str] = field(default_factory=list)
    max_output_tokens: int = 1000

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(slots=True)
class AgentResponse:
    agent_name: str
    status: str
    decision: str
    summary: str
    structured_output: dict[str, object] = field(default_factory=dict)
    model_used: str | None = None
    fallback_used: bool = False

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(slots=True)
class ReviewPacketAction:
    job_id: str
    crop_id: str
    packet_id: str
    decision: str
    reason: str
    target_element_index: int | None = None

    def as_dict(self) -> dict[str, object]:
        return asdict(self)
