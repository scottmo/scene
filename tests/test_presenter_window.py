from pathlib import Path

import pytest
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pdf_presenter.core.render_service import Raster
from pdf_presenter.ui.presenter_window import PresenterWindow
from pdf_presenter.ui.styles import apply_theme
from pdf_presenter.ui.thumbnail_panel import ThumbnailPanel


@pytest.fixture
def presenter(qtbot, tmp_path, monkeypatch):
    window = PresenterWindow(tmp_path / "appdata")
    errors = []
    monkeypatch.setattr(window, "_warning", errors.append)
    window.test_errors = errors
    qtbot.addWidget(window)
    apply_theme(QApplication.instance())
    window.show()
    window.activateWindow()
    window.setFocus()
    qtbot.waitUntil(window.isVisible)
    yield window
    window.close()


def load(qtbot, window, path):
    window.load_pdf(str(path))
    qtbot.waitUntil(lambda: window.document is not None and not window.loading, timeout=15000)
    qtbot.waitUntil(lambda: not window.current_slide.image.isNull(), timeout=15000)


def focus(qtbot, window, widget=None):
    window.activateWindow()
    (widget or window).setFocus()
    qtbot.waitUntil(lambda: QApplication.activeWindow() == window)
    QApplication.processEvents()


def wait_slide(qtbot, window, number):
    qtbot.waitUntil(lambda: window.slides.current == number - 1, timeout=5000)
    qtbot.waitUntil(
        lambda: (
            not window.current_slide.image.isNull() and not window.audience.slide.image.isNull()
        ),
        timeout=15000,
    )
    assert window.current_slide.page == window.audience.slide.page == number - 1


def test_compact_chrome_keeps_add_materials_in_file_menu(presenter):
    window = presenter
    file_actions = window.menuBar().actions()[0].menu().actions()

    assert any("Добавить материалы" in action.text() for action in file_actions)
    assert not any(
        button.text() == "Добавить материалы"
        for button in window.findChildren(type(window.start_button))
    )
    assert not hasattr(window, "hint")


def test_keyboard_acceptance_sequence_and_persistence(presenter, qtbot, pdf_factory, tmp_path):
    window = presenter
    path = pdf_factory()
    load(qtbot, window, path)
    window.slides.go_to_number(17)
    focus(qtbot, window, window.notes_panel.editor)
    QTest.keyClicks(window.notes_panel.editor, "My private speaker notes")
    window.notes_panel.font_size.setValue(20)
    qtbot.waitUntil(lambda: not window.notes.dirty, timeout=3000)
    focus(qtbot, window)
    QTest.keyClick(window, Qt.Key.Key_F5, Qt.KeyboardModifier.ShiftModifier)
    wait_slide(qtbot, window, 17)
    assert window.audience.isVisible() and window.presentation.active
    assert window.audience.preview and not window.audience.isFullScreen()
    assert window.timer.running
    audience_id = id(window.audience)
    start = window.timer._started
    focus(qtbot, window)
    QTest.keyClicks(window, "35")
    assert window.number_label.text() == "Перейти: 35 ↵"
    assert window.audience.findChildren(type(window.notes_panel.editor)) == []
    QTest.keyClick(window, Qt.Key.Key_Return)
    wait_slide(qtbot, window, 35)
    window.thumbnails.list.scrollToItem(window.thumbnails.list.item(7))
    QApplication.processEvents()
    rect = window.thumbnails.list.visualItemRect(window.thumbnails.list.item(7))
    QTest.mouseClick(
        window.thumbnails.list.viewport(), Qt.MouseButton.LeftButton, pos=rect.center()
    )
    wait_slide(qtbot, window, 8)
    assert window.timer._started == start and window.timer.elapsed > 0
    focus(qtbot, window)
    QTest.keyClick(window, Qt.Key.Key_Escape)
    assert not window.presentation.active and not window.audience.isVisible()
    QTest.keyClick(window, Qt.Key.Key_F5)
    wait_slide(qtbot, window, 1)
    assert id(window.audience) == audience_id
    focus(qtbot, window)
    QTest.keyClick(window, Qt.Key.Key_F5)
    assert id(window.audience) == audience_id
    window.presentation.stop()
    window.slides.go_to_number(17)
    qtbot.waitUntil(lambda: not window.current_slide.image.isNull(), timeout=10000)
    artifacts = Path("artifacts")
    artifacts.mkdir(exist_ok=True)
    assert window.grab().save(str(artifacts / "presenter-desktop.png"))
    window.resize(980, 700)
    QApplication.processEvents()
    assert window.grab().save(str(artifacts / "presenter-compact.png"))
    window.close()
    restored = PresenterWindow(tmp_path / "appdata")
    qtbot.addWidget(restored)
    restored.show()
    load(qtbot, restored, path)
    restored.slides.go_to_number(17)
    assert restored.notes_panel.editor.toPlainText() == "My private speaker notes"
    assert restored.notes_panel.font_size.value() == 20
    assert restored.settings.get("recent_files")[0] == str(path)
    restored.close()
    assert not window.test_errors


def test_editor_focus_navigation_and_blank(presenter, qtbot, pdf_factory):
    window = presenter
    load(qtbot, window, pdf_factory())
    window.start_presentation(True)
    focus(qtbot, window, window.notes_panel.editor)
    QTest.keyClicks(window.notes_panel.editor, "25 bw test")
    QTest.keyClick(window.notes_panel.editor, Qt.Key.Key_Return)
    QTest.keyClick(window.notes_panel.editor, Qt.Key.Key_Home)
    QTest.keyClick(window.notes_panel.editor, Qt.Key.Key_Right)
    assert window.slides.current == 0
    assert not window.presentation.number and not window.presentation.blank
    assert "25 bw test" in window.notes_panel.editor.toPlainText()
    focus(qtbot, window.audience)
    QTest.keyClick(window.audience, Qt.Key.Key_N, Qt.KeyboardModifier.ControlModifier)
    qtbot.waitUntil(lambda: QApplication.focusWidget() == window.notes_panel.editor)
    focus(qtbot, window, window.navigation.jump)
    window.navigation.jump.selectAll()
    QTest.keyClicks(window.navigation.jump, "25")
    QTest.keyClick(window.navigation.jump, Qt.Key.Key_Return)
    wait_slide(qtbot, window, 25)
    focus(qtbot, window)
    QTest.keyClick(window, Qt.Key.Key_B)
    assert window.audience.slide.blank == "black"
    QTest.keyClick(window, Qt.Key.Key_W)
    assert window.audience.slide.blank == "white"
    QTest.keyClick(window, Qt.Key.Key_W)
    assert window.audience.slide.blank == ""
    QTest.keyClicks(window, "99")
    QTest.keyClick(window, Qt.Key.Key_Return)
    assert window.slides.current == 24
    QTest.keyClick(window, Qt.Key.Key_Escape)
    assert window.presentation.active and not window.presentation.number
    # Keyboard controls also work while the audience window owns focus.
    focus(qtbot, window.audience)
    QTest.keyClick(window.audience, Qt.Key.Key_Right)
    wait_slide(qtbot, window, 26)
    QTest.keyClick(window.audience, Qt.Key.Key_Escape)
    assert not window.presentation.active


@pytest.mark.parametrize(
    "key,index",
    [
        (Qt.Key.Key_Left, 15),
        (Qt.Key.Key_Up, 15),
        (Qt.Key.Key_PageUp, 15),
        (Qt.Key.Key_Home, 0),
    ],
)
def test_backward_shortcuts(presenter, qtbot, pdf_factory, key, index):
    load(qtbot, presenter, pdf_factory())
    presenter.slides.go_to_number(17)
    focus(qtbot, presenter)
    QTest.keyClick(presenter, key)
    assert presenter.slides.current == index


@pytest.mark.parametrize(
    "key,index",
    [
        (Qt.Key.Key_Right, 1),
        (Qt.Key.Key_Down, 1),
        (Qt.Key.Key_Space, 1),
        (Qt.Key.Key_PageDown, 1),
        (Qt.Key.Key_End, 49),
    ],
)
def test_forward_shortcuts(presenter, qtbot, pdf_factory, key, index):
    load(qtbot, presenter, pdf_factory())
    focus(qtbot, presenter)
    QTest.keyClick(presenter, key)
    assert presenter.slides.current == index


def test_pause_reset_and_window_visibility(presenter, qtbot, pdf_factory):
    load(qtbot, presenter, pdf_factory(3))
    presenter.start_presentation()
    presenter._pause_timer()
    elapsed = presenter.timer.elapsed
    presenter.slides.next()
    assert presenter.timer.elapsed == elapsed and not presenter.timer.running
    presenter._pause_timer()
    assert presenter.timer.running
    presenter.toggle_audience()
    assert not presenter.audience.isVisible() and presenter.presentation.active
    presenter.toggle_audience()
    assert presenter.audience.isVisible()
    presenter.timer.reset()
    assert presenter.timer.elapsed < 1


def test_password_dialog_retry_and_failed_open_preserves_pdf(
    presenter, qtbot, pdf_factory, monkeypatch, tmp_path
):
    responses = iter([("wrong", True), ("secret", True)])
    monkeypatch.setattr(
        "pdf_presenter.ui.presenter_window.QInputDialog.getText", lambda *args: next(responses)
    )
    path = pdf_factory(2, password="secret")
    load(qtbot, presenter, path)
    assert presenter.document.page_count == 2
    assert not presenter.test_errors
    presenter.load_pdf(str(tmp_path / "missing.pdf"))
    qtbot.waitUntil(lambda: not presenter.loading, timeout=15000)
    assert presenter.document.path == str(path)
    assert len(presenter.test_errors) == 1


def test_save_error_prevents_close_and_pdf_change(presenter, qtbot, pdf_factory, monkeypatch):
    from pdf_presenter.core.storage import StorageError

    path = pdf_factory(2)
    load(qtbot, presenter, path)
    presenter.notes_panel.editor.setPlainText("Must not lose this note")
    original_save = presenter.notes.save

    def fail_save():
        raise StorageError("disk full")

    monkeypatch.setattr(presenter.notes, "save", fail_save)
    presenter.close()
    assert presenter.isVisible() and presenter.notes.dirty
    presenter.load_pdf(str(pdf_factory(1, "other.pdf")))
    assert presenter.document.path == str(path) and not presenter.loading
    monkeypatch.setattr(presenter.notes, "save", original_save)
    assert presenter.save_notes()


def test_open_shortcut_manual_save_and_pdf_drop(presenter, qtbot, pdf_factory, monkeypatch):
    from PySide6.QtCore import QMimeData, QPoint, QPointF, QUrl
    from PySide6.QtGui import QDragEnterEvent, QDropEvent

    first = pdf_factory(3)
    monkeypatch.setattr(
        "pdf_presenter.ui.presenter_window.QFileDialog.getOpenFileName",
        lambda *args: (str(first), "PDF (*.pdf)"),
    )
    focus(qtbot, presenter)
    QTest.keyClick(presenter, Qt.Key.Key_O, Qt.KeyboardModifier.ControlModifier)
    qtbot.waitUntil(lambda: presenter.document is not None, timeout=15000)
    presenter.notes_panel.editor.setPlainText("Manually saved")
    assert presenter.notes.dirty
    QTest.keyClick(presenter, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    assert not presenter.notes.dirty and presenter.notes.path.exists()
    second = pdf_factory(5, "drop.pdf")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(second))])
    drag = QDragEnterEvent(
        QPoint(30, 30),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(presenter, drag)
    assert drag.isAccepted()
    drop = QDropEvent(
        QPointF(30, 30),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(presenter, drop)
    qtbot.waitUntil(lambda: presenter.document.path == str(second), timeout=15000)
    assert presenter.slides.count == 5
    assert presenter.settings.get("recent_files")[:2] == [str(second), str(first)]


def test_resize_keeps_selected_thumbnail_visible(presenter, qtbot, pdf_factory):
    load(qtbot, presenter, pdf_factory())
    presenter.slides.go_to_number(17)
    presenter.resize(980, 650)
    qtbot.waitUntil(
        lambda: (
            presenter.thumbnails.list.viewport()
            .rect()
            .contains(
                presenter.thumbnails.list.visualItemRect(
                    presenter.thumbnails.list.item(16)
                ).center()
            )
        )
    )


def test_thumbnail_grid_reflows_preserves_selection_and_persists(
    presenter, qtbot, pdf_factory, tmp_path
):
    load(qtbot, presenter, pdf_factory(count=18))
    panel = presenter.thumbnails
    presenter.sidebar_tabs.setCurrentWidget(panel)
    presenter.resize(1440, 800)
    presenter.main_splitter.setSizes([238, 800, 370])
    presenter.slides.go_to(5)
    assert not panel.grid_toggle.isChecked()

    def first_two_share_row():
        first = panel.list.visualItemRect(panel.list.item(0))
        second = panel.list.visualItemRect(panel.list.item(1))
        return first.top() == second.top()

    focus(qtbot, presenter, panel.grid_toggle)
    QTest.keyClick(panel.grid_toggle, Qt.Key.Key_Space)
    assert panel.grid_toggle.isChecked()
    assert presenter.slides.current == 5
    assert panel.list.currentRow() == 5
    qtbot.waitUntil(lambda: not first_two_share_row())

    presenter.main_splitter.setSizes([490, 560, 360])
    qtbot.waitUntil(first_two_share_row)
    qtbot.waitUntil(lambda: not panel.list.item(2).icon().isNull())
    QTest.keyClick(panel.grid_toggle, Qt.Key.Key_Space)
    assert not panel.grid_toggle.isChecked()
    qtbot.waitUntil(lambda: not first_two_share_row())
    assert panel.list.currentRow() == 5
    panel.grid_toggle.click()
    assert presenter._save_settings()

    restored = PresenterWindow(tmp_path / "appdata")
    qtbot.addWidget(restored)
    assert restored.thumbnails.grid_toggle.isChecked()
    restored.close()


def test_thumbnail_grid_selection_from_later_row_updates_preview(presenter, qtbot, pdf_factory):
    load(qtbot, presenter, pdf_factory(count=30))
    panel = presenter.thumbnails
    view = panel.list
    presenter.sidebar_tabs.setCurrentWidget(panel)
    presenter.resize(1440, 800)
    presenter.main_splitter.setSizes([490, 560, 360])
    panel.grid_toggle.click()
    first, second = view.item(0), view.item(1)
    qtbot.waitUntil(lambda: view.visualItemRect(first).top() == view.visualItemRect(second).top())

    target_page = 10
    target_item = view.item(target_page)
    # Finish the grid's deferred selection scroll before simulating manual scrolling.
    QApplication.processEvents()
    view.scrollToItem(target_item)
    qtbot.waitUntil(lambda: not target_item.icon().isNull())
    rect = view.visualItemRect(target_item)
    assert rect.top() > view.visualItemRect(first).top()
    assert view.viewport().rect().contains(rect.center())
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())

    qtbot.waitUntil(
        lambda: (
            presenter.current_slide.page == target_page
            and not presenter.current_slide.image.isNull()
        ),
        timeout=15000,
    )
    assert view.currentRow() == presenter.slides.current == target_page


def test_thumbnail_zoom_steps_limits_and_persistence(presenter, qtbot, pdf_factory, tmp_path):
    load(qtbot, presenter, pdf_factory(count=8))
    panel = presenter.thumbnails
    presenter.resize(1680, 900)
    presenter.main_splitter.setSizes([235, 990, 380])
    presenter.slides.go_to(4)
    assert panel.zoom == 100
    assert not panel.zoom_out.isEnabled()
    for zoom in range(125, 301, 25):
        panel.zoom_in.click()
        assert panel.zoom == zoom
        assert presenter.settings.get("thumbnail_zoom") == zoom
    assert not panel.zoom_in.isEnabled()
    assert panel.list.iconSize().toTuple() == (450, 282)
    assert panel.render_size()[0] >= 450
    qtbot.waitUntil(lambda: panel.list.viewport().width() >= panel.list.gridSize().width())
    panel.grid_toggle.click()
    assert panel.list.iconSize().toTuple() == (336, 210)
    assert panel.list.currentRow() == presenter.slides.current == 4
    for zoom in range(275, 99, -25):
        panel.zoom_out.click()
        assert panel.zoom == zoom
    assert not panel.zoom_out.isEnabled()
    assert panel.list.iconSize().toTuple() == (112, 70)
    panel.zoom_in.click()
    load(qtbot, presenter, pdf_factory(count=3, filename="second.pdf"))
    assert panel.zoom == 125
    assert panel.list.item(0).sizeHint() == panel.list.gridSize()
    assert presenter._save_settings()
    restored = PresenterWindow(tmp_path / "appdata")
    qtbot.addWidget(restored)
    assert restored.thumbnails.zoom == 125
    restored.close()


@pytest.mark.parametrize("grid_mode", [False, True], ids=["list", "grid"])
def test_thumbnail_zoom_narrow_sidebar(qtbot, grid_mode, monkeypatch):
    panel = ThumbnailPanel(grid_mode, zoom=300)
    qtbot.addWidget(panel)
    panel.resize(232, 500)
    panel.set_document(12)
    panel.show()
    qtbot.waitUntil(lambda: panel.list.horizontalScrollBar().maximum() > 0)
    assert panel.list.iconSize().width() == (336 if grid_mode else 450)
    monkeypatch.setattr(panel.list, "devicePixelRatioF", lambda: 2.0)
    assert panel.render_size() == ((672, 420) if grid_mode else (900, 564))


@pytest.mark.parametrize("grid_mode", [False, True], ids=["list", "grid"])
def test_center_active_thumbnail_preserves_page_and_handles_boundaries(
    presenter, qtbot, pdf_factory, grid_mode
):
    load(qtbot, presenter, pdf_factory(count=60))
    panel = presenter.thumbnails
    presenter.main_splitter.setSizes([490, 560, 360])
    panel.grid_toggle.setChecked(grid_mode)
    view = panel.list
    bar = view.verticalScrollBar()
    presenter.start_presentation(True)
    for page in (0, 30, 59):
        presenter.slides.go_to(page)
        wait_slide(qtbot, presenter, page + 1)
        bar.setValue(bar.maximum() if page == 0 else 0)
        if page == 30:
            presenter.sidebar_tabs.setCurrentIndex(0)
        presenter.navigation.center_active.click()
        assert presenter.sidebar_tabs.currentWidget() is panel
        if page == 30:
            qtbot.waitUntil(
                lambda: (
                    abs(
                        view.visualItemRect(view.item(30)).center().y()
                        - view.viewport().rect().center().y()
                    )
                    <= 2
                )
            )
        else:
            qtbot.waitUntil(lambda page=page: bar.value() == (0 if page == 0 else bar.maximum()))
        assert presenter.slides.current == presenter.audience.slide.page == page
        assert presenter.presentation.active


def test_center_active_single_slide(presenter, qtbot, pdf_factory):
    load(qtbot, presenter, pdf_factory(count=1))
    assert presenter.navigation.center_active.isEnabled()
    presenter.navigation.center_active.click()
    QApplication.processEvents()
    assert presenter.slides.current == presenter.audience.slide.page == 0


@pytest.mark.parametrize("grid_mode", [False, True], ids=["list", "grid"])
def test_navigation_buttons_center_active_thumbnail(presenter, qtbot, pdf_factory, grid_mode):
    load(qtbot, presenter, pdf_factory(count=60))
    panel = presenter.thumbnails
    view = panel.list
    presenter.main_splitter.setSizes([490, 560, 360])
    panel.grid_toggle.setChecked(grid_mode)
    presenter.slides.go_to(29)
    wait_slide(qtbot, presenter, 30)
    presenter.sidebar_tabs.setCurrentIndex(0)

    for button, page in ((presenter.navigation.next, 30), (presenter.navigation.previous, 29)):
        view.verticalScrollBar().setValue(view.verticalScrollBar().maximum())
        button.click()
        wait_slide(qtbot, presenter, page + 1)
        assert presenter.sidebar_tabs.currentWidget() is panel
        qtbot.waitUntil(
            lambda page=page: (
                abs(
                    view.visualItemRect(view.item(page)).center().y()
                    - view.viewport().rect().center().y()
                )
                <= 2
            )
        )


def test_navigation_buttons_center_after_async_position_updates(presenter, qtbot, pdf_factory):
    class DelayedBackend(QObject):
        position_changed = Signal(int)

        def next(self):
            return True

    load(qtbot, presenter, pdf_factory(count=60))
    presenter.slides.go_to(29)
    wait_slide(qtbot, presenter, 30)
    backend = DelayedBackend()
    presenter.slides.bind_backend(backend)
    presenter.sidebar_tabs.setCurrentIndex(0)

    presenter.navigation.next.click()
    presenter.navigation.next.click()
    backend.position_changed.emit(30)
    backend.position_changed.emit(31)

    wait_slide(qtbot, presenter, 32)
    view = presenter.thumbnails.list
    qtbot.waitUntil(
        lambda: (
            abs(
                view.visualItemRect(view.item(31)).center().y()
                - view.viewport().rect().center().y()
            )
            <= 2
        )
    )
    assert presenter.sidebar_tabs.currentWidget() is presenter.thumbnails


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="the 60-icon cache can evict thumbnails still visible in a wide grid",
)
def test_wide_thumbnail_grid_keeps_viewport_icons_when_prefetching(qtbot):
    panel = ThumbnailPanel(grid_mode=True)
    qtbot.addWidget(panel)
    panel.resize(1400, 1000)
    panel.set_document(180)
    panel.show()
    QApplication.processEvents()

    requested = panel.visible_pages()  # viewport plus the vertical prefetch margin
    viewport = panel.list.viewport().rect()
    viewport_pages = [
        page
        for page in requested
        if panel.list.visualItemRect(panel.list.item(page)).intersects(viewport)
    ]
    if len(viewport_pages) <= 60:
        pytest.fail(f"Expected more than 60 visible slides, got {len(viewport_pages)}")
    raster = Raster(2, 2, 6, bytes([255, 0, 0] * 4))
    for page in requested:
        panel.set_raster(page, raster)

    missing = [page + 1 for page in viewport_pages if panel.list.item(page).icon().isNull()]
    assert not missing, f"Missing icons for visible slides {missing}"
