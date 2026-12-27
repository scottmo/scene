from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent

from pdf_presenter.ui.thumbnail_panel import ThumbnailPanel


def _wheel_event(delta: int, inverted: bool = False) -> QWheelEvent:
    return QWheelEvent(
        QPointF(10, 10),
        QPointF(10, 10),
        QPoint(0, 0),
        QPoint(0, delta),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.ScrollUpdate,
        inverted,
    )


def _visible_panel(qtbot, grid_mode: bool) -> ThumbnailPanel:
    panel = ThumbnailPanel(grid_mode=grid_mode)
    panel.resize(420, 320)
    panel.set_document(60)
    qtbot.addWidget(panel)
    panel.show()
    qtbot.waitUntil(lambda: panel.list.verticalScrollBar().maximum() > 0)
    return panel


def test_thumbnail_wheel_moves_one_row_per_notch(qtbot):
    for grid_mode in (False, True):
        panel = _visible_panel(qtbot, grid_mode)
        view = panel.list
        step = view.gridSize().height()

        view.wheelEvent(_wheel_event(-120))

        assert view.verticalScrollBar().value() == step


def test_thumbnail_wheel_accumulates_partial_notches(qtbot):
    panel = _visible_panel(qtbot, False)
    view = panel.list
    step = view.gridSize().height()

    view.wheelEvent(_wheel_event(-60))
    assert view.verticalScrollBar().value() == 0
    view.wheelEvent(_wheel_event(-60))

    assert view.verticalScrollBar().value() == step


def test_thumbnail_wheel_uses_qt_angle_direction_without_inverting_again(qtbot):
    panel = _visible_panel(qtbot, False)
    view = panel.list

    view.wheelEvent(_wheel_event(-120, inverted=True))

    assert view.verticalScrollBar().value() == view.gridSize().height()
