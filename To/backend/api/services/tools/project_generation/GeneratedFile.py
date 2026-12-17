"""Payload written by FileWriter during a project build."""

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Optional


@dataclass(slots=True)
class GeneratedFile:
    """Single generated file payload consumed by FileWriter and BuildValidator."""

    path: str
    content: str
    status: str = "success"
    source: str = "template"
    error: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def success(self) -> bool:
        return self.status in ("success", "generated")

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

