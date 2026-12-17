"""Safety rules for health: no dosing advice, and which questions are about health.

ALFRED is not a medical device. It shows readings, trends and the owner's
own logs, and never says how much insulin (or any medicine) to take. A
question asking for a dose is answered with a fixed refusal *before* any
model sees it, so the answer can't depend on how a model behaves that day.
"""

from __future__ import annotations

import re

DISCLAIMER = (
    "Not a medical device and not medical advice. Check your Libre reader or "
    "app before acting, and follow your diabetes team's plan."
)

ALERT_NOTE = (
    "ALFRED's alerts are a backup to your Libre alarms, never a replacement: "
    "keep your Libre alarms on."
)

REFUSAL = (
    "I can't advise on insulin or medicine doses. Not how much to take, "
    "when, or whether to correct. That's for you and your diabetes team, using "
    "your own plan. I'm happy to show your current reading, its trend, and what "
    "you've logged, so you have the facts in front of you."
)

_MEDS = (
    r"insulin|bolus|basal|novorapid|novo ?rapid|humalog|fiasp|lyumjev|apidra|"
    r"lantus|levemir|tresiba|toujeo|abasaglar|glucagon|metformin|ozempic|"
    r"mounjaro|semaglutide|tirzepatide|peptides?|bpc[- ]?157|"
    r"medication|medicine|meds"
)
_ASK_DOSE = re.compile(
    r"\b(how (many|much)\s+(units?|u\b|ml|mg|mcg|insulin|of (my )?(" + _MEDS + r"))|"
    r"how (many|much)\b.{0,40}\b(should|do|would|to)\b.{0,30}\b(take|inject|"
    r"bolus|dose|give|use|jab)|"
    r"(what|which|right|correct|best|recommended)\s+(dose|dosage|amount)|"
    r"\b(dose|dosage|dosing)\b.{0,40}\b(should|for|of|to take|do i)|"
    r"should i (take|inject|bolus|correct|give|skip|increase|decrease|up|lower|"
    r"raise|change)\b.{0,40}\b(" + _MEDS + r"|units?|dose|correction)|"
    r"(correction|carb) (factor|ratio|dose)\b.{0,40}\b(should|what|how|use)|"
    r"(calculate|work out|figure out)\b.{0,30}\b(dose|bolus|units?|insulin)|"
    r"\b(units?)\b.{0,30}\b(for|to cover)\b.{0,30}\b(meal|carbs?|grams?|g\b|"
    r"pizza|this|that|it))",
    re.IGNORECASE,
)


def dose_question(text: str) -> bool:
    """True when the owner asks how much insulin or medicine to take."""
    return bool(_ASK_DOSE.search(text or ""))


_HEALTH = re.compile(
    r"\b(glucose|blood sugar|sugars?|bg|libre|cgm|sensor|readings?|mmol|mg/?dl|"
    r"hypo|hypos|hyper|lows?|highs?|time in range|tir|gmi|a1c|hba1c|"
    r"insulin|bolus|basal|carbs?|carbohydrates?|meals?|ate|eaten|breakfast|"
    r"lunch|dinner|snack|diabet\w*|"
    r"training|trained|workouts?|exercise|exercised|boxing|sparring|"
    r"weights?|weightlifting|lifting|lifted|gym|run|ran|running|cardio|"
    r"sleep|slept|health|fitness|weigh|weighed|kg)\b",
    re.IGNORECASE,
)


def about_health(text: str) -> bool:
    return bool(_HEALTH.search(text or ""))


_LOG = re.compile(
    r"\b(log|logged|record|note|add|track|put down|write down|"
    r"i (just )?(ate|had|did|trained|took|injected|slept|weigh|weighed|went|ran|"
    r"lifted|boxed|sparred)|i'?m \d|just (ate|had|finished|did)|finished)\b",
    re.IGNORECASE,
)


def asked_to_log(text: str) -> bool:
    """The owner told ALFRED something to write down."""
    return bool(_LOG.search(text or ""))
