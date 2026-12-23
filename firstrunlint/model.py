from dataclasses import asdict, dataclass, field


@dataclass(frozen=True, order=True)
class Finding:
    file: str
    cell: int
    line: int
    code: str
    level: str
    title: str
    detail: str
    fix: str

    @property
    def location(self) -> str:
        cell = f" (cell {self.cell})" if self.cell else ""
        return f"{self.file}{cell}:{self.line}"


@dataclass
class Report:
    tracked: bool
    files: int = 0
    references: int = 0
    unresolved: int = 0
    external: int = 0
    incomplete: int = 0
    findings: list[Finding] = field(default_factory=list)

    @property
    def errors(self) -> int:
        return sum(f.level == "error" for f in self.findings)

    @property
    def warnings(self) -> int:
        return len(self.findings) - self.errors

    def as_dict(self) -> dict:
        return {"schema": 1, "errors": self.errors, "warnings": self.warnings,
                **asdict(self)}
