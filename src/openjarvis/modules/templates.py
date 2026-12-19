"""Business workspace templates (Phase H, ADR 0021).

A template is only a starting point: which modules to switch on and the
standing instructions each workforce agent starts with. Everything can be
changed afterwards on the Modules and Workforce pages. Nothing is connected
and no key is asked for by choosing a template.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from openjarvis.modules.registry import module_info


@dataclass(frozen=True)
class Template:
    id: str
    name: str
    summary: str
    modules: tuple[str, ...]
    notes: dict[str, str] = field(default_factory=dict)  # agent -> instructions

    def record(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "summary": self.summary,
            "modules": list(self.modules),
            "notes": dict(self.notes),
        }


TEMPLATES: tuple[Template, ...] = (
    Template(
        "general",
        "Start empty",
        "No modules on. Switch on what you need on the Modules page.",
        (),
    ),
    Template(
        "ecommerce",
        "Online store",
        "Shopify, customer and supplier email, supplier chats and content.",
        ("store", "email", "whatsapp", "content"),
        {
            "store": "Lead with orders that are late to ship, then low stock.",
            "email": "Answer where-is-my-order questions from the order's "
            "tracking; flag refund requests for me.",
        },
    ),
    Template(
        "containers",
        "Container sales and hire",
        "Your business system (deliveries, yard stock, money owed, inquiries), "
        "email and supplier chats.",
        ("ops", "email", "whatsapp"),
        {
            "ops": "Lead with today's deliveries and anything late, then overdue "
            "invoices and new inquiries. Give stock by size and condition.",
            "email": "Sort quote requests and delivery questions first.",
        },
    ),
    Template(
        "finance",
        "Online finance business",
        "Email, chats and content for a finance business. Investing research "
        "stays in your Personal workspace.",
        ("email", "whatsapp", "content"),
        {
            "content": "Education only: no promises of returns and no "
            "buy, sell or hold calls. Mark anything that could read as advice.",
            "email": "Flag anything that asks for account access or payment details.",
        },
    ),
    Template(
        "education",
        "Education and courses",
        "Student and partner email, chats and content planning.",
        ("email", "whatsapp", "content"),
        {
            "content": "Plan lessons and short clips; keep the calendar weekly.",
            "email": "Student questions first, then partners.",
        },
    ),
    Template(
        "peptides",
        "Research peptides",
        "Shop, email, supplier chats and content, with the rules check and a "
        "named reviewer for every post.",
        ("store", "email", "whatsapp", "content"),
        {
            "content": "Regulated: research use only. Never claim effects in "
            "people, never give dosing, and every script needs the rules check "
            "and a named reviewer before it's approved.",
            "email": "Never advise on use or dosing; reply that products are "
            "for research only and flag the message for me.",
            "whatsapp": "Compare supplier quotes with the certificate of "
            "analysis each one offers.",
        },
    ),
)

BY_ID = {t.id: t for t in TEMPLATES}


def apply(rt, template_id: str) -> dict:
    """Switch on the template's modules and set its agents' instructions.

    Instructions the owner already wrote are kept.
    """
    t = BY_ID.get(template_id)
    if t is None:
        raise ValueError("Pick one of the listed templates.")
    on = []
    for m in t.modules:
        info = module_info(m)
        if info and info.available and info.fits(rt.kind):
            rt.modules.update(m, enabled=True)
            on.append(m)
    wf = getattr(rt, "workforce", None)
    if wf is not None:
        for agent, note in t.notes.items():
            if not wf.profile(agent)["note"]:
                wf.update(agent, note=note)
    return {"template": t.id, "modules_on": on}
