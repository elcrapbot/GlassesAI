from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.config import Settings
from app.logging_utils import JsonLogger
from app.persistence import Persistence
from app.utils.text import overlap_score


@dataclass(slots=True)
class InteractiveElement:
    index: int
    text: str
    role: str
    tag: str
    action: str
    selector_hint: str
    x: float
    y: float
    width: float
    height: float

    def as_dict(self) -> dict[str, object]:
        return {
            "index": self.index,
            "text": self.text,
            "role": self.role,
            "tag": self.tag,
            "action": self.action,
            "selector_hint": self.selector_hint,
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
        }


@dataclass(slots=True)
class PageAssessment:
    status: str
    reason: str
    title: str | None
    url: str
    interactive_elements: list[InteractiveElement] = field(default_factory=list)


class SearchResultReranker:
    def rerank(self, *, query: str, urls: list[str], site_hints: tuple[str, ...], limit: int) -> list[str]:
        ranked = sorted(urls, key=lambda item: self._score_url(query=query, url=item, site_hints=site_hints), reverse=True)
        deduped: list[str] = []
        seen: set[str] = set()
        for url in ranked:
            key = url.strip().lower()
            if key in seen:
                continue
            seen.add(key)
            deduped.append(url)
            if len(deduped) >= limit:
                break
        return deduped

    def _score_url(self, *, query: str, url: str, site_hints: tuple[str, ...]) -> float:
        lowered_url = url.lower()
        score = overlap_score(query, lowered_url) * 0.5
        for hint in site_hints:
            if hint in lowered_url:
                score += 0.4
        if "/dp/" in lowered_url or "/item" in lowered_url or "/product/" in lowered_url:
            score += 0.2
        return score


class NavigationGatekeeper:
    def __init__(self, settings: Settings, logger: JsonLogger | None = None) -> None:
        self._settings = settings
        self._logger = logger

    async def assess_page(self, page: Any) -> PageAssessment:
        title = await page.title()
        interactive = await collect_interactive_elements(page, limit=self._settings.interactive_elements_limit)
        url = page.url
        body_text = await _body_text(page)
        status, reason = classify_page_state(title=title, url=url, interactive_count=len(interactive), body_text=body_text)
        if self._logger is not None:
            self._logger.log("gatekeeper_assessment", status=status, reason=reason, url=url, title=title or "", interactive_count=len(interactive))
        return PageAssessment(status=status, reason=reason, title=title, url=url, interactive_elements=interactive)


class DeadEndNavigator:
    def __init__(self, settings: Settings, persistence: Persistence, logger: JsonLogger | None = None) -> None:
        self._settings = settings
        self._persistence = persistence
        self._logger = logger

    async def recover(
        self,
        *,
        page: Any,
        crop_id: str,
        engine: str,
        assessment: PageAssessment,
        attempt: int,
    ) -> bool:
        if attempt >= self._settings.backtrack_limit:
            return False
        await self._save_navigation_snapshot(page=page, crop_id=crop_id, engine=engine, suffix=f"dead_end_{attempt}", assessment=assessment)
        try:
            await page.go_back(wait_until="domcontentloaded")
            if self._logger is not None:
                self._logger.log("dead_end_backtrack", crop_id=crop_id, engine=engine, attempt=attempt + 1, reason=assessment.reason)
            return True
        except Exception:
            return False

    async def _save_navigation_snapshot(
        self,
        *,
        page: Any,
        crop_id: str,
        engine: str,
        suffix: str,
        assessment: PageAssessment,
    ) -> None:
        artifact_dir = self._persistence.artifacts_dir / crop_id / engine / "navigation"
        artifact_dir.mkdir(parents=True, exist_ok=True)
        screenshot = artifact_dir / f"{suffix}.png"
        mapping = artifact_dir / f"{suffix}.elements.json"
        await page.screenshot(path=str(screenshot), full_page=True)
        mapping.write_text(
            json.dumps(
                {
                    "status": assessment.status,
                    "reason": assessment.reason,
                    "title": assessment.title,
                    "url": assessment.url,
                    "interactive_elements": [item.as_dict() for item in assessment.interactive_elements],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        self._persistence.save_artifact(
            job_id=self._persistence.job_dir.name,
            crop_id=crop_id,
            engine=engine,
            kind="navigation_snapshot",
            path=mapping,
            payload={"status": assessment.status, "reason": assessment.reason},
        )


class SelfReflectionPlanner:
    def reflect(self, *, query: str, page_assessment: PageAssessment) -> dict[str, object]:
        hints: list[str] = []
        suggested_action = "continue"
        if page_assessment.status == "blocked":
            hints.append("authorization_or_bot_gate_detected")
            suggested_action = "backtrack"
        elif page_assessment.status == "dead_end":
            hints.append("page_not_useful")
            suggested_action = "backtrack"
        elif len(page_assessment.interactive_elements) > 0:
            best = self.select_best_action(query=query, elements=page_assessment.interactive_elements)
            if best is not None:
                hints.append(f"candidate_action:{best.index}:{best.text}")
                suggested_action = "click"
        return {"suggested_action": suggested_action, "hints": hints}

    def select_best_action(self, *, query: str, elements: list[InteractiveElement]) -> InteractiveElement | None:
        best: InteractiveElement | None = None
        best_score = 0.0
        for element in elements:
            score = overlap_score(query, element.text) + overlap_score(query, element.selector_hint)
            if element.action == "click":
                score += 0.1
            if score > best_score:
                best = element
                best_score = score
        return best if best_score > 0.05 else None


async def collect_interactive_elements(page: Any, *, limit: int) -> list[InteractiveElement]:
    payload = await page.evaluate(
        """(limit) => {
            const nodes = Array.from(document.querySelectorAll('a, button, input, [role="button"], [onclick]'));
            return nodes.slice(0, limit).map((node, index) => {
                const rect = node.getBoundingClientRect();
                const text = (node.innerText || node.textContent || node.value || '').trim().slice(0, 120);
                const role = node.getAttribute('role') || '';
                const tag = node.tagName.toLowerCase();
                const action = tag === 'a' || role === 'button' || tag === 'button' ? 'click' : 'type';
                const selectorHint = [
                    node.id ? `#${node.id}` : '',
                    node.getAttribute('name') ? `[name="${node.getAttribute('name')}"]` : '',
                    node.getAttribute('aria-label') || '',
                ].filter(Boolean).join(' ');
                return {
                    index,
                    text,
                    role,
                    tag,
                    action,
                    selector_hint: selectorHint,
                    x: rect.x,
                    y: rect.y,
                    width: rect.width,
                    height: rect.height,
                };
            });
        }""",
        limit,
    )
    items: list[InteractiveElement] = []
    for raw in payload:
        items.append(
            InteractiveElement(
                index=int(raw.get("index", 0)),
                text=str(raw.get("text", "")),
                role=str(raw.get("role", "")),
                tag=str(raw.get("tag", "")),
                action=str(raw.get("action", "click")),
                selector_hint=str(raw.get("selector_hint", "")),
                x=float(raw.get("x", 0.0)),
                y=float(raw.get("y", 0.0)),
                width=float(raw.get("width", 0.0)),
                height=float(raw.get("height", 0.0)),
            )
        )
    return items


def classify_page_state(*, title: str | None, url: str, interactive_count: int, body_text: str) -> tuple[str, str]:
    lowered_title = (title or "").lower()
    lowered_url = url.lower()
    lowered_body = body_text.lower()
    blocked_tokens = ("sign in", "verify", "robot check", "captcha", "access denied", "are you a human")
    error_tokens = ("oops", "error", "not found", "page not found", "unavailable")
    empty_tokens = ("no results", "0 results", "nothing found")
    if any(token in lowered_title or token in lowered_body for token in blocked_tokens):
        return "blocked", "authorization_or_bot_gate"
    if "sorry" in lowered_url and "captcha" in lowered_url:
        return "blocked", "authorization_or_bot_gate"
    if interactive_count == 0 and not lowered_title and not lowered_body.strip():
        return "dead_end", "empty_page"
    if interactive_count <= 1 and any(token in lowered_title or token in lowered_body for token in error_tokens):
        return "dead_end", "error_page"
    if interactive_count <= 1 and any(token in lowered_title or token in lowered_body for token in empty_tokens):
        return "dead_end", "no_results_page"
    return "ready", "page_ready"


async def save_ui_map(*, page: Any, persistence: Persistence, crop_id: str, engine: str, name: str, limit: int) -> Path:
    assessment = PageAssessment(
        status="captured",
        reason="ui_map",
        title=await page.title(),
        url=page.url,
        interactive_elements=await collect_interactive_elements(page, limit=limit),
    )
    artifact_dir = persistence.artifacts_dir / crop_id / engine / "ui_map"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    screenshot = artifact_dir / f"{name}.png"
    mapping = artifact_dir / f"{name}.json"
    await page.screenshot(path=str(screenshot), full_page=True)
    mapping.write_text(
        json.dumps(
            {
                "status": assessment.status,
                "reason": assessment.reason,
                "title": assessment.title,
                "url": assessment.url,
                "interactive_elements": [item.as_dict() for item in assessment.interactive_elements],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    persistence.save_artifact(
        job_id=persistence.job_dir.name,
        crop_id=crop_id,
        engine=engine,
        kind="ui_map",
        path=mapping,
        payload={"title": assessment.title, "url": assessment.url, "status": assessment.status, "reason": assessment.reason},
    )
    return mapping


async def _body_text(page: Any) -> str:
    try:
        value = await page.evaluate(
            """() => {
                const body = document.body;
                return body ? (body.innerText || '').slice(0, 2000) : '';
            }"""
        )
    except Exception:
        return ""
    return str(value or "")
