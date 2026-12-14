"""The content check over one document's text (ADR 0021): window by window, stopping at the first
flag. A failure to check counts as flagged (fail closed). Used by ingestion and by the content-check
eval (spec 018), so both measure the same thing."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.config import settings
from app.llm.moderation import ModerationError, ModerationResult, Moderator, review_windows


@dataclass(frozen=True)
class ReviewOutcome:
    flagged: bool
    categories: list[str]
    reason: str | None
    model: str
    windows: int
    checked: int
    unavailable: bool = False  # the check couldn't run; flagged is then True
    error: str | None = None  # why, when unavailable (for logs only)

    def as_dict(self) -> dict[str, object]:
        """The shape stored on the document (`review` column) and used by `_hold`."""
        out: dict[str, object] = {"flagged": self.flagged}
        if self.unavailable:
            out["unavailable"] = True
        out.update(
            categories=self.categories,
            reason=self.reason,
            model=self.model,
            windows=self.windows,
            checked=self.checked,
        )
        return out


UsageCallback = Callable[[ModerationResult], Awaitable[None]]


async def review_sections(
    moderator: Moderator, sections: list[str], on_usage: UsageCallback | None = None
) -> ReviewOutcome:
    """Check `sections` (the document's chunk texts) in windows of `MODERATION_WINDOW_CHARS`, at
    most `MODERATION_MAX_WINDOWS`. `on_usage` gets each completed check, for token accounting."""
    windows = review_windows(
        sections, settings.MODERATION_WINDOW_CHARS, settings.MODERATION_MAX_WINDOWS
    )
    checked = 0
    for window in windows:
        try:
            result = await moderator.check(window)
        except ModerationError as exc:
            return ReviewOutcome(
                flagged=True,
                categories=[],
                reason="Automatic check unavailable",
                model=moderator.model,
                windows=len(windows),
                checked=checked,
                unavailable=True,
                error=str(exc)[:200],
            )
        checked += 1
        if on_usage is not None:
            await on_usage(result)
        if result.flagged:
            return ReviewOutcome(
                flagged=True,
                categories=result.categories,
                reason=result.reason or "Flagged by the automatic check.",
                model=result.model,
                windows=len(windows),
                checked=checked,
            )
    return ReviewOutcome(
        flagged=False,
        categories=[],
        reason=None,
        model=moderator.model,
        windows=len(windows),
        checked=checked,
    )
