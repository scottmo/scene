from collections import OrderedDict
from math import ceil

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pdf_presenter.i18n import tr

from ..core.render_service import Raster
from .slide_widget import raster_image


class ThumbnailListWidget(QListWidget):
    """Scroll thumbnail rows one at a time for each mouse-wheel notch."""

    def __init__(self) -> None:
        super().__init__()
        self._wheel_angle_remainder = 0

    def wheelEvent(self, event) -> None:
        angle_delta = event.angleDelta()
        if not event.pixelDelta().isNull() or angle_delta.y() == 0 or angle_delta.x() != 0:
            super().wheelEvent(event)
            return

        self._wheel_angle_remainder += angle_delta.y()
        notches = int(self._wheel_angle_remainder / 120)
        self._wheel_angle_remainder -= notches * 120
        if notches:
            direction = -1 if notches > 0 else 1
            self.verticalScrollBar().setValue(
                self.verticalScrollBar().value()
                + direction * abs(notches) * self.gridSize().height()
            )
        event.accept()


class ThumbnailPanel(QWidget):
    selected = Signal(int)
    visible_changed = Signal()
    zoom_changed = Signal(int)
    _MIN_ZOOM = 100
    _MAX_ZOOM = 300
    _ZOOM_STEP = 25
    _LIST_ICON = QSize(150, 94)
    _GRID_ICON = QSize(112, 70)
    _LIST_CELL = QSize(174, 128)
    _GRID_CELL = QSize(128, 108)

    def __init__(self, grid_mode: bool = False, zoom: int = 100) -> None:
        super().__init__()
        self.setObjectName("panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumWidth(160)
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        heading = QLabel(tr("СЛАЙДЫ"))
        heading.setObjectName("muted")
        header.addWidget(heading)
        header.addStretch()
        self.grid_toggle = QCheckBox(tr("Сетка"))
        self.grid_toggle.setAccessibleName(tr("Режим сетки миниатюр"))
        self.grid_toggle.setToolTip(tr("Показывать миниатюры в нескольких столбцах"))
        header.addWidget(self.grid_toggle)
        layout.addLayout(header)

        zoom_row = QHBoxLayout()
        self.zoom_out = QPushButton("−")
        self.zoom_in = QPushButton("+")
        self.zoom_label = QLabel()
        self.zoom_label.setObjectName("muted")
        self.zoom_label.setAccessibleDescription(tr("Масштаб в процентах"))
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.zoom_label.setMinimumWidth(self.zoom_label.fontMetrics().horizontalAdvance("300%"))
        for button, name in (
            (self.zoom_out, tr("Уменьшить миниатюры")),
            (self.zoom_in, tr("Увеличить миниатюры")),
        ):
            button.setObjectName("iconButton")
            button.setAccessibleName(name)
            button.setToolTip(name)
        self.zoom_out.clicked.connect(lambda: self._change_zoom(-self._ZOOM_STEP))
        self.zoom_in.clicked.connect(lambda: self._change_zoom(self._ZOOM_STEP))
        zoom_row.addStretch()
        zoom_row.addWidget(self.zoom_out)
        zoom_row.addWidget(self.zoom_label)
        zoom_row.addWidget(self.zoom_in)
        zoom_row.addStretch()
        layout.addLayout(zoom_row)

        self.list = ThumbnailListWidget()
        self.list.setAccessibleName(tr("Миниатюры слайдов"))
        self.list.setViewMode(QListWidget.ViewMode.IconMode)
        self.list.setMovement(QListWidget.Movement.Static)
        self.list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list.setUniformItemSizes(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.list.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.currentRowChanged.connect(self.selected.emit)
        self.list.horizontalScrollBar().valueChanged.connect(lambda _: self.visible_changed.emit())
        self.list.verticalScrollBar().valueChanged.connect(lambda _: self.visible_changed.emit())
        layout.addWidget(self.list)
        self._icons: OrderedDict[int, QPixmap] = OrderedDict()
        zoom_levels = range(self._MIN_ZOOM, self._MAX_ZOOM + 1, self._ZOOM_STEP)
        self.zoom = zoom if type(zoom) is int and zoom in zoom_levels else self._MIN_ZOOM
        self._update_zoom_controls()
        self.grid_toggle.setChecked(grid_mode)
        self.grid_toggle.toggled.connect(self._set_grid_mode)
        self._set_grid_mode(grid_mode)

    def set_document(self, count: int) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        self._icons.clear()
        cell = self.list.gridSize()
        for page in range(count):
            item = QListWidgetItem(f"{page + 1:02}")
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item.setSizeHint(cell)
            self.list.addItem(item)
        self.list.blockSignals(False)
        QTimer.singleShot(0, self.visible_changed.emit)

    def _set_grid_mode(self, enabled: bool) -> None:
        self.list.setFlow(QListWidget.Flow.LeftToRight if enabled else QListWidget.Flow.TopToBottom)
        self.list.setWrapping(enabled)
        self._apply_sizes()
        self._ensure_current_visible()
        QTimer.singleShot(0, self.visible_changed.emit)

    def _change_zoom(self, step: int) -> None:
        zoom = max(self._MIN_ZOOM, min(self.zoom + step, self._MAX_ZOOM))
        if zoom == self.zoom:
            return
        self.zoom = zoom
        self._update_zoom_controls()
        self._apply_sizes()
        self.zoom_changed.emit(zoom)
        QTimer.singleShot(0, self.center_active)

    def _update_zoom_controls(self) -> None:
        self.zoom_label.setText(f"{self.zoom}%")
        self.zoom_out.setEnabled(self.zoom > self._MIN_ZOOM)
        self.zoom_in.setEnabled(self.zoom < self._MAX_ZOOM)

    def _apply_sizes(self) -> None:
        if self.grid_toggle.isChecked():
            base_icon, base_cell = self._GRID_ICON, self._GRID_CELL
        else:
            base_icon, base_cell = self._LIST_ICON, self._LIST_CELL
        icon_size = base_icon * (self.zoom / 100)
        cell = icon_size + (base_cell - base_icon)
        self.list.setGridSize(cell)
        self.list.setIconSize(icon_size)
        for row in range(self.list.count()):
            self.list.item(row).setSizeHint(cell)
        for page, source in self._icons.items():
            self._set_icon(self.list.item(page), source)

    def set_current(self, page: int) -> None:
        self.list.blockSignals(True)
        self.list.setCurrentRow(page)
        item = self.list.item(page)
        if item:
            self.list.scrollToItem(item, QAbstractItemView.ScrollHint.EnsureVisible)
        self.list.blockSignals(False)

    def visible_pages(self) -> list[int]:
        margin = max(self._LIST_CELL.height(), self.list.gridSize().height())
        viewport = self.list.viewport().rect().adjusted(0, -margin, 0, margin)
        return [
            page
            for page in range(self.list.count())
            if self.list.visualItemRect(self.list.item(page)).intersects(viewport)
        ]

    def _icon_pixel_size(self) -> QSize:
        size = self.list.iconSize()
        ratio = self.list.devicePixelRatioF()
        return QSize(ceil(size.width() * ratio), ceil(size.height() * ratio))

    def render_size(self) -> tuple[int, int]:
        size = self._icon_pixel_size()
        return max(300, size.width()), max(188, size.height())

    def set_raster(self, page: int, raster: Raster) -> None:
        item = self.list.item(page)
        if item is None:
            return
        source = QPixmap.fromImage(raster_image(raster))
        source.setDevicePixelRatio(self.list.devicePixelRatioF())
        self._set_icon(item, source)
        self._icons[page] = source
        self._icons.move_to_end(page)
        while len(self._icons) > 60:
            removed, _ = self._icons.popitem(last=False)
            self.list.item(removed).setIcon(QIcon())

    def _set_icon(self, item: QListWidgetItem, source: QPixmap) -> None:
        # QIcon scales down when painting, but won't enlarge a small pixmap.
        target = source.size().scaled(self._icon_pixel_size(), Qt.AspectRatioMode.KeepAspectRatio)
        ratio = self.list.devicePixelRatioF()
        if target.width() > source.width() or target.height() > source.height():
            source = source.scaled(
                target.expandedTo(QSize(1, 1)),
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            source.setDevicePixelRatio(ratio)
        elif source.devicePixelRatio() != ratio:
            source = QPixmap(source)
            source.setDevicePixelRatio(ratio)
        item.setIcon(QIcon(source))

    def center_active(self) -> None:
        item = self.list.currentItem()
        if item is not None:
            self.list.scrollToItem(item, QAbstractItemView.ScrollHint.PositionAtCenter)
        self.visible_changed.emit()

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.DevicePixelRatioChange:
            QTimer.singleShot(0, self.visible_changed.emit)
        return super().event(event)

    def resizeEvent(self, event: object) -> None:
        super().resizeEvent(event)
        self._ensure_current_visible()
        QTimer.singleShot(0, self.visible_changed.emit)

    def _ensure_current_visible(self) -> None:
        item = self.list.currentItem()
        if item is not None:
            self.list.scrollToItem(item, QAbstractItemView.ScrollHint.EnsureVisible)
