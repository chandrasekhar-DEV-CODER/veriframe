import re
from veriframe.state.models import ClaimNode

_NUMBER_UNIT_RE = re.compile(
    r"(?<![A-Za-z])(-?\$?\d+(?:,\d{3})*(?:\.\d+)?)\s*(%|percent|million|billion|trillion|m|b|k|gw|mw|km|miles)?",
    re.IGNORECASE,
)


def extract_numbers_and_units(text: str) -> list[tuple[float, str]]:
    results: list[tuple[float, str]] = []
    for raw_num, unit in _NUMBER_UNIT_RE.findall(text):
        cleaned = raw_num.replace("$", "").replace(",", "")
        try:
            val = float(cleaned)
        except ValueError:
            continue
        results.append((val, (unit or "").lower()))
    return results


def check_claim_metric_sanity(claim: ClaimNode) -> str | None:
    """Returns a warning string if numbers look implausible or internally inconsistent."""
    pairs = extract_numbers_and_units(claim.statement)
    for val, unit in pairs:
        if unit in {"%", "percent"} and (val < 0 or val > 1000):
            return f"Implausible percentage detected: {val}{unit}"
        if val < 0:
            return f"Unexpected negative numeric value: {val}"
    return None
