from ..config import settings
from .base import CancelResult, PACClient, StampResult


def get_pac() -> PACClient:
    if settings.PAC_PROVIDER == "sw":
        from .sw import SWSapienPAC

        return SWSapienPAC()
    from .sandbox import SandboxPAC

    return SandboxPAC()


__all__ = ["get_pac", "PACClient", "StampResult", "CancelResult"]
