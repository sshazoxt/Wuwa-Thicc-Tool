"""Presentation-only workspace navigation and diagnostic log for patch 72."""
from pathlib import Path

from PySide6.QtCore import Qt, QSize, QByteArray, QRectF
from PySide6.QtGui import QIcon, QPixmap, QPainter, QTextCursor, QTextCharFormat, QTextFormat, QColor
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QFrame, QWidget, QLabel, QPushButton, QToolButton, QButtonGroup,
    QHBoxLayout, QVBoxLayout, QStackedWidget, QSizePolicy, QTextBrowser,
)

# Original stroke SVGs; no font, network, or third-party icon dependency.
PATHS = (
    "M3 10 12 3l9 7M5 9v11h5v-6h4v6h5V9",
    "M8 3 12 5 16 3 22 8l-4 5-3-2v10H9V11l-3 2-4-5z",
    "M12 2a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5M4 10h16M12 7v7m0 0-5 8m5-8 5 8",
    "M9 3h6m-5 0v7L4 20q0 1 2 1h12q2 0 2-1l-6-10V3M7 16h10",
)
FOLDER = "M3 7V5a1 1 0 0 1 1-1h5l2 3h8a2 2 0 0 1 2 2v2M3 7v12a1 1 0 0 0 1 1h15l3-9H7l-3 8"
SCAN = "M8 3H5a2 2 0 0 0-2 2v3M16 3h3a2 2 0 0 1 2 2v3M3 16v3a2 2 0 0 0 2 2h3M21 16v3a2 2 0 0 1-2 2h-3M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z"
LIBRARY = "M4 4h4v16H4zM10 4h4v16h-4zM17 4l4 15-4 1-4-15z"


def vector_pixmap(path, color, size=24):
    # Render in physical pixels first; attach HiDPI metadata only afterwards.
    # Otherwise QPainter applies the DPR transform to SVG rendering bounds.
    physical = size * 2
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
           f'<path d="{path}" fill="none" stroke="{color}" stroke-width="1.65" '
           'stroke-linecap="round" stroke-linejoin="round"/></svg>')
    pix = QPixmap(physical, physical)
    pix.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(QByteArray(svg.encode('utf-8')))
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, physical, physical))
    painter.end()
    pix.setDevicePixelRatio(2.0)
    return pix


class DropArea(QFrame):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setObjectName('modDropArea')
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(180)
        self.setProperty('dragActive', False)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 12, 20, 12)
        lay.setSpacing(7)
        lay.addStretch()
        self.folder_icon = QLabel()
        self.folder_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title = QLabel('Drag & drop your mod folder')
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet('font-size: 19px; font-weight: 600;')
        desc = QLabel('To get started, select your WWMI mod folder.\nClick anywhere in this area or browse.')
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc.setWordWrap(True)
        for label in (self.folder_icon, title, desc):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            lay.addWidget(label)
        browse = QPushButton('Browse folder')
        browse.setObjectName('primary')
        browse.setCursor(Qt.CursorShape.PointingHandCursor)
        browse.clicked.connect(lambda checked=False: owner.pick())
        lay.addWidget(browse, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addStretch()

    def refresh_icon(self, dark):
        self.folder_icon.setPixmap(vector_pixmap(FOLDER, '#8db7e8' if dark else '#3069a6', 42))

    def _drag_state(self, active):
        if self.property('dragActive') == active:
            return
        self.setProperty('dragActive', active)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            event.accept()
            self.owner.pick()
        else:
            super().mouseReleaseEvent(event)

    def _folder(self, event):
        urls = event.mimeData().urls()
        if self.owner.busy or len(urls) != 1 or not urls[0].isLocalFile():
            return None
        folder = urls[0].toLocalFile()
        return folder if Path(folder).is_dir() else None

    def dragEnterEvent(self, event):
        if self._folder(event):
            self._drag_state(True)
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if self._folder(event):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._drag_state(False)
        event.accept()

    def dropEvent(self, event):
        self._drag_state(False)
        folder = self._folder(event)
        if folder and self.owner.load_mod_folder(folder):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.ignore()


def setup_workspace(owner, vertical, split, inner, viewer, experiments, logbox, actions):
    # Keep Wardrobe and Morphology at the original inner indices 0 and 1.
    # Live Preview connects to the controls at index 1. The native VTK viewer
    # remains a child of the same splitter for the entire application session.
    shell = QWidget()
    layout = QHBoxLayout(shell)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    rail = QWidget()
    rail.setObjectName('navigationRail')
    rail.setFixedWidth(58)
    rail_l = QVBoxLayout(rail)
    rail_l.setContentsMargins(4, 5, 4, 5)
    rail_l.setSpacing(6)
    layout.addWidget(rail)
    pages = QStackedWidget()
    layout.addWidget(pages, 1)

    home = QWidget()
    home_l = QVBoxLayout(home)
    home_l.setContentsMargins(16, 8, 16, 8)
    home_l.addStretch(1)
    content = QWidget()
    content.setMaximumWidth(720)
    content.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    content_l = QVBoxLayout(content)
    content_l.setContentsMargins(0, 0, 0, 0)
    content_l.setSpacing(10)
    title = QLabel('Welcome to Thicc Tool')
    title.setAlignment(Qt.AlignmentFlag.AlignCenter)
    title.setStyleSheet('font-size: 23px; font-weight: 600;')
    content_l.addWidget(title)
    drop = DropArea(owner)
    content_l.addWidget(drop)
    content_l.addLayout(owner.home_actions)
    for b in (owner.analyze_btn, owner.library_btn, owner.open_folder_btn):
        b.setMinimumHeight(39)
        b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    home_row = QHBoxLayout()
    home_row.addStretch(1)
    home_row.addWidget(content, 10)
    home_row.addStretch(1)
    home_l.addLayout(home_row)
    home_l.addStretch(1)
    pages.addWidget(home)

    shared = QWidget()
    shared_l = QVBoxLayout(shared)
    shared_l.setContentsMargins(0, 0, 0, 0)
    shared_l.setSpacing(6)
    shared_l.addWidget(split, 1)
    # Keep the existing full-width action bar available only in Morphology.
    shared_l.addWidget(actions)
    pages.addWidget(shared)
    pages.addWidget(experiments)
    vertical.addWidget(shell)
    vertical.addWidget(logbox)
    vertical.setCollapsible(0, False)
    vertical.setCollapsible(1, False)
    vertical.setStretchFactor(0, 1)
    vertical.setStretchFactor(1, 0)
    split.setCollapsible(0, False)
    split.setCollapsible(1, False)

    buttons = []
    group = QButtonGroup(owner)
    group.setExclusive(True)
    names = ('Home', 'Wardrobe', 'Morphology', 'Experiments')
    tips = ('Load and manage your mods.',
            'Inspect and manage mesh parts and anatomical assignments.',
            'Customize body shape, preview and apply modifications.',
            'Run experimental tools and diagnostics.')
    owner._workspace72_current = 0
    owner._workspace72_saved_sizes = [940, 470]

    def sizes():
        current = split.sizes()
        if len(current) == 2 and all(n > 0 for n in current):
            owner._workspace72_saved_sizes = current
        return list(owner._workspace72_saved_sizes)

    def refresh_actions():
        path = owner.mod.get().strip()
        valid = bool(path) and owner.valid_folder(path)
        owner.analyze_current_action.setEnabled(valid)
        owner.force_current_action.setEnabled(valid)
        # Keep the library commands available when no current mod is selected.
        owner.analyze_btn.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup if valid else QToolButton.ToolButtonPopupMode.InstantPopup)
        owner.open_folder_btn.setEnabled(valid)

    def refresh():
        dark = getattr(owner, 'theme_mode', 'Dark') == 'Dark'
        color = '#dce3ed' if dark else '#404957'
        selected = '#a7c9f4' if dark else '#245d9e'
        for b, path in zip(buttons, PATHS):
            b.setIcon(QIcon(vector_pixmap(path, selected if b.isChecked() else color)))
        for b, path in ((owner.analyze_btn, SCAN), (owner.library_btn, LIBRARY), (owner.open_folder_btn, FOLDER)):
            b.setIcon(QIcon(vector_pixmap(path, color, 18)))
            b.setIconSize(QSize(18, 18))
        drop.refresh_icon(dark)
        refresh_actions()

    def navigate(index):
        if index not in range(4):
            return
        if pages.currentWidget() is shared:
            sizes()
        owner._workspace72_current = index
        if index in (1, 2):
            inner.setCurrentIndex(index - 1)
        actions.setVisible(index == 2)
        pages.setCurrentIndex(0 if index == 0 else 2 if index == 3 else 1)
        buttons[index].setChecked(True)
        owner.experiment_status.setVisible(index == 3)
        refresh()

    for i, (name, tip) in enumerate(zip(names, tips)):
        b = QToolButton()
        b.setObjectName('navigationButton')
        b.setCheckable(True)
        b.setFixedSize(48, 46)
        b.setIconSize(QSize(24, 24))
        b.setToolTip(name + ' — ' + tip)
        b.setAccessibleName(name)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        group.addButton(b, i)
        rail_l.addWidget(b, 0, Qt.AlignmentFlag.AlignHCenter)
        buttons.append(b)
        b.clicked.connect(lambda checked=False, index=i: navigate(index))
    rail_l.addStretch(1)
    owner.navigate72 = navigate
    owner._refresh_workspace72 = refresh
    owner._workspace72_sizes = sizes
    owner.mod.w.textChanged.connect(lambda _: refresh_actions())
    navigate(0)


class DiagnosticLog(QTextBrowser):
    """Plain diagnostic text with only the explicit anatomy status/link styled."""
    SEMANTIC = QTextFormat.Property.UserProperty.value + 72
    COLORS = {
        True: {'ready': '#65d6a0', 'error': '#f18c8c', 'guide': '#8db7e8'},
        False: {'ready': '#18733c', 'error': '#b00000', 'guide': '#245d9e'},
    }

    def __init__(self):
        super().__init__()
        self._dark = True
        self.setReadOnly(True)
        self.setUndoRedoEnabled(False)
        self.document().setDocumentMargin(5)

    def semantic_format(self, kind):
        fmt = QTextCharFormat()
        fmt.setProperty(self.SEMANTIC, kind)
        fmt.setForeground(QColor(self.COLORS[self._dark][kind]))
        if kind == 'guide':
            fmt.setAnchor(True)
            fmt.setAnchorHref('thicc:anatomy')
            fmt.setFontUnderline(True)
        return fmt

    def update_semantic_colors(self, dark):
        dark = bool(dark)
        if dark == self._dark:
            return
        self._dark = dark
        # Recolor only explicitly styled text when switching themes, not every
        # console line on every append. Capture spans before editing fragments.
        spans = []
        block = self.document().begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                fragment = it.fragment()
                if fragment.isValid():
                    kind = fragment.charFormat().property(self.SEMANTIC)
                    if isinstance(kind, str) and kind in self.COLORS[dark]:
                        spans.append((fragment.position(), fragment.length(), kind))
                it += 1
            block = block.next()
        for start, length, kind in spans:
            cursor = QTextCursor(self.document())
            cursor.setPosition(start)
            cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
            cursor.mergeCharFormat(self.semantic_format(kind))


def say_plain(owner, text):
    cursor = owner.log.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    cursor.insertText(str(text), QTextCharFormat())
    owner.log.setTextCursor(cursor)
    owner.log.ensureCursorVisible()


def anatomy_log(owner, result, status):
    # Same ready flag and skeleton_status text already used by Measurements.
    ready = bool(result.get('ready'))
    kind = 'ready' if ready else 'error'
    msg = ('Skeleton detection successful. You can proceed to Morphology.' if ready
           else 'Skeleton detection incomplete. Review manual assignments and use Save and analyze before proceeding.')
    cursor = owner.log.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    plain = QTextCharFormat()
    fmt = owner.log.semantic_format(kind)
    cursor.insertText(f'\n[Anatomy] {status} — {msg}', fmt)
    cursor.insertText('\n', plain)
    for warning in result.get('warnings', []):
        cursor.insertText(f'Warning: {warning}', fmt)
        cursor.insertText('\n', plain)
    if not ready:
        cursor.insertText('How to correct anatomical assignments', owner.log.semantic_format('guide'))
        cursor.insertText('\n', plain)
    owner.log.setTextCursor(cursor)
    owner.log.ensureCursorVisible()
