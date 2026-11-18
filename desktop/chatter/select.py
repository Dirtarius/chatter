from __future__ import annotations

from dataclasses import dataclass

from chatter.catalog import Catalog, ModelSpec


@dataclass(frozen=True)
class Selection:
    model: ModelSpec
    reason: str
    warning: str | None
    automatic: bool


def select_model(
    catalog: Catalog,
    ram_gb: float | None,
    override: str | None = None,
) -> Selection:
    """Pick a chat model from total RAM, in gigabytes.

    Bands, using total RAM the way a phone reports it:

    - under 4 GB: Qwen2.5 0.5B. A 1.5B model plus the system does not fit.
    - 4 GB up to 8 GB: Qwen2.5 1.5B. Under 6 GB this is the "or" in the
      shortlist (0.5B remains the safer override). From 6 to 8 it is the
      comfortable one.
    - 8 GB and up: Qwen3 4B Instruct 2507.

    An override is honored. If it is larger than the device wants, the
    selection carries a warning instead of a refusal.
    """
    warning_ram = ram_gb
    if override:
        model = catalog.model(override)
        reason = "Chosen by you."
        automatic = False
    elif ram_gb is None:
        model = catalog.model("qwen2.5-1.5b")
        reason = "RAM could not be read, so Chatter uses the middle model."
        automatic = True
    elif ram_gb < 4:
        model = catalog.model("qwen2.5-0.5b")
        reason = "Under 4 GB. The 0.5B model is the one that leaves room for the system."
        automatic = True
    elif ram_gb < 8:
        model = catalog.model("qwen2.5-1.5b")
        if ram_gb < 6:
            reason = (
                "Between 4 and 6 GB. The 1.5B model is the best fit if the context "
                "stays short. The 0.5B model is the safer override."
            )
        else:
            reason = "Between 6 and 8 GB. The 1.5B model is the comfortable choice."
        automatic = True
    else:
        model = catalog.model("qwen3-4b")
        reason = (
            "8 GB or more. The 4B instruct model is the best one in this catalog "
            "that still fits on a phone."
        )
        automatic = True

    warning = None
    if warning_ram is not None and warning_ram < model.min_ram_gb:
        warning = (
            f"This model is comfortable from about {model.min_ram_gb:g} GB. "
            f"This device reports {warning_ram:g} GB, so the system may close the app."
        )
    return Selection(model=model, reason=reason, warning=warning, automatic=automatic)


def context_size(model: ModelSpec, ram_gb: float | None) -> int:
    if model.id == "qwen3-4b" and ram_gb is not None and ram_gb >= 12:
        return 4096
    return model.context_default
