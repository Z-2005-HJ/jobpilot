"""多选择器定位打分 + 坐标兜底（L15）。"""

from __future__ import annotations

from jobpilot.browser.cdp import Located, Selector


def score_selector(selector: Selector, html: str) -> float:
    score = selector.score
    if selector.css and selector.css.split(".")[-1].split("#")[-1] in html:
        score += 40
    if selector.text and selector.text in html:
        score += 30
    return score


def locate(candidates: list[Selector], html: str, coordinate: tuple[int, int] | None = None) -> Located:
    if not candidates:
        return Located(found=False, reason="no_candidates")
    scored = [(score_selector(candidate, html), candidate) for candidate in candidates]
    best_score, best = max(scored, key=lambda item: item[0])
    if best_score > 0:
        label = best.css or best.text
        return Located(found=True, selector=label, method="selector", score=best_score)
    if coordinate is not None:
        return Located(
            found=True,
            method="coordinate",
            coordinate=coordinate,
            reason="all_selectors_missed",
        )
    return Located(found=False, reason="unknown_structure")
