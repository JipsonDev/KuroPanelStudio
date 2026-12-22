from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget,
)

from core.page_reviewer import CLEANING_KINDS, KINDS
from ui.widgets.controls import ModernButton, SectionTitle


class IssueRow(QFrame):
    """One problem: where it is, what is wrong and the two things to do."""

    show_requested = Signal()
    solved = Signal()

    def __init__(self, page_name: str, issue: dict) -> None:
        super().__init__()
        self.setObjectName("Panel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 12)
        layout.setSpacing(4)
        important = issue["severity"] == "high"
        title = QLabel(("Importante · " if important else "") + KINDS[issue["kind"]])
        if important:
            title.setStyleSheet("color: #FFB84D;")
        title.setObjectName("SectionTitle")
        title.setWordWrap(True)
        layout.addWidget(title)
        place = [page_name]
        if issue["box"]:
            place.append(f"Caja {issue['box']}")
        where = QLabel(" · ".join(place))
        where.setObjectName("Muted")
        where.setTextFormat(Qt.PlainText)
        where.setWordWrap(True)
        layout.addWidget(where)
        detail = QLabel(issue["explanation"])
        detail.setTextFormat(Qt.PlainText)
        detail.setWordWrap(True)
        layout.addWidget(detail)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.show_button = ModernButton(
            "Corregir borrado" if issue["kind"] in CLEANING_KINDS else "Ir a la caja" if issue["box"] else "Ver en la página",
            icon_name="brush" if issue["kind"] in CLEANING_KINDS else "search",
        )
        self.show_button.clicked.connect(self.show_requested.emit)
        self.solved_button = ModernButton("Resuelto", icon_name="check")
        self.solved_button.clicked.connect(self.solved.emit)
        actions.addWidget(self.show_button, 1)
        actions.addWidget(self.solved_button, 1)
        layout.addSpacing(4)
        layout.addLayout(actions)


class PageReviewDialog(QDialog):
    """List of problems found; stays open beside the page while they are fixed."""

    issue_selected = Signal(str, object)

    def __init__(self, found: list[tuple[str, str, dict]], summary: str, warning: str = "", parent=None) -> None:
        """``found`` holds (page key, page name, issue)."""
        super().__init__(parent)
        self.setWindowTitle("Revisión de páginas")
        self.setModal(False)
        self.resize(380, 620)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(8)
        self.heading = SectionTitle("")
        root.addWidget(self.heading)
        self.summary = QLabel(summary)
        self.summary.setObjectName("Muted")
        self.summary.setWordWrap(True)
        root.addWidget(self.summary)
        self.warning = QLabel(warning)
        self.warning.setTextFormat(Qt.PlainText)
        self.warning.setWordWrap(True)
        self.warning.setVisible(bool(warning))
        root.addWidget(self.warning)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        self._list = QVBoxLayout(content)
        self._list.setContentsMargins(0, 0, 8, 0)
        self._list.setSpacing(8)
        self.rows: list[IssueRow] = []
        for key, name, issue in found:
            row = IssueRow(name, issue)
            row.show_requested.connect(lambda key=key, issue=issue: self.issue_selected.emit(key, issue))
            row.solved.connect(lambda row=row: self._remove(row))
            self.rows.append(row)
            self._list.addWidget(row)
        self._list.addStretch()
        scroll.setWidget(content)
        root.addWidget(scroll, 1)
        self._refresh_heading()
        if not found:
            self.heading.setText("REVISIÓN INCOMPLETA" if warning else "SIN PROBLEMAS")
            scroll.hide()
            self.resize(380, self.sizeHint().height())

    def _remove(self, row: IssueRow) -> None:
        self.rows.remove(row)
        self._list.removeWidget(row)
        row.deleteLater()
        self._refresh_heading()

    def _refresh_heading(self) -> None:
        self.heading.setText(f"{len(self.rows)} POR REVISAR" if self.rows else "NADA PENDIENTE")
