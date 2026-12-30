"""Versioned policy values. Campaign overrides can change presentation only."""

from typing import TypedDict, Literal
import re
from .core import require


class BrandDraft(TypedDict):
    streams: list[str]
    logos: dict[Literal["light", "dark", "icon"], str]
    provisional: bool


class Presentation(TypedDict, total=False):
    background: str
    footer: str


def resolve(tenant, brand: BrandDraft, campaign: Presentation):
    require(
        set(campaign) <= {"background", "footer"}, "Only presentation overrides allowed"
    )
    if "background" in campaign:
        require(bool(re.fullmatch("#[a-fA-F0-9]{6}", campaign["background"])))
    if "footer" in campaign:
        require(0 < len(campaign["footer"]) <= 50 and campaign["footer"].isprintable())
    return {
        "platform": {"publication": False, "rightsRequired": True, "humanReview": True},
        "tenant": {
            "private": tenant["private"],
            "separateReviewer": tenant["private"] or tenant["dual"],
        },
        "brand": {
            "provisional": brand.get("provisional", True),
            "logos": brand.get("logos", {}),
            "references": brand.get("references", {}),
            "schemaVersion": brand.get("schemaVersion", "1.0"),
            "streams": brand.get("streams", []),
        },
        "campaign": campaign,
    }
