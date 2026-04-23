from e1tools.ui.main_window import MainWindow


def test_main_window_title() -> None:
    window = MainWindow()
    assert window.windowTitle() == "E1Tools Boat Racing"
