from __future__ import annotations

from dataclasses import asdict, dataclass, field

from app.config import Settings


@dataclass(slots=True)
class BudgetState:
    total_calls: int = 0
    calls_by_agent: dict[str, int] = field(default_factory=dict)
    calls_by_crop: dict[str, int] = field(default_factory=dict)
    calls_by_page: dict[str, int] = field(default_factory=dict)
    downgrade_events: list[dict[str, object]] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


class TokenBudgetManager:
    def __init__(self, settings: Settings, state: BudgetState | None = None) -> None:
        self._settings = settings
        self.state = state or BudgetState()

    def allow_call(
        self,
        *,
        agent_name: str,
        crop_id: str | None = None,
        page_key: str | None = None,
    ) -> tuple[bool, str]:
        if self.state.total_calls >= self._settings.max_llm_calls_per_job:
            return self._reject(agent_name=agent_name, reason="job_budget_exhausted", crop_id=crop_id, page_key=page_key)
        if crop_id and self.state.calls_by_crop.get(crop_id, 0) >= self._settings.max_llm_calls_per_crop:
            return self._reject(agent_name=agent_name, reason="crop_budget_exhausted", crop_id=crop_id, page_key=page_key)
        if page_key and self.state.calls_by_page.get(page_key, 0) >= self._settings.max_review_calls_per_page:
            return self._reject(agent_name=agent_name, reason="page_budget_exhausted", crop_id=crop_id, page_key=page_key)
        return True, "ok"

    def record_call(self, *, agent_name: str, crop_id: str | None = None, page_key: str | None = None) -> None:
        """Record one real LLM provider attempt.

        This is intentionally called before the provider request completes so
        failed remote attempts still consume budget under free-tier limits.
        """
        self.state.total_calls += 1
        self.state.calls_by_agent[agent_name] = self.state.calls_by_agent.get(agent_name, 0) + 1
        if crop_id:
            self.state.calls_by_crop[crop_id] = self.state.calls_by_crop.get(crop_id, 0) + 1
        if page_key:
            self.state.calls_by_page[page_key] = self.state.calls_by_page.get(page_key, 0) + 1

    def truncate_text(self, text: str, *, max_chars: int) -> str:
        if len(text) <= max_chars:
            return text
        return text[: max(0, max_chars - 20)].rstrip() + "\n...[truncated]"

    def record_downgrade(
        self,
        *,
        agent_name: str,
        reason: str,
        crop_id: str | None = None,
        page_key: str | None = None,
    ) -> None:
        self.state.downgrade_events.append(
            {
                "agent_name": agent_name,
                "reason": reason,
                "crop_id": crop_id,
                "page_key": page_key,
            }
        )

    def _reject(self, *, agent_name: str, reason: str, crop_id: str | None, page_key: str | None) -> tuple[bool, str]:
        self.record_downgrade(agent_name=agent_name, reason=reason, crop_id=crop_id, page_key=page_key)
        return False, reason
