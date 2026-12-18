"""Source observations can add languages without changing To's document schema."""
from typing import Literal

from .to_compat.project_design.specification import SourceFile as ToSourceFile

Language = Literal['Python', 'Rust', 'Kotlin', 'JavaScript', 'TypeScript', 'Go', 'Java', 'C#', 'C', 'C++']


class SourceFile(ToSourceFile):
    language: Language
