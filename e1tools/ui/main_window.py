from PyQt6.QtWidgets import (QMainWindow, QLabel, QWidget, QVBoxLayout, QHBoxLayout,
    QGridLayout, QCheckBox, QGroupBox, QMenuBar, QMenu, QFileDialog, QMessageBox,
    QPushButton, QComboBox, QTableWidget, QTableWidgetItem, QSplitter, QTabWidget,
    QSizePolicy, QDoubleSpinBox, QSpinBox, QRadioButton, QButtonGroup, QScrollArea,
    QListWidget)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPalette, QColor, QAction
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
import numpy as np
import contextily as ctx
from pathlib import Path
from e1tools.core.data_loader import load_track_data, get_sample_data, TrackConfig
from e1tools.core.racing_line import compute_racing_line, racing_line_length_m
from e1tools.core.lap_sim import (run_lap_sim, LapResult, VehicleParams,
    run_qualifying_sim, optimize_qualifying_boost, QualifyingResult,
    buoy_pair_to_step_range)


import math

class PlotCanvas(FigureCanvas):
    # Class variable to store current tile provider
    current_provider = ctx.providers.OpenStreetMap.Mapnik

    def __init__(self, parent=None, width=5, height=4, dpi=100):
        fig = Figure(figsize=(width, height), dpi=dpi)
        self.axes = fig.add_subplot(111)
        super().__init__(fig)
        self.setParent(parent)
        self.apply_dark_theme()
        self.hide_axes()

    def _calculate_zoom_level(self):
        """Calculate appropriate zoom level based on current axis extent."""
        xlim = self.axes.get_xlim()
        lon_extent = xlim[1] - xlim[0]
        # At zoom level z, 360 degrees spans 2^z tiles
        # Estimate: zoom = log2(360 / lon_extent)
        if lon_extent > 0:
            zoom = max(1, min(18, int(math.log2(360 / lon_extent))))
        else:
            zoom = 14
        return zoom

    def apply_dark_theme(self):
        self.figure.patch.set_facecolor('#2b2b2b')
        self.axes.set_facecolor('#2b2b2b')
        self.axes.tick_params(colors='white')
        self.axes.xaxis.label.set_color('white')
        self.axes.yaxis.label.set_color('white')
        self.axes.title.set_color('white')
        for spine in self.axes.spines.values():
            spine.set_edgecolor('white')

    def hide_axes(self):
        self.axes.set_xticks([])
        self.axes.set_yticks([])
        self.axes.set_xlabel('')
        self.axes.set_ylabel('')
        self.axes.set_frame_on(False)
        self.axes.grid(False)  # Remove gridlines
        # Remove all spines
        for spine in self.axes.spines.values():
            spine.set_visible(False)
        # Remove title for cleaner look
        self.axes.set_title('')
        # Adjust margins to fill the area
        self.figure.subplots_adjust(left=0, right=1, top=1, bottom=0, hspace=0, wspace=0)

    def zoom_in(self):
        """Zoom in by reducing the axis limits."""
        xlim = self.axes.get_xlim()
        ylim = self.axes.get_ylim()
        x_center = (xlim[0] + xlim[1]) / 2
        y_center = (ylim[0] + ylim[1]) / 2
        x_range = (xlim[1] - xlim[0]) * 0.8  # Zoom in by 20%
        y_range = (ylim[1] - ylim[0]) * 0.8
        self.axes.set_xlim(x_center - x_range/2, x_center + x_range/2)
        self.axes.set_ylim(y_center - y_range/2, y_center + y_range/2)
        self.add_basemap()
        self.draw()

    def zoom_out(self):
        """Zoom out by expanding the axis limits."""
        xlim = self.axes.get_xlim()
        ylim = self.axes.get_ylim()
        x_center = (xlim[0] + xlim[1]) / 2
        y_center = (ylim[0] + ylim[1]) / 2
        x_range = (xlim[1] - xlim[0]) * 1.25  # Zoom out by 25%
        y_range = (ylim[1] - ylim[0]) * 1.25
        self.axes.set_xlim(x_center - x_range/2, x_center + x_range/2)
        self.axes.set_ylim(y_center - y_range/2, y_center + y_range/2)
        self.add_basemap()
        self.draw()

    def reset_zoom(self):
        """Reset zoom to show all data with padding."""
        # Get all line data from the plot
        lons, lats = [], []
        for line in self.axes.get_lines():
            xdata, ydata = line.get_data()
            lons.extend(xdata)
            lats.extend(ydata)

        if lons and lats:
            # Calculate bounds with 10% padding
            lon_min, lon_max = min(lons), max(lons)
            lat_min, lat_max = min(lats), max(lats)
            lon_pad = (lon_max - lon_min) * 0.1
            lat_pad = (lat_max - lat_min) * 0.1
            self.axes.set_xlim(lon_min - lon_pad, lon_max + lon_pad)
            self.axes.set_ylim(lat_min - lat_pad, lat_max + lat_pad)
        else:
            self.axes.autoscale()

        self.add_basemap()
        self.draw()

    def add_basemap(self):
        """Add OpenStreetMap basemap background with dynamic zoom."""
        try:
            zoom = self._calculate_zoom_level()
            # Specify that axes are in EPSG:4326 (lat/lon) so contextily can handle the reprojection
            ctx.add_basemap(self.axes, source=PlotCanvas.current_provider, zoom=zoom, crs='EPSG:4326')
        except Exception as e:
            # If basemap fails, just continue without it
            print(f"Could not add basemap: {e}")


class MainWindow(QMainWindow):
    # Define consistent colors for each track configuration
    CONFIG_COLORS = {'Start': '#FF3333', 'Race': '#3333FF', 'Long': '#33FF33', 'Short': '#FFFF33'}

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("E1Tools Boat Racing")
        self.setMinimumSize(1200, 800)
        self.apply_dark_theme()
        self.track_data = get_sample_data()  # Start with sample data
        self.selected_points = []  # Track selected points for distance calculation
        self._setup_ui()
        self._create_menu_bar()

        # Initial plot
        self._plot_individual_configs()
        self.update_main_plot()
        self._update_racing_line_plot()
        self._update_qual_buoy_combos()

    def apply_dark_theme(self):
        palette = QPalette()
        palette.setColor(QPalette.ColorRole.Window, QColor(43, 43, 43))
        palette.setColor(QPalette.ColorRole.WindowText, Qt.GlobalColor.white)
        palette.setColor(QPalette.ColorRole.Base, QColor(30, 30, 30))
        palette.setColor(QPalette.ColorRole.AlternateBase, QColor(42, 42, 42))
        palette.setColor(QPalette.ColorRole.ToolTipBase, Qt.GlobalColor.white)
        palette.setColor(QPalette.ColorRole.ToolTipText, Qt.GlobalColor.white)
        palette.setColor(QPalette.ColorRole.Text, Qt.GlobalColor.white)
        palette.setColor(QPalette.ColorRole.Button, QColor(58, 58, 58))
        palette.setColor(QPalette.ColorRole.ButtonText, Qt.GlobalColor.white)
        palette.setColor(QPalette.ColorRole.BrightText, Qt.GlobalColor.red)
        palette.setColor(QPalette.ColorRole.Link, QColor(42, 130, 218))
        palette.setColor(QPalette.ColorRole.Highlight, QColor(42, 130, 218))
        palette.setColor(QPalette.ColorRole.HighlightedText, Qt.GlobalColor.black)
        self.setPalette(palette)
        self.setStyleSheet("""
            QTabWidget::pane { border: 1px solid #444; border-radius: 4px; }
            QTabBar::tab {
                background: #3a3a3a; color: #bbb;
                padding: 6px 18px; margin-right: 2px;
                border-top-left-radius: 4px; border-top-right-radius: 4px;
            }
            QTabBar::tab:selected { background: #2a82da; color: white; font-weight: bold; }
            QTabBar::tab:hover:!selected { background: #4a4a4a; }
            QGroupBox {
                border: 1px solid #505050; border-radius: 6px;
                margin-top: 10px; padding-top: 6px;
                font-weight: bold; color: #ccc; font-size: 10px;
            }
            QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; }
            QPushButton {
                background-color: #3a3a3a; color: #ddd;
                border: 1px solid #555; border-radius: 4px;
                padding: 4px 14px; min-height: 24px; font-size: 10px;
            }
            QPushButton:hover { background-color: #484848; border-color: #2a82da; color: white; }
            QPushButton:pressed { background-color: #2a82da; color: white; }
            QCheckBox { color: #ddd; spacing: 6px; font-size: 10px; }
            QCheckBox::indicator {
                width: 14px; height: 14px; border-radius: 3px;
                border: 1px solid #666; background: #2b2b2b;
            }
            QCheckBox::indicator:checked { background: #2a82da; border-color: #2a82da; }
            QComboBox {
                background: #3a3a3a; color: #ddd; border: 1px solid #555;
                border-radius: 4px; padding: 2px 8px; min-height: 24px; font-size: 10px;
            }
            QComboBox:hover { border-color: #2a82da; }
            QComboBox QAbstractItemView {
                background: #3a3a3a; color: #ddd;
                selection-background-color: #2a82da; border: 1px solid #555;
            }
            QTableWidget {
                gridline-color: #3a3a3a; background: #1e1e1e;
                alternate-background-color: #262626; color: #ddd;
                border: 1px solid #444; border-radius: 4px; font-size: 10px;
            }
            QHeaderView::section {
                background: #333; color: #aaa; padding: 4px 6px;
                border: none; border-bottom: 1px solid #505050;
                font-weight: bold; font-size: 9px;
            }
            QLabel { color: #ddd; }
            QMenuBar { background: #2b2b2b; color: #ccc; }
            QMenuBar::item:selected { background: #2a82da; }
            QMenu { background: #3a3a3a; color: #ddd; border: 1px solid #555; }
            QMenu::item:selected { background: #2a82da; }
            QScrollBar:vertical {
                background: #2b2b2b; width: 8px; border-radius: 4px; margin: 0;
            }
            QScrollBar::handle:vertical {
                background: #555; border-radius: 4px; min-height: 20px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
            QScrollBar:horizontal {
                background: #2b2b2b; height: 8px; border-radius: 4px; margin: 0;
            }
            QScrollBar::handle:horizontal {
                background: #555; border-radius: 4px; min-width: 20px;
            }
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }
        """)

    def _setup_ui(self) -> None:
        central = QWidget()
        root_layout = QVBoxLayout(central)

        # Create tab widget
        tabs = QTabWidget()

        # Tab 1: Track Layout
        tabs.addTab(self._create_track_layout_tab(), "Track Layout")

        # Tab 2: Racing Line
        tabs.addTab(self._create_racing_line_tab(), "Racing Line")

        # Tab 3: Lap Sim
        tabs.addTab(self._create_lap_sim_tab(), "Lap Sim")

        # Tab 4: Qualifying
        tabs.addTab(self._create_qualifying_tab(), "Qualifying")

        # Tab 5: Boost Map
        tabs.addTab(self._create_boost_map_tab(), "Boost Map")

        # Tab 5: Launches
        tabs.addTab(self._create_launches_tab(), "Launches")

        # Tab 6: Data Scrape
        tabs.addTab(self._create_data_scrape_tab(), "Data Scrape")

        root_layout.addWidget(tabs)
        self.setCentralWidget(central)

    def _create_track_layout_tab(self) -> QWidget:
        """Create the Track Layout tab content."""
        tab_widget = QWidget()
        layout = QVBoxLayout()

        central = QWidget()
        layout_inner = QVBoxLayout()

        # Create grid layout for panels (2 columns: left for individuals, right for main)
        grid_layout = QGridLayout()

        # Individual config panels (left column, stacked vertically)
        self.start_canvas = PlotCanvas(self, width=3, height=2.5)
        self.short_canvas = PlotCanvas(self, width=3, height=2.5)
        self.race_canvas = PlotCanvas(self, width=3, height=2.5)
        self.long_canvas = PlotCanvas(self, width=3, height=2.5)

        # Create distance tables for each config
        self.start_table = QTableWidget()
        self.short_table = QTableWidget()
        self.race_table = QTableWidget()
        self.long_table = QTableWidget()

        config_tables = {
            'Start': (self.start_canvas, self.start_table),
            'Short': (self.short_canvas, self.short_table),
            'Race': (self.race_canvas, self.race_table),
            'Long': (self.long_canvas, self.long_table)
        }

        # Setup each table with consistent formatting
        for config_name, (canvas, table) in config_tables.items():
            table.setColumnCount(3)
            table.setHorizontalHeaderLabels(["Buoy", "Leg (m)", "Cumulative (m)"])
            table.setMaximumWidth(280)
            table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            table.horizontalHeader().setStretchLastSection(False)
            table.setAlternatingRowColors(True)

        # Add individual panels with tables side-by-side
        for row, config_name in enumerate(['Start', 'Short', 'Race', 'Long']):
            canvas, table = config_tables[config_name]

            # Create horizontal layout for this row
            row_layout = QHBoxLayout()
            row_layout.addWidget(self._wrap_canvas(canvas, config_name), stretch=2)

            # Table wrapper with label
            table_wrapper = QVBoxLayout()
            table_label = QLabel(f"{config_name} Distances")
            accent = self.CONFIG_COLORS.get(config_name, '#aaa')
            table_label.setStyleSheet(f"font-weight: bold; font-size: 10px; color: {accent}; padding: 2px 0;")
            table_wrapper.addWidget(table_label)
            table_wrapper.addWidget(table)

            row_layout.addLayout(table_wrapper, stretch=1)
            grid_layout.addLayout(row_layout, row, 0)

        # Main overlay panel (right column, spans all rows)
        main_group = QGroupBox("All Configurations Overlay")
        main_layout = QVBoxLayout()

        # Toggle checkboxes and zoom controls
        toggle_layout = QHBoxLayout()
        self.start_check = QCheckBox("Start")
        self.race_check = QCheckBox("Race")
        self.long_check = QCheckBox("Long")
        self.short_check = QCheckBox("Short")

        self.start_check.setChecked(True)
        self.short_check.setChecked(True)
        self.race_check.setChecked(True)
        self.long_check.setChecked(True)

        toggle_layout.addWidget(self.start_check)
        toggle_layout.addWidget(self.short_check)
        toggle_layout.addWidget(self.race_check)
        toggle_layout.addWidget(self.long_check)
        toggle_layout.addStretch()

        # Zoom controls
        zoom_layout = QHBoxLayout()
        zoom_in_btn = QPushButton("Zoom In")
        zoom_out_btn = QPushButton("Zoom Out")
        reset_zoom_btn = QPushButton("Reset Zoom")

        zoom_layout.addWidget(zoom_in_btn)
        zoom_layout.addWidget(zoom_out_btn)
        zoom_layout.addWidget(reset_zoom_btn)
        zoom_layout.addStretch()

        # Tile provider selector
        provider_layout = QHBoxLayout()
        provider_layout.addWidget(QLabel("Map Provider:"))
        self.provider_combo = QComboBox()
        self.provider_combo.addItems(["OpenStreetMap", "OpenTopoMap", "Esri Satellite", "CartoDB"])
        self.provider_combo.currentTextChanged.connect(self._on_provider_changed)
        provider_layout.addWidget(self.provider_combo)
        provider_layout.addStretch()

        main_layout.addLayout(toggle_layout)
        main_layout.addLayout(zoom_layout)
        main_layout.addLayout(provider_layout)

        # Horizontal layout for plot and distance table
        plot_and_table_layout = QHBoxLayout()

        self.main_canvas = PlotCanvas(self, width=8, height=10)
        plot_and_table_layout.addWidget(self.main_canvas, stretch=3)

        # Distance table panel (right side)
        table_panel = QVBoxLayout()
        table_panel.addWidget(QLabel("Point-to-Point Distance\n(Click points on map):"))

        self.distance_table = QTableWidget()
        self.distance_table.setColumnCount(3)
        self.distance_table.setHorizontalHeaderLabels(["Buoy 1", "Buoy 2", "Distance (m)"])
        self.distance_table.setMaximumWidth(250)
        self.distance_table.setAlternatingRowColors(True)
        table_panel.addWidget(self.distance_table)
        table_panel.addStretch()

        plot_and_table_layout.addLayout(table_panel, stretch=1)

        main_layout.addLayout(plot_and_table_layout, stretch=1)

        # Connect zoom buttons after main_canvas is created
        zoom_in_btn.clicked.connect(self.main_canvas.zoom_in)
        zoom_out_btn.clicked.connect(self.main_canvas.zoom_out)
        reset_zoom_btn.clicked.connect(self.main_canvas.reset_zoom)

        # Connect click handler for point selection
        self.main_canvas.mpl_connect('button_press_event', self._on_canvas_click)

        main_group.setLayout(main_layout)
        grid_layout.addWidget(main_group, 0, 1, 4, 1)  # Span all 4 rows in column 1

        layout_inner.addLayout(grid_layout)
        tab_widget.setLayout(layout_inner)

        # Connect toggle signals
        self.start_check.stateChanged.connect(self.update_main_plot)
        self.short_check.stateChanged.connect(self.update_main_plot)
        self.race_check.stateChanged.connect(self.update_main_plot)
        self.long_check.stateChanged.connect(self.update_main_plot)

        # Update distance tables
        self._update_distance_tables()

        return tab_widget

    def _create_racing_line_tab(self) -> QWidget:
        """Racing Line tab — shows the theoretical optimal racing line per config."""
        tab = QWidget()
        outer = QVBoxLayout(tab)

        # ── Controls bar ──────────────────────────────────────────────────────
        controls = QHBoxLayout()

        controls.addWidget(QLabel("Show configs:"))
        self.rl_start_check = QCheckBox("Start")
        self.rl_race_check  = QCheckBox("Race")
        self.rl_long_check  = QCheckBox("Long")
        self.rl_short_check = QCheckBox("Short")
        for cb in (self.rl_start_check, self.rl_race_check, self.rl_long_check, self.rl_short_check):
            cb.setChecked(True)
            cb.stateChanged.connect(self._update_racing_line_plot)
            controls.addWidget(cb)

        controls.addSpacing(24)
        controls.addWidget(QLabel("Buoy clearance (m):"))
        self.rl_clearance_spin = QDoubleSpinBox()
        self.rl_clearance_spin.setRange(1.0, 50.0)
        self.rl_clearance_spin.setValue(8.0)
        self.rl_clearance_spin.setSingleStep(1.0)
        self.rl_clearance_spin.setFixedWidth(70)
        self.rl_clearance_spin.valueChanged.connect(self._update_racing_line_plot)
        controls.addWidget(self.rl_clearance_spin)

        controls.addStretch()

        # Zoom controls
        rl_zoom_in  = QPushButton("Zoom In")
        rl_zoom_out = QPushButton("Zoom Out")
        rl_zoom_rst = QPushButton("Reset Zoom")
        controls.addWidget(rl_zoom_in)
        controls.addWidget(rl_zoom_out)
        controls.addWidget(rl_zoom_rst)

        outer.addLayout(controls)

        # ── Main plot + info panel ─────────────────────────────────────────────
        plot_row = QHBoxLayout()

        self.rl_canvas = PlotCanvas(self, width=10, height=10)
        plot_row.addWidget(self.rl_canvas, stretch=4)

        rl_zoom_in.clicked.connect(self.rl_canvas.zoom_in)
        rl_zoom_out.clicked.connect(self.rl_canvas.zoom_out)
        rl_zoom_rst.clicked.connect(self.rl_canvas.reset_zoom)

        # Info panel
        info_group = QGroupBox("Racing Line Info")
        info_layout = QVBoxLayout(info_group)
        info_layout.setSpacing(6)

        self.rl_info_table = QTableWidget()
        self.rl_info_table.setColumnCount(2)
        self.rl_info_table.setHorizontalHeaderLabels(["Config", "Lap Length (m)"])
        self.rl_info_table.horizontalHeader().setStretchLastSection(True)
        self.rl_info_table.setAlternatingRowColors(True)
        self.rl_info_table.setMaximumWidth(260)
        self.rl_info_table.verticalHeader().setVisible(False)
        info_layout.addWidget(self.rl_info_table)

        legend_label = QLabel(
            "<b>Legend</b><br>"
            "── Track centreline (dashed)<br>"
            "── Racing line (solid)"
        )
        legend_label.setWordWrap(True)
        legend_label.setStyleSheet("color: #aaa; font-size: 10px; padding-top: 8px;")
        info_layout.addWidget(legend_label)
        info_layout.addStretch()

        plot_row.addWidget(info_group, stretch=1)
        outer.addLayout(plot_row, stretch=1)

        return tab

    def _update_racing_line_plot(self) -> None:
        """Recompute and redraw all racing lines on the Racing Line tab canvas."""
        ax = self.rl_canvas.axes
        ax.clear()
        self.rl_canvas.apply_dark_theme()
        self.rl_canvas.hide_axes()

        clearance = self.rl_clearance_spin.value()

        checkboxes = {
            'Start': self.rl_start_check,
            'Race':  self.rl_race_check,
            'Long':  self.rl_long_check,
            'Short': self.rl_short_check,
        }

        rows = []
        any_plotted = False

        for config_name, cb in checkboxes.items():
            if not cb.isChecked():
                continue
            if config_name not in self.track_data or not self.track_data[config_name]:
                continue

            config = self.track_data[config_name]
            color  = self.CONFIG_COLORS.get(config_name, 'cyan')

            # Track centreline (dashed, thinner)
            lats, lons = zip(*config.coordinates)
            ax.plot(lons, lats, '--', linewidth=1.5, color=color, alpha=0.45)

            # Buoy markers
            buoy_coords = config.coordinates[:-1]
            for (lat, lon), label in zip(buoy_coords, config.labels[:-1]):
                ax.plot(lon, lat, 'o', markersize=7, color=color, alpha=0.6)
                ax.text(lon, lat, label, fontsize=7, ha='right', va='bottom', color=color,
                        bbox=dict(boxstyle='round,pad=0.15', facecolor='#1e1e1e', alpha=0.7, edgecolor='none'))

            # Racing line (solid, bright)
            try:
                rl = compute_racing_line(config, clearance_m=clearance)
                rl_lats, rl_lons = zip(*rl)
                ax.plot(rl_lons, rl_lats, '-', linewidth=2.5, color=color, label=config_name)

                # Mark the common start/finish point on the racing line
                ax.plot(rl_lons[0], rl_lats[0], '*', markersize=12, color='white', zorder=5)

                length = racing_line_length_m(rl)
                rows.append((config_name, f"{length:.0f}"))
            except Exception as e:
                print(f"Racing line error for {config_name}: {e}")

            any_plotted = True

        ax.set_aspect('equal', adjustable='datalim')
        if any_plotted:
            ax.legend(facecolor='#2b2b2b', edgecolor='#555', labelcolor='white', fontsize=9)
            self.rl_canvas.add_basemap()

        self.rl_canvas.draw()

        # Update info table
        self.rl_info_table.setRowCount(len(rows))
        for i, (name, length) in enumerate(rows):
            color = self.CONFIG_COLORS.get(name, '#aaa')
            name_item = QTableWidgetItem(name)
            name_item.setForeground(QColor(color))
            self.rl_info_table.setItem(i, 0, name_item)
            self.rl_info_table.setItem(i, 1, QTableWidgetItem(length))
        self.rl_info_table.resizeColumnsToContents()

    def _create_lap_sim_tab(self) -> QWidget:
        """Create the Lap Sim tab."""
        self._sim_results: list[LapResult] = []
        self._sim_racing_lines: dict = {}
        self._sim_xaxis = 'time'
        self._sim_lap_checks: list[QCheckBox] = []

        tab = QWidget()
        outer = QHBoxLayout(tab)
        outer.setSpacing(8)

        # ── Left control panel ────────────────────────────────────────────────
        left = QWidget()
        left.setMinimumWidth(270)
        left.setMaximumWidth(300)
        left_layout = QVBoxLayout(left)
        left_layout.setSpacing(8)

        spin_style = "font-size: 13px; padding: 2px 4px; min-height: 28px;"
        label_style = "font-size: 11px; color: #ccc;"

        def _spin_row(label_text, spinbox):
            row = QHBoxLayout()
            lbl = QLabel(label_text)
            lbl.setStyleSheet(label_style)
            row.addWidget(lbl)
            row.addStretch()
            spinbox.setStyleSheet(spin_style)
            spinbox.setFixedWidth(80)
            row.addWidget(spinbox)
            return row

        # Race setup
        setup_group = QGroupBox("Race Setup")
        setup_form = QVBoxLayout(setup_group)
        setup_form.setSpacing(8)

        self.sim_num_laps = QSpinBox()
        self.sim_num_laps.setRange(1, 20)
        self.sim_num_laps.setValue(7)
        setup_form.addLayout(_spin_row("Number of laps:", self.sim_num_laps))

        self.sim_long_lap = QSpinBox()
        self.sim_long_lap.setRange(0, 20)
        self.sim_long_lap.setValue(0)
        self.sim_long_lap.setSpecialValueText("None")
        setup_form.addLayout(_spin_row("Long lap #:", self.sim_long_lap))

        self.sim_short_lap = QSpinBox()
        self.sim_short_lap.setRange(0, 20)
        self.sim_short_lap.setValue(0)
        self.sim_short_lap.setSpecialValueText("None")
        setup_form.addLayout(_spin_row("Short lap #:", self.sim_short_lap))

        left_layout.addWidget(setup_group)

        # Boost mode
        boost_group = QGroupBox("Boost Mode")
        boost_layout = QVBoxLayout(boost_group)
        boost_layout.setSpacing(6)
        self.sim_boost_none = QRadioButton("No Boost")
        self.sim_boost_straight = QRadioButton("Straights Only")
        self.sim_boost_none.setChecked(True)
        self.sim_boost_none.setStyleSheet(label_style)
        self.sim_boost_straight.setStyleSheet(label_style)
        self._boost_btn_group = QButtonGroup()
        self._boost_btn_group.addButton(self.sim_boost_none)
        self._boost_btn_group.addButton(self.sim_boost_straight)
        boost_layout.addWidget(self.sim_boost_none)
        boost_layout.addWidget(self.sim_boost_straight)
        left_layout.addWidget(boost_group)

        # Run button
        run_btn = QPushButton("Run Simulation")
        run_btn.setStyleSheet("font-weight: bold; font-size: 12px; min-height: 34px;")
        run_btn.clicked.connect(self._run_lap_sim)
        left_layout.addWidget(run_btn)

        # Visible laps toggles (populated after run)
        self._sim_laps_group = QGroupBox("Show Laps")
        self._sim_laps_inner = QVBoxLayout(self._sim_laps_group)
        self._sim_laps_inner.setSpacing(4)
        self._sim_laps_inner.addWidget(QLabel("Run simulation to populate"))
        left_layout.addWidget(self._sim_laps_group)

        # Results table
        results_group = QGroupBox("Lap Times")
        results_layout = QVBoxLayout(results_group)
        self.sim_results_table = QTableWidget()
        self.sim_results_table.setColumnCount(3)
        self.sim_results_table.setHorizontalHeaderLabels(["Lap", "Config", "Time (s)"])
        self.sim_results_table.horizontalHeader().setStretchLastSection(True)
        self.sim_results_table.verticalHeader().setVisible(False)
        self.sim_results_table.setAlternatingRowColors(True)
        self.sim_results_table.setMaximumHeight(200)
        results_layout.addWidget(self.sim_results_table)
        left_layout.addWidget(results_group)

        left_layout.addStretch()
        outer.addWidget(left)

        # ── Right plot panel ──────────────────────────────────────────────────
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setSpacing(6)

        # X-axis toggle
        xaxis_row = QHBoxLayout()
        xaxis_row.addWidget(QLabel("X-axis:"))
        self.sim_xtime_btn = QPushButton("vs Time")
        self.sim_xdist_btn = QPushButton("vs Distance")
        self.sim_xtime_btn.setCheckable(True)
        self.sim_xdist_btn.setCheckable(True)
        self.sim_xtime_btn.setChecked(True)
        self.sim_xtime_btn.clicked.connect(lambda: self._set_sim_xaxis('time'))
        self.sim_xdist_btn.clicked.connect(lambda: self._set_sim_xaxis('distance'))
        xaxis_row.addWidget(self.sim_xtime_btn)
        xaxis_row.addWidget(self.sim_xdist_btn)
        xaxis_row.addStretch()
        right_layout.addLayout(xaxis_row)

        # Sim canvas (two subplots)
        self.sim_fig = Figure(figsize=(9, 6), dpi=100)
        self.sim_fig.patch.set_facecolor('#2b2b2b')
        self.sim_ax_speed = self.sim_fig.add_subplot(2, 1, 1)
        self.sim_ax_boost = self.sim_fig.add_subplot(2, 1, 2, sharex=self.sim_ax_speed)
        self._style_sim_axes()
        self.sim_canvas = FigureCanvas(self.sim_fig)
        right_layout.addWidget(self.sim_canvas)

        outer.addWidget(right, stretch=1)
        return tab

    def _style_sim_axes(self):
        for ax in (self.sim_ax_speed, self.sim_ax_boost):
            ax.set_facecolor('#1e1e1e')
            ax.tick_params(colors='#aaa', labelsize=8)
            ax.xaxis.label.set_color('#aaa')
            ax.yaxis.label.set_color('#aaa')
            for spine in ax.spines.values():
                spine.set_edgecolor('#444')
            ax.grid(True, color='#333', linewidth=0.5)
        self.sim_ax_speed.set_ylabel('Speed (m/s)', fontsize=9, color='#aaa')
        self.sim_ax_boost.set_ylabel('Boost budget (s)', fontsize=9, color='#aaa')
        self.sim_fig.tight_layout(pad=1.5)

    def _run_lap_sim(self):
        if not self.track_data:
            return

        clearance = self.rl_clearance_spin.value()

        self._sim_racing_lines = {}
        for name, config in self.track_data.items():
            try:
                self._sim_racing_lines[name] = compute_racing_line(config, clearance_m=clearance)
            except Exception as e:
                print(f"Racing line error for {name}: {e}")

        if not self._sim_racing_lines:
            return

        num_laps = self.sim_num_laps.value()
        long_lap = self.sim_long_lap.value()
        short_lap = self.sim_short_lap.value()

        lap_sequence = []
        for lap in range(1, num_laps + 1):
            if lap == 1 and 'Start' in self._sim_racing_lines:
                lap_sequence.append('Start')
            elif long_lap > 0 and lap == long_lap and 'Long' in self._sim_racing_lines:
                lap_sequence.append('Long')
            elif short_lap > 0 and lap == short_lap and 'Short' in self._sim_racing_lines:
                lap_sequence.append('Short')
            elif 'Race' in self._sim_racing_lines:
                lap_sequence.append('Race')
            else:
                lap_sequence.append(next(iter(self._sim_racing_lines)))

        boost_mode = 'straights_only' if self.sim_boost_straight.isChecked() else 'none'
        self._sim_results = run_lap_sim(
            self._sim_racing_lines, lap_sequence, boost_mode=boost_mode)

        self._rebuild_lap_checks()
        self._draw_sim_plot()
        self._update_sim_results_table()
        self._update_boost_map()

    def _rebuild_lap_checks(self):
        # Clear old checkboxes
        while self._sim_laps_inner.count():
            item = self._sim_laps_inner.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._sim_lap_checks = []

        for r in self._sim_results:
            color = self.CONFIG_COLORS.get(r.config_name, '#aaa')
            cb = QCheckBox(f"Lap {r.lap_number}  ({r.config_name})  {r.lap_time:.1f}s")
            cb.setChecked(True)
            cb.setStyleSheet(f"color: {color}; font-size: 10px;")
            cb.stateChanged.connect(self._draw_sim_plot)
            self._sim_laps_inner.addWidget(cb)
            self._sim_lap_checks.append(cb)

    def _set_sim_xaxis(self, mode: str):
        self._sim_xaxis = mode
        self.sim_xtime_btn.setChecked(mode == 'time')
        self.sim_xdist_btn.setChecked(mode == 'distance')
        self._draw_sim_plot()

    def _draw_sim_plot(self):
        if not self._sim_results:
            return

        ax_s = self.sim_ax_speed
        ax_b = self.sim_ax_boost
        ax_s.clear()
        ax_b.clear()
        self._style_sim_axes()

        use_time = self._sim_xaxis == 'time'
        xlabel = 'Time (s)' if use_time else 'Distance (m)'

        for i, result in enumerate(self._sim_results):
            if i < len(self._sim_lap_checks) and not self._sim_lap_checks[i].isChecked():
                continue
            color = self.CONFIG_COLORS.get(result.config_name, '#aaa')
            x = result.elapsed_time if use_time else result.distance
            label = f"Lap {result.lap_number} ({result.config_name})"

            ax_s.plot(x, result.speed, color=color, linewidth=1.5, label=label)

            boost_arr = np.array(result.boost_active)
            x_arr = np.array(x)
            spd_arr = np.array(result.speed)
            if boost_arr.any():
                ax_s.fill_between(x_arr, spd_arr, where=boost_arr,
                                  color='#ffaa00', alpha=0.35, linewidth=0)

            ax_b.plot(x, result.boost_available, color=color, linewidth=1.2)

        ax_s.set_ylabel('Speed (m/s)', fontsize=9, color='#aaa')
        ax_b.set_ylabel('Boost budget (s)', fontsize=9, color='#aaa')
        ax_b.set_xlabel(xlabel, fontsize=9, color='#aaa')
        ax_s.legend(facecolor='#2b2b2b', edgecolor='#555', labelcolor='white',
                    fontsize=8, loc='lower right')
        self.sim_fig.tight_layout(pad=1.5)
        self.sim_canvas.draw()

    def _update_sim_results_table(self):
        self.sim_results_table.setRowCount(len(self._sim_results))
        for i, r in enumerate(self._sim_results):
            color = self.CONFIG_COLORS.get(r.config_name, '#aaa')
            lap_item = QTableWidgetItem(str(r.lap_number))
            cfg_item = QTableWidgetItem(r.config_name)
            cfg_item.setForeground(QColor(color))
            time_item = QTableWidgetItem(f"{r.lap_time:.1f}")
            self.sim_results_table.setItem(i, 0, lap_item)
            self.sim_results_table.setItem(i, 1, cfg_item)
            self.sim_results_table.setItem(i, 2, time_item)
        self.sim_results_table.resizeColumnsToContents()

    # ── Qualifying tab ────────────────────────────────────────────────────────

    def _create_qualifying_tab(self) -> QWidget:
        """Single-lap qualifying simulation — Race config, timed from start line."""
        self._qual_baseline: QualifyingResult | None = None
        self._qual_boosted:  QualifyingResult | None = None
        self._qual_xaxis = 'time'
        self._qual_zones: list[tuple[str, str]] = []  # list of (from_buoy, to_buoy)
        self._qual_racing_line: list | None = None

        tab = QWidget()
        outer = QHBoxLayout(tab)
        outer.setSpacing(8)

        # ── Left controls ────────────────────────────────────────────────────
        left = QWidget()
        left.setMinimumWidth(270)
        left.setMaximumWidth(310)
        left_layout = QVBoxLayout(left)
        left_layout.setSpacing(10)

        spin_style = "font-size: 13px; padding: 2px 4px; min-height: 28px;"
        label_style = "font-size: 11px; color: #ccc;"

        def _spin_row(lbl_text, widget):
            row = QHBoxLayout()
            lbl = QLabel(lbl_text)
            lbl.setStyleSheet(label_style)
            row.addWidget(lbl)
            row.addStretch()
            widget.setStyleSheet(spin_style)
            widget.setFixedWidth(95)
            row.addWidget(widget)
            return row

        # ── Qualifying setup ─────────────────────────────────────────────────
        setup_group = QGroupBox("Qualifying Setup")
        setup_form = QVBoxLayout(setup_group)
        setup_form.setSpacing(8)

        self.qual_dist_spin = QDoubleSpinBox()
        self.qual_dist_spin.setRange(10.0, 500.0)
        self.qual_dist_spin.setValue(100.0)
        self.qual_dist_spin.setSuffix(" m")
        self.qual_dist_spin.setSingleStep(10.0)
        setup_form.addLayout(_spin_row("Distance behind start:", self.qual_dist_spin))

        self.qual_speed_spin = QDoubleSpinBox()
        self.qual_speed_spin.setRange(1.0, 20.0)
        self.qual_speed_spin.setValue(8.0)
        self.qual_speed_spin.setSuffix(" m/s")
        self.qual_speed_spin.setSingleStep(0.5)
        setup_form.addLayout(_spin_row("Starting speed:", self.qual_speed_spin))

        left_layout.addWidget(setup_group)

        # ── Boost strategy ───────────────────────────────────────────────────
        boost_group = QGroupBox("Boost Strategy")
        boost_form = QVBoxLayout(boost_group)
        boost_form.setSpacing(8)

        offset_note = QLabel("Negative = before start line\nPositive = after start line")
        offset_note.setStyleSheet("color: #777; font-size: 9px;")
        boost_form.addWidget(offset_note)

        self.qual_offset_spin = QDoubleSpinBox()
        self.qual_offset_spin.setRange(-10.0, 30.0)
        self.qual_offset_spin.setValue(0.0)
        self.qual_offset_spin.setSuffix(" s")
        self.qual_offset_spin.setSingleStep(0.5)
        boost_form.addLayout(_spin_row("Boost start offset:", self.qual_offset_spin))

        self.qual_mindur_spin = QDoubleSpinBox()
        self.qual_mindur_spin.setRange(0.5, 20.0)
        self.qual_mindur_spin.setValue(3.0)
        self.qual_mindur_spin.setSuffix(" s")
        self.qual_mindur_spin.setSingleStep(0.5)
        boost_form.addLayout(_spin_row("Min boost duration:", self.qual_mindur_spin))

        left_layout.addWidget(boost_group)

        # ── Priority boost zones ─────────────────────────────────────────────
        zones_group = QGroupBox("Priority Boost Zones")
        zones_layout = QVBoxLayout(zones_group)
        zones_layout.setSpacing(6)

        zones_note = QLabel("Boost is used in these zones first,\nthen remaining budget on straights.")
        zones_note.setStyleSheet("color: #777; font-size: 9px;")
        zones_layout.addWidget(zones_note)

        zone_sel_row = QHBoxLayout()
        zone_sel_row.addWidget(QLabel("From:"))
        self.qual_zone_from = QComboBox()
        self.qual_zone_from.setMinimumWidth(55)
        zone_sel_row.addWidget(self.qual_zone_from)
        zone_sel_row.addWidget(QLabel("To:"))
        self.qual_zone_to = QComboBox()
        self.qual_zone_to.setMinimumWidth(55)
        zone_sel_row.addWidget(self.qual_zone_to)
        zones_layout.addLayout(zone_sel_row)

        zone_btn_row = QHBoxLayout()
        add_zone_btn = QPushButton("Add Zone")
        add_zone_btn.clicked.connect(self._add_priority_zone)
        remove_zone_btn = QPushButton("Remove")
        remove_zone_btn.clicked.connect(self._remove_priority_zone)
        zone_btn_row.addWidget(add_zone_btn)
        zone_btn_row.addWidget(remove_zone_btn)
        zones_layout.addLayout(zone_btn_row)

        self.qual_zones_list = QListWidget()
        self.qual_zones_list.setMaximumHeight(80)
        self.qual_zones_list.setStyleSheet(
            "background: #1e1e1e; color: #ffcc00; font-size: 10px; border: 1px solid #444;")
        zones_layout.addWidget(self.qual_zones_list)

        left_layout.addWidget(zones_group)

        # ── Run buttons ──────────────────────────────────────────────────────
        run_btn = QPushButton("Run Baseline (No Boost)")
        run_btn.setStyleSheet("font-weight: bold; font-size: 11px; min-height: 32px;")
        run_btn.clicked.connect(self._run_qualifying_baseline)
        left_layout.addWidget(run_btn)

        boost_btn = QPushButton("Optimise Boost Strategy")
        boost_btn.setStyleSheet(
            "font-weight: bold; font-size: 11px; min-height: 32px;"
            "background-color: #3a3000; border-color: #aa8800; color: #ffcc00;"
        )
        boost_btn.clicked.connect(self._run_qualifying_boost)
        left_layout.addWidget(boost_btn)

        # ── Results display ──────────────────────────────────────────────────
        result_group = QGroupBox("Results")
        result_layout = QVBoxLayout(result_group)
        result_layout.setSpacing(4)

        self.qual_baseline_label = QLabel("—")
        self.qual_baseline_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qual_baseline_label.setStyleSheet(
            "font-size: 28px; font-weight: bold; color: #2a82da; padding: 6px 0;")
        bl_sub = QLabel("no boost")
        bl_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bl_sub.setStyleSheet("color: #666; font-size: 9px;")

        self.qual_boosted_label = QLabel("—")
        self.qual_boosted_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qual_boosted_label.setStyleSheet(
            "font-size: 28px; font-weight: bold; color: #ffcc00; padding: 6px 0;")
        bo_sub = QLabel("with optimised boost")
        bo_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bo_sub.setStyleSheet("color: #666; font-size: 9px;")

        self.qual_delta_label = QLabel("")
        self.qual_delta_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qual_delta_label.setStyleSheet(
            "font-size: 14px; font-weight: bold; color: #44cc44; padding: 2px 0;")

        result_layout.addWidget(self.qual_baseline_label)
        result_layout.addWidget(bl_sub)
        result_layout.addWidget(self.qual_boosted_label)
        result_layout.addWidget(bo_sub)
        result_layout.addWidget(self.qual_delta_label)
        left_layout.addWidget(result_group)

        left_layout.addStretch()
        outer.addWidget(left)

        # ── Right panel: speed/boost plots + GPS boost map ───────────────────
        right = QWidget()
        right_outer = QHBoxLayout(right)
        right_outer.setSpacing(6)
        right_outer.setContentsMargins(0, 0, 0, 0)

        # Speed/boost plots (left of right panel)
        plots_widget = QWidget()
        right_layout = QVBoxLayout(plots_widget)
        right_layout.setSpacing(6)
        right_layout.setContentsMargins(0, 0, 0, 0)

        xaxis_row = QHBoxLayout()
        xaxis_row.addWidget(QLabel("X-axis:"))
        self.qual_xtime_btn = QPushButton("vs Time")
        self.qual_xdist_btn = QPushButton("vs Distance")
        self.qual_xtime_btn.setCheckable(True)
        self.qual_xdist_btn.setCheckable(True)
        self.qual_xtime_btn.setChecked(True)
        self.qual_xtime_btn.clicked.connect(lambda: self._set_qual_xaxis('time'))
        self.qual_xdist_btn.clicked.connect(lambda: self._set_qual_xaxis('distance'))
        xaxis_row.addWidget(self.qual_xtime_btn)
        xaxis_row.addWidget(self.qual_xdist_btn)
        xaxis_row.addStretch()
        right_layout.addLayout(xaxis_row)

        self.qual_fig = Figure(figsize=(7, 6), dpi=100)
        self.qual_fig.patch.set_facecolor('#2b2b2b')
        self.qual_ax_speed = self.qual_fig.add_subplot(2, 1, 1)
        self.qual_ax_boost = self.qual_fig.add_subplot(2, 1, 2, sharex=self.qual_ax_speed)
        self._style_qual_axes()
        self.qual_canvas = FigureCanvas(self.qual_fig)
        right_layout.addWidget(self.qual_canvas)

        right_outer.addWidget(plots_widget, stretch=3)

        # GPS boost map (right of right panel)
        bmap_widget = QWidget()
        bmap_layout = QVBoxLayout(bmap_widget)
        bmap_layout.setSpacing(4)
        bmap_layout.setContentsMargins(0, 0, 0, 0)

        bmap_legend = QHBoxLayout()
        bmap_on = QLabel("● Boost ON")
        bmap_on.setStyleSheet("color: #ffaa00; font-size: 10px; font-weight: bold;")
        bmap_off = QLabel("● Boost OFF")
        bmap_off.setStyleSheet("color: #4488ff; font-size: 10px;")
        bmap_legend.addWidget(bmap_on)
        bmap_legend.addWidget(bmap_off)
        bmap_legend.addStretch()
        bmap_layout.addLayout(bmap_legend)

        self.qual_bmap_canvas = PlotCanvas(self, width=4, height=6)
        bmap_layout.addWidget(self.qual_bmap_canvas)

        right_outer.addWidget(bmap_widget, stretch=2)

        outer.addWidget(right, stretch=1)
        return tab

    def _update_qual_buoy_combos(self) -> None:
        """Populate From/To buoy combos from the Race track config."""
        self.qual_zone_from.clear()
        self.qual_zone_to.clear()
        if 'Race' not in self.track_data or not self.track_data['Race']:
            return
        config = self.track_data['Race']
        labels = config.labels[:-1]  # exclude closing duplicate
        self.qual_zone_from.addItems(labels)
        self.qual_zone_to.addItems(labels)
        if len(labels) > 1:
            self.qual_zone_to.setCurrentIndex(1)

    def _add_priority_zone(self) -> None:
        from_buoy = self.qual_zone_from.currentText()
        to_buoy   = self.qual_zone_to.currentText()
        if not from_buoy or not to_buoy or from_buoy == to_buoy:
            return
        pair = (from_buoy, to_buoy)
        if pair in self._qual_zones:
            return
        self._qual_zones.append(pair)
        self.qual_zones_list.addItem(f"{from_buoy} → {to_buoy}")

    def _remove_priority_zone(self) -> None:
        row = self.qual_zones_list.currentRow()
        if row < 0 or row >= len(self._qual_zones):
            return
        self._qual_zones.pop(row)
        self.qual_zones_list.takeItem(row)

    def _get_priority_step_ranges(
        self,
        racing_line: list,
        start_line_idx: int,
    ) -> list[tuple[int, int]]:
        """Convert stored buoy-pair zones to sim step ranges."""
        if not self._qual_zones or 'Race' not in self.track_data:
            return []
        config = self.track_data['Race']
        labels = config.labels[:-1]
        coords = config.coordinates[:-1]
        buoy_map = {lbl: latlon for lbl, latlon in zip(labels, coords)}

        ranges = []
        for from_buoy, to_buoy in self._qual_zones:
            if from_buoy not in buoy_map or to_buoy not in buoy_map:
                continue
            s, e = buoy_pair_to_step_range(
                racing_line, buoy_map[from_buoy], buoy_map[to_buoy], start_line_idx)
            ranges.append((s, e))
        return ranges

    def _style_qual_axes(self):
        for ax in (self.qual_ax_speed, self.qual_ax_boost):
            ax.set_facecolor('#1e1e1e')
            ax.tick_params(colors='#aaa', labelsize=8)
            ax.xaxis.label.set_color('#aaa')
            ax.yaxis.label.set_color('#aaa')
            for spine in ax.spines.values():
                spine.set_edgecolor('#444')
            ax.grid(True, color='#333', linewidth=0.5)
        self.qual_ax_speed.set_ylabel('Speed (m/s)', fontsize=9, color='#aaa')
        self.qual_ax_boost.set_ylabel('Boost budget (s)', fontsize=9, color='#aaa')
        self.qual_fig.tight_layout(pad=1.5)

    def _get_qual_racing_line(self):
        if not self.track_data or 'Race' not in self.track_data:
            QMessageBox.warning(self, "No Data", "Load a track file with a Race configuration first.")
            return None
        try:
            return compute_racing_line(self.track_data['Race'],
                                       clearance_m=self.rl_clearance_spin.value())
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not compute racing line:\n{e}")
            return None

    def _run_qualifying_baseline(self):
        rl = self._get_qual_racing_line()
        if rl is None:
            return
        try:
            self._qual_baseline = run_qualifying_sim(
                rl, self.qual_dist_spin.value(), self.qual_speed_spin.value())
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Simulation failed:\n{e}")
            return
        self._qual_boosted = None
        self._qual_racing_line = rl
        self._update_qual_labels()
        self._draw_qualifying_plot()
        self._draw_qual_boost_map()

    def _run_qualifying_boost(self):
        rl = self._get_qual_racing_line()
        if rl is None:
            return
        try:
            # Run a quick baseline first to get start_line_idx for zone mapping
            baseline_ref = run_qualifying_sim(
                rl, self.qual_dist_spin.value(), self.qual_speed_spin.value())
            priority_ranges = self._get_priority_step_ranges(rl, baseline_ref.start_line_idx)

            self._qual_baseline, self._qual_boosted = optimize_qualifying_boost(
                rl,
                self.qual_dist_spin.value(),
                self.qual_speed_spin.value(),
                self.qual_offset_spin.value(),
                self.qual_mindur_spin.value(),
                priority_ranges=priority_ranges if priority_ranges else None,
            )
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Optimisation failed:\n{e}")
            return
        self._qual_racing_line = rl
        self._update_qual_labels()
        self._draw_qualifying_plot()
        self._draw_qual_boost_map()

    def _fmt_time(self, t: float) -> str:
        mins = int(t // 60)
        secs = t % 60
        return f"{mins}:{secs:05.2f}" if mins else f"{secs:.2f} s"

    def _update_qual_labels(self):
        if self._qual_baseline:
            self.qual_baseline_label.setText(self._fmt_time(self._qual_baseline.qualifying_time))
        if self._qual_boosted:
            self.qual_boosted_label.setText(self._fmt_time(self._qual_boosted.qualifying_time))
            delta = self._qual_baseline.qualifying_time - self._qual_boosted.qualifying_time
            sign = "−" if delta >= 0 else "+"
            self.qual_delta_label.setText(f"{sign}{abs(delta):.2f} s")
            self.qual_delta_label.setStyleSheet(
                f"font-size: 14px; font-weight: bold; padding: 2px 0;"
                f"color: {'#44cc44' if delta >= 0 else '#ff5555'};")
        else:
            self.qual_boosted_label.setText("—")
            self.qual_delta_label.setText("")

    def _set_qual_xaxis(self, mode: str):
        self._qual_xaxis = mode
        self.qual_xtime_btn.setChecked(mode == 'time')
        self.qual_xdist_btn.setChecked(mode == 'distance')
        self._draw_qualifying_plot()

    def _draw_qualifying_plot(self):
        if not self._qual_baseline:
            return

        ax_s = self.qual_ax_speed
        ax_b = self.qual_ax_boost
        ax_s.clear()
        ax_b.clear()
        self._style_qual_axes()

        use_time = self._qual_xaxis == 'time'
        xlabel = 'Time relative to start line (s)' if use_time else 'Distance from start line (m)'

        def _plot_result(r: QualifyingResult, color: str, label: str, lw: float):
            raw_x = np.array(r.time_from_mill if use_time else r.dist_from_mill)
            sl    = r.start_line_idx
            origin = raw_x[sl] if 0 <= sl < len(raw_x) else 0.0
            x   = raw_x - origin
            spd = np.array(r.speed)
            bav = np.array(r.boost_available)
            bon = np.array(r.boost_active)

            if sl > 0:
                ax_s.plot(x[:sl + 1], spd[:sl + 1],
                          color='#555', linewidth=1.2, linestyle='--')

            ax_s.plot(x[sl:], spd[sl:], color=color, linewidth=lw, label=label)

            if bon.any():
                ax_s.fill_between(x, spd, where=bon,
                                  color='#ffaa00', alpha=0.28, linewidth=0)

            ax_b.plot(x[sl:], bav[sl:], color=color, linewidth=1.4, label=label)

        _plot_result(self._qual_baseline, '#2a82da', 'No boost', 1.8)

        if self._qual_boosted:
            _plot_result(self._qual_boosted, '#ffcc00', 'Optimised boost', 2.2)

        # Start/finish marker
        ax_s.axvline(0, color='#ff4444', linewidth=1.5, linestyle='--', label='Start / Finish')
        ax_b.axvline(0, color='#ff4444', linewidth=1.5, linestyle='--')

        # Buoy markers on x-axis
        self._add_qual_buoy_markers(ax_s, ax_b, use_time)

        ax_s.set_ylabel('Speed (m/s)', fontsize=9, color='#aaa')
        ax_b.set_ylabel('Boost budget (s)', fontsize=9, color='#aaa')
        ax_b.set_xlabel(xlabel, fontsize=9, color='#aaa')
        ax_s.legend(facecolor='#2b2b2b', edgecolor='#555', labelcolor='white', fontsize=8)
        ax_b.legend(facecolor='#2b2b2b', edgecolor='#555', labelcolor='white', fontsize=8)
        self.qual_fig.tight_layout(pad=1.5)
        self.qual_canvas.draw()

    def _add_qual_buoy_markers(self, ax_s, ax_b, use_time: bool) -> None:
        """Draw vertical buoy-crossing lines on the qualifying speed and boost axes."""
        if not self._qual_racing_line or 'Race' not in self.track_data:
            return
        ref = self._qual_baseline
        if not ref:
            return

        config = self.track_data['Race']
        rl_arr = np.array(self._qual_racing_line)
        raw_x  = np.array(ref.time_from_mill if use_time else ref.dist_from_mill)
        sl     = ref.start_line_idx
        n      = len(raw_x)
        origin = raw_x[sl] if 0 <= sl < n else 0.0

        for latlon, label in zip(config.coordinates[:-1], config.labels[:-1]):
            k    = int(np.argmin(np.linalg.norm(rl_arr - np.array(latlon), axis=1)))
            step = sl + k
            if step >= n:
                continue
            x_pos = raw_x[step] - origin
            for ax in (ax_s, ax_b):
                ax.axvline(x_pos, color='#ffffff', linewidth=0.6,
                           linestyle=':', alpha=0.4)
            # Label on speed plot using xaxis transform (x=data, y=axes fraction)
            ax_s.text(x_pos, 1.0, f' {label}',
                      transform=ax_s.get_xaxis_transform(),
                      rotation=90, fontsize=7, color='#aaa',
                      va='top', ha='left')

    def _draw_qual_boost_map(self) -> None:
        """Draw the qualifying GPS boost map canvas."""
        result = self._qual_boosted if self._qual_boosted else self._qual_baseline
        if not result or not self._qual_racing_line:
            return

        rl  = self._qual_racing_line
        ax  = self.qual_bmap_canvas.axes
        ax.clear()
        self.qual_bmap_canvas.apply_dark_theme()
        self.qual_bmap_canvas.hide_axes()

        lats  = [pt[0] for pt in rl]
        lons  = [pt[1] for pt in rl]
        boost = result.boost_active
        sl    = result.start_line_idx
        n_rl  = len(rl)

        for k in range(n_rl - 1):
            step     = sl + k
            is_boost = (step < len(boost) and bool(boost[step])) if self._qual_boosted else False
            color    = '#ffaa00' if is_boost else '#4488ff'
            ax.plot([lons[k], lons[k + 1]], [lats[k], lats[k + 1]],
                    color=color, linewidth=3, solid_capstyle='round')

        # Buoy markers
        if 'Race' in self.track_data:
            config = self.track_data['Race']
            for (lat, lon), label in zip(config.coordinates[:-1], config.labels[:-1]):
                ax.plot(lon, lat, 'o', markersize=6, color='white', alpha=0.8, zorder=5)
                ax.text(lon, lat, f' {label}', fontsize=7, ha='left', va='bottom',
                        color='white',
                        bbox=dict(boxstyle='round,pad=0.15', facecolor='#1e1e1e',
                                  alpha=0.7, edgecolor='none'))

        # Start/finish star
        ax.plot(lons[0], lats[0], '*', markersize=14, color='white', zorder=6)

        ax.set_aspect('equal', adjustable='datalim')
        self.qual_bmap_canvas.add_basemap()
        self.qual_bmap_canvas.draw()

    # ── Boost Map tab ─────────────────────────────────────────────────────────

    def _create_boost_map_tab(self) -> QWidget:
        """GPS map showing boost-on vs boost-off segments per lap."""
        tab = QWidget()
        outer = QHBoxLayout(tab)

        # Left controls
        left = QWidget()
        left.setMinimumWidth(200)
        left.setMaximumWidth(230)
        left_layout = QVBoxLayout(left)
        left_layout.setSpacing(8)

        ctrl_group = QGroupBox("Display")
        ctrl_layout = QVBoxLayout(ctrl_group)
        ctrl_layout.addWidget(QLabel("Lap to display:"))
        self.bmap_lap_combo = QComboBox()
        self.bmap_lap_combo.addItem("— run sim first —")
        self.bmap_lap_combo.currentIndexChanged.connect(self._update_boost_map)
        ctrl_layout.addWidget(self.bmap_lap_combo)
        left_layout.addWidget(ctrl_group)

        legend_group = QGroupBox("Legend")
        leg_layout = QVBoxLayout(legend_group)
        boost_lbl = QLabel("● Boost ON")
        boost_lbl.setStyleSheet("color: #ffaa00; font-size: 11px; font-weight: bold;")
        no_boost_lbl = QLabel("● Boost OFF")
        no_boost_lbl.setStyleSheet("color: #4488ff; font-size: 11px;")
        leg_layout.addWidget(boost_lbl)
        leg_layout.addWidget(no_boost_lbl)
        left_layout.addWidget(legend_group)

        left_layout.addStretch()
        outer.addWidget(left)

        # Map canvas
        self.bmap_canvas = PlotCanvas(self, width=10, height=10)
        outer.addWidget(self.bmap_canvas, stretch=1)

        return tab

    def _update_boost_map(self):
        if not self._sim_results or not self._sim_racing_lines:
            return

        # Sync combo box with available results
        combo = self.bmap_lap_combo
        combo.blockSignals(True)
        current_idx = combo.currentIndex()
        combo.clear()
        for r in self._sim_results:
            combo.addItem(f"Lap {r.lap_number} — {r.config_name}")
        if current_idx < combo.count():
            combo.setCurrentIndex(max(0, current_idx))
        combo.blockSignals(False)

        idx = combo.currentIndex()
        if idx < 0 or idx >= len(self._sim_results):
            return

        result = self._sim_results[idx]
        rl = self._sim_racing_lines.get(result.config_name)
        if not rl:
            return

        ax = self.bmap_canvas.axes
        ax.clear()
        self.bmap_canvas.apply_dark_theme()
        self.bmap_canvas.hide_axes()

        lats = [pt[0] for pt in rl]
        lons = [pt[1] for pt in rl]
        boost = result.boost_active
        n_seg = min(len(boost), len(lats) - 1)

        for i in range(n_seg):
            color = '#ffaa00' if boost[i] else '#4488ff'
            ax.plot([lons[i], lons[i + 1]], [lats[i], lats[i + 1]],
                    color=color, linewidth=3, solid_capstyle='round')

        # Buoy markers
        config = self.track_data.get(result.config_name)
        if config:
            for (lat, lon), label in zip(config.coordinates[:-1], config.labels[:-1]):
                ax.plot(lon, lat, 'o', markersize=7, color='white', alpha=0.7, zorder=5)
                ax.text(lon, lat, label, fontsize=7, ha='right', va='bottom', color='white',
                        bbox=dict(boxstyle='round,pad=0.15', facecolor='#1e1e1e',
                                  alpha=0.7, edgecolor='none'))

        # Start/finish star
        ax.plot(lons[0], lats[0], '*', markersize=14, color='white', zorder=6)

        ax.set_aspect('equal', adjustable='datalim')
        self.bmap_canvas.add_basemap()
        self.bmap_canvas.draw()

    def _create_launches_tab(self) -> QWidget:
        """Create the Launches tab (placeholder)."""
        tab_widget = QWidget()
        layout = QVBoxLayout()
        layout.addWidget(QLabel("Race Launches — Coming Soon"))
        layout.addStretch()
        tab_widget.setLayout(layout)
        return tab_widget

    def _create_data_scrape_tab(self) -> QWidget:
        """Create the Data Scrape tab (placeholder)."""
        tab_widget = QWidget()
        layout = QVBoxLayout()
        layout.addWidget(QLabel("Data Scraping — Coming Soon"))
        layout.addStretch()
        tab_widget.setLayout(layout)
        return tab_widget

    def _create_menu_bar(self):
        menubar = self.menuBar()

        # File menu
        file_menu = menubar.addMenu('File')

        open_action = QAction('Open Track File...', self)
        open_action.triggered.connect(self.load_track_file)
        file_menu.addAction(open_action)

    def load_track_file(self):
        file_dialog = QFileDialog(self)
        file_dialog.setNameFilter("Excel files (*.xlsx *.xls)")
        file_dialog.setDirectory(str(Path(__file__).parent.parent.parent.parent / "data"))

        if file_dialog.exec():
            file_path = file_dialog.selectedFiles()[0]
            try:
                self.track_data = load_track_data(file_path)
                self._plot_individual_configs()
                self.update_main_plot()
                self._update_distance_tables()
                self._update_racing_line_plot()
                self._update_qual_buoy_combos()
                self.setWindowTitle(f"E1Tools Boat Racing - {Path(file_path).name}")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to load track file:\n{str(e)}")

    def _on_provider_changed(self, provider_name: str):
        """Update the tile provider and refresh plots."""
        provider_map = {
            "OpenStreetMap": ctx.providers.OpenStreetMap.Mapnik,
            "OpenTopoMap": ctx.providers.OpenTopoMap,
            "Esri Satellite": ctx.providers.Esri.WorldImagery,
            "CartoDB": ctx.providers.CartoDB.Positron,
        }
        PlotCanvas.current_provider = provider_map.get(provider_name, ctx.providers.OpenStreetMap.Mapnik)
        # Refresh all plots
        self._plot_individual_configs()
        self.update_main_plot()

    def _wrap_canvas(self, canvas, title):
        group = QGroupBox(title)
        layout = QVBoxLayout()
        layout.addWidget(canvas)
        group.setLayout(layout)
        return group

    def _plot_individual_configs(self):
        canvases = {
            'Start': self.start_canvas,
            'Race': self.race_canvas,
            'Long': self.long_canvas,
            'Short': self.short_canvas
        }

        for config_name, canvas in canvases.items():
            canvas.axes.clear()
            if config_name in self.track_data and self.track_data[config_name]:
                config = self.track_data[config_name]
                lats, lons = zip(*config.coordinates)
                color = self.CONFIG_COLORS.get(config_name, 'cyan')
                canvas.axes.plot(lons, lats, 'o-', markersize=8, linewidth=2, color=color)

                # Add buoy labels (exclude the closing point which is duplicate)
                for (lat, lon), label in zip(config.coordinates[:-1], config.labels[:-1]):
                    canvas.axes.text(lon, lat, label, fontsize=8, ha='right', va='bottom',
                                   bbox=dict(boxstyle='round,pad=0.2', facecolor='white', alpha=0.8))

            canvas.axes.set_aspect('equal', adjustable='datalim')  # Fill section while maintaining 1:1 ratio
            canvas.add_basemap()
            canvas.draw()

    def update_main_plot(self):
        self.main_canvas.axes.clear()
        checkboxes = {
            'Start': self.start_check,
            'Race': self.race_check,
            'Long': self.long_check,
            'Short': self.short_check
        }

        for config_name, checkbox in checkboxes.items():
            if checkbox.isChecked() and config_name in self.track_data and self.track_data[config_name]:
                config = self.track_data[config_name]
                lats, lons = zip(*config.coordinates)
                color = self.CONFIG_COLORS.get(config_name, 'cyan')
                self.main_canvas.axes.plot(lons, lats, 'o-', markersize=10, linewidth=4,
                                        color=color, label=config_name)

                # Add buoy labels (exclude the closing point which is duplicate)
                for (lat, lon), label in zip(config.coordinates[:-1], config.labels[:-1]):
                    self.main_canvas.axes.text(lon, lat, label, fontsize=8, ha='right', va='bottom',
                                             bbox=dict(boxstyle='round,pad=0.2', facecolor='white', alpha=0.8))

        self.main_canvas.axes.set_aspect('equal', adjustable='datalim')  # Fill section while maintaining 1:1 ratio
        if any(checkbox.isChecked() for checkbox in checkboxes.values()):
            self.main_canvas.axes.legend()
        self.main_canvas.add_basemap()
        self.main_canvas.draw()

    def _on_canvas_click(self, event):
        """Handle canvas click to select buoys for distance calculation."""
        if event.inaxes != self.main_canvas.axes or event.xdata is None or event.ydata is None:
            return

        # Find nearest buoy to click
        clicked_lon, clicked_lat = event.xdata, event.ydata
        nearest_buoy = None
        nearest_distance = float('inf')

        for config in self.track_data.values():
            for i, (lat, lon) in enumerate(config.coordinates[:-1]):  # Exclude closing point
                dist = ((lon - clicked_lon) ** 2 + (lat - clicked_lat) ** 2) ** 0.5
                if dist < nearest_distance:
                    nearest_distance = dist
                    nearest_buoy = (config.labels[i], lat, lon, config)

        if nearest_buoy and nearest_distance < 0.01:  # Within threshold
            buoy_name = nearest_buoy[0]
            if len(self.selected_points) < 2:
                self.selected_points.append(nearest_buoy)
            else:
                self.selected_points = [nearest_buoy]

            if len(self.selected_points) == 2:
                self._calculate_and_display_distance()

    def _calculate_and_display_distance(self):
        """Calculate distance between selected points following the track."""
        if len(self.selected_points) != 2:
            return

        buoy1_name, lat1, lon1, config1 = self.selected_points[0]
        buoy2_name, lat2, lon2, config2 = self.selected_points[1]

        # Must be on same track
        if config1 != config2:
            self.distance_table.setRowCount(1)
            self.distance_table.setItem(0, 0, QTableWidgetItem(buoy1_name))
            self.distance_table.setItem(0, 1, QTableWidgetItem(buoy2_name))
            self.distance_table.setItem(0, 2, QTableWidgetItem("Different tracks"))
            return

        # Find indices in the track
        labels = config1.labels[:-1]
        coords = config1.coordinates[:-1]
        try:
            idx1 = labels.index(buoy1_name)
            idx2 = labels.index(buoy2_name)
        except ValueError:
            return

        # Calculate distance following track (shortest path)
        if idx1 == idx2:
            distance = 0.0
        elif idx1 < idx2:
            distance = sum(self._haversine(coords[i], coords[i + 1]) for i in range(idx1, idx2))
        else:
            distance = sum(self._haversine(coords[i], coords[i + 1]) for i in range(idx2, idx1))

        # Display in table
        self.distance_table.setRowCount(1)
        self.distance_table.setItem(0, 0, QTableWidgetItem(buoy1_name))
        self.distance_table.setItem(0, 1, QTableWidgetItem(buoy2_name))
        self.distance_table.setItem(0, 2, QTableWidgetItem(f"{distance:.2f}"))

    def _update_distance_tables(self):
        """Update the distance tables for each track configuration."""
        config_tables = {
            'Start': self.start_table,
            'Short': self.short_table,
            'Race': self.race_table,
            'Long': self.long_table
        }

        for config_name, table in config_tables.items():
            if config_name not in self.track_data or not self.track_data[config_name]:
                table.setRowCount(0)
                continue

            config = self.track_data[config_name]
            coords = config.coordinates[:-1]  # Exclude closing point
            labels = config.labels[:-1]

            table.setRowCount(len(labels))
            cumulative = 0.0

            for i, (label, coord) in enumerate(zip(labels, coords)):
                # Calculate leg distance to next buoy (or back to start if last)
                next_idx = (i + 1) % len(coords)
                next_coord = coords[next_idx]
                leg_dist = self._haversine(coord, next_coord)
                cumulative += leg_dist

                # Populate row
                table.setItem(i, 0, QTableWidgetItem(label))
                table.setItem(i, 1, QTableWidgetItem(f"{leg_dist:.1f}"))
                table.setItem(i, 2, QTableWidgetItem(f"{cumulative:.1f}"))

            # Resize columns to content
            table.resizeColumnsToContents()
            # Set min widths for readability
            table.setColumnWidth(0, 60)
            table.setColumnWidth(1, 70)
            table.setColumnWidth(2, 90)

    @staticmethod
    def _haversine(coord1, coord2):
        """Calculate distance in metres between two lat/lon coordinates."""
        import math
        lat1, lon1 = coord1
        lat2, lon2 = coord2
        R = 6_371_000
        phi1, phi2 = math.radians(lat1), math.radians(lat2)
        dphi = math.radians(lat2 - lat1)
        dlambda = math.radians(lon2 - lon1)
        a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
        return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
