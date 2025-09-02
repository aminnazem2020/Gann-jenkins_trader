import sys
import pandas as pd
import matplotlib.dates as mdates
import mplfinance as mpf
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QFileDialog,
    QPushButton, QLabel, QInputDialog, QGridLayout, QHBoxLayout, QCheckBox, QLineEdit, QMessageBox, QMenuBar, QToolBar, QMenu, QStatusBar
)
from PySide6.QtGui import QAction
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.backends.backend_qtagg import NavigationToolbar2QT as NavigationToolbar
from matplotlib.figure import Figure
import numpy as np
import re

# ----------------------------
# Start application
# ----------------------------
app = QApplication(sys.argv)

# ----------------------------
# Global variables for data and state
# ----------------------------
price_data = None
planet_data = None
fig, ax, ax2 = None, None, None
canvas = None
main_layout = None
window = None

planet_checkboxes = {}
aspect_checkboxes = {}
geocentric_trend_cb = None
heliocentric_trend_cb = None
geocentric_lat_trend_cb = None
heliocentric_lat_trend_cb = None
convert_lat_cb = None
price_unit_input = None
target_price_input = None
orb_input = None
latitude_aspects_cb = None

# New global variables for crosshair
crosshair_vlines = []
crosshair_hlines = []
crosshair_text = {}

# ----------------------------
# Data Loading and Filtering
# ----------------------------
def load_planetary_data():
    global planet_data
    try:
        planet_csv = "planetary_data.csv"
        planet_data = pd.read_csv(planet_csv)
        planet_data.columns = planet_data.columns.str.strip().str.replace(' ', '_').str.lower()
        
        if 'date' not in planet_data.columns:
            raise KeyError("The 'date' column was not found in the planetary data file.")
        
        planet_data['date'] = pd.to_datetime(planet_data['date'], errors='coerce')
        planet_data.dropna(subset=['date'], inplace=True)
        if planet_data.empty:
            raise ValueError("Planetary data is empty or has no valid dates.")
        planet_data.set_index('date', inplace=True)
        
        planet_cols_to_convert = [col for col in planet_data.columns if re.match(r'(geo|helio).*', col)]
        for col in planet_cols_to_convert:
            planet_data[col] = pd.to_numeric(planet_data[col], errors='coerce')
        planet_data.dropna(how='all', subset=planet_cols_to_convert, inplace=True)
        
        for col in planet_cols_to_convert:
            if 'lat' not in col:
                if not planet_data[planet_data[col] < 0].empty:
                    planet_data.loc[planet_data[col] < 0, col] += 360
    
    except Exception as e:
        QMessageBox.critical(window, "Error", f"Error processing planetary data: {e}\n\nPlease ensure 'planetary_data.csv' is in the same directory.")
        sys.exit(1)

def open_price_file():
    global price_data, planet_data, window
    
    file_dialog = QFileDialog()
    file_dialog.setWindowTitle("Select Price CSV File")
    file_dialog.setNameFilter("CSV Files (*.csv)")
    price_csv, _ = file_dialog.getOpenFileName(window)
    
    if not price_csv:
        return
    
    days, ok = QInputDialog.getInt(window, "Price Data", "Enter number of days to display:", 200, 1, 10000)
    if not ok:
        return
    
    try:
        price_data = pd.read_csv(price_csv)
        price_data.columns = price_data.columns.str.strip().str.replace(' ', '_').str.lower()
        
        if 'date' not in price_data.columns:
            raise KeyError("The 'date' column was not found in the price data file.")
        
        price_data['date'] = pd.to_datetime(price_data['date'], errors='coerce')
        price_data.dropna(subset=['date'], inplace=True)
        if price_data.empty:
            raise ValueError("Price data file is empty or has no valid dates.")
        price_data.set_index('date', inplace=True)
        
        price_cols = ['close', 'open', 'high', 'low']
        for col in price_cols:
            if col in price_data.columns:
                price_data[col] = pd.to_numeric(price_data[col], errors='coerce')
        
        price_data.dropna(subset=['close', 'open', 'high', 'low'], how='all', inplace=True)
        
        price_data = price_data.loc[price_data.index >= (pd.Timestamp.today() - pd.Timedelta(days=days))]
        if price_data.empty:
             raise ValueError("No price data found in the selected date range.")
    
    except Exception as e:
        QMessageBox.critical(window, "Error", f"Error loading price data: {e}")
        return
        
    common_dates = price_data.index.intersection(planet_data.index)
    if common_dates.empty:
        QMessageBox.critical(window, "Error", "No overlapping dates found between the price and planetary data.")
        return
        
    price_data = price_data.loc[common_dates].copy()
    planet_data = planet_data.loc[common_dates].copy()
    
    if price_data.empty or planet_data.empty:
        QMessageBox.critical(window, "Error", "Dataframes are empty after filtering for common dates. Please check your data ranges.")
        return

    update_chart()

# ----------------------------
# GUI Setup and Drawing
# ----------------------------
def setup_gui():
    global window, main_layout, fig, canvas, ax, ax2
    global planet_checkboxes, aspect_checkboxes, geocentric_trend_cb, heliocentric_trend_cb, geocentric_lat_trend_cb, heliocentric_lat_trend_cb, convert_lat_cb, price_unit_input, target_price_input, orb_input, latitude_aspects_cb
    
    window = QMainWindow()
    window.setWindowTitle("Price + Aspect Overlay")
    window.resize(1200, 700)
    
    # --- Menu Bar ---
    menu_bar = window.menuBar()
    file_menu = menu_bar.addMenu("File")
    open_action = QAction("Open...", window)
    open_action.triggered.connect(open_price_file)
    file_menu.addAction(open_action)

    # --- Tool Bar ---
    toolbar = QToolBar("Main Toolbar")
    window.addToolBar(toolbar)
    toolbar.addAction(open_action)

    # --- Status Bar ---
    status_bar = QStatusBar()
    window.setStatusBar(status_bar)

    central_widget = QWidget()
    main_layout = QVBoxLayout()
    central_widget.setLayout(main_layout)
    window.setCentralWidget(central_widget)

    fig = Figure()
    ax = fig.add_subplot(111)
    ax2 = ax.twinx()
    
    canvas = FigureCanvas(fig)
    main_layout.addWidget(canvas)
    
    chart_toolbar = NavigationToolbar(canvas, window)
    main_layout.addWidget(chart_toolbar)

    control_grid_layout = QGridLayout()
    
    # Row 0: Planet Checkboxes
    control_grid_layout.addWidget(QLabel("Planets:"), 0, 0)
    planet_row_layout = QHBoxLayout()
    all_planets = ['Sun', 'Moon', 'Mercury', 'Venus', 'Mars', 'Jupiter', 'Saturn', 'Uranus', 'Neptune', 'Pluto']
    for p in all_planets:
        cb = QCheckBox(p)
        cb.setChecked(True)
        planet_checkboxes[p] = cb
        planet_row_layout.addWidget(cb)
    control_grid_layout.addLayout(planet_row_layout, 0, 1, 1, 6)

    # Row 1: Aspects & Orb
    control_grid_layout.addWidget(QLabel("Aspects:"), 1, 0)
    aspect_row_layout = QHBoxLayout()
    aspects = [0, 90, 120, 180]
    for a in aspects:
        cb = QCheckBox(str(a))
        cb.setChecked(True)
        aspect_checkboxes[a] = cb
        aspect_row_layout.addWidget(cb)
    control_grid_layout.addLayout(aspect_row_layout, 1, 1)

    latitude_aspects_cb = QCheckBox("Latitude")
    latitude_aspects_cb.setChecked(False)
    control_grid_layout.addWidget(latitude_aspects_cb, 1, 2)
    
    control_grid_layout.addWidget(QLabel("Orb:"), 1, 3)
    orb_input = QLineEdit("3.0")
    control_grid_layout.addWidget(orb_input, 1, 4)

    # Row 2: Trendlines & Price Settings
    control_grid_layout.addWidget(QLabel("Longitude Trendlines:"), 2, 0)
    geocentric_trend_cb = QCheckBox("Geocentric")
    geocentric_trend_cb.setChecked(True)
    control_grid_layout.addWidget(geocentric_trend_cb, 2, 1)
    
    heliocentric_trend_cb = QCheckBox("Heliocentric")
    heliocentric_trend_cb.setChecked(True)
    control_grid_layout.addWidget(heliocentric_trend_cb, 2, 2)
    
    control_grid_layout.addWidget(QLabel("Latitude Trendlines:"), 2, 3)
    geocentric_lat_trend_cb = QCheckBox("Geocentric")
    geocentric_lat_trend_cb.setChecked(False)
    control_grid_layout.addWidget(geocentric_lat_trend_cb, 2, 4)
    
    heliocentric_lat_trend_cb = QCheckBox("Heliocentric")
    heliocentric_lat_trend_cb.setChecked(False)
    control_grid_layout.addWidget(heliocentric_lat_trend_cb, 2, 5)
    
    convert_lat_cb = QCheckBox("Convert Lat")
    convert_lat_cb.setChecked(False)
    control_grid_layout.addWidget(convert_lat_cb, 2, 6)
    
    control_grid_layout.addWidget(QLabel("Price Unit:"), 2, 7)
    price_unit_input = QLineEdit("1.0")
    control_grid_layout.addWidget(price_unit_input, 2, 8)
    
    control_grid_layout.addWidget(QLabel("Target Price:"), 2, 9)
    target_price_input = QLineEdit("3333.0")
    control_grid_layout.addWidget(target_price_input, 2, 10)
    
    # Row 3: Main Buttons
    button_row_layout = QHBoxLayout()
    draw_btn = QPushButton("Draw")
    button_row_layout.addWidget(draw_btn)
    
    check_all_btn = QPushButton("Check All")
    check_all_btn.clicked.connect(lambda: toggle_all_checkboxes(True))
    button_row_layout.addWidget(check_all_btn)
    
    uncheck_all_btn = QPushButton("Uncheck All")
    uncheck_all_btn.clicked.connect(lambda: toggle_all_checkboxes(False))
    button_row_layout.addWidget(uncheck_all_btn)

    control_grid_layout.addLayout(button_row_layout, 3, 0, 1, 11)
    
    main_layout.addLayout(control_grid_layout)
    
    draw_btn.clicked.connect(lambda: update_chart())

def toggle_all_checkboxes(checked):
    """
    Sets the state of all checkboxes to either checked or unchecked.
    """
    for cb in planet_checkboxes.values():
        cb.setChecked(checked)
    for cb in aspect_checkboxes.values():
        cb.setChecked(checked)
    geocentric_trend_cb.setChecked(checked)
    heliocentric_trend_cb.setChecked(checked)
    geocentric_lat_trend_cb.setChecked(checked)
    heliocentric_lat_trend_cb.setChecked(checked)
    convert_lat_cb.setChecked(checked)
    latitude_aspects_cb.setChecked(checked)

# --- CORRECTED MOUSE FUNCTION ---
def on_mouse_move(event):
    global fig, ax, crosshair_vlines, crosshair_hlines, crosshair_text, price_data

    # Check if the mouse is inside the plot axes
    if not event.inaxes or price_data is None or price_data.empty:
        # Clear crosshair if mouse moves out of the plot area
        for line in crosshair_vlines + crosshair_hlines:
            line.remove()
        crosshair_vlines.clear()
        crosshair_hlines.clear()
        for text_obj in crosshair_text.values():
            text_obj.remove()
        crosshair_text.clear()
        fig.canvas.draw_idle()
        return

    # Clear previous crosshair lines and text before drawing new ones
    for line in crosshair_vlines + crosshair_hlines:
        line.remove()
    crosshair_vlines.clear()
    crosshair_hlines.clear()

    for text_obj in crosshair_text.values():
        text_obj.remove()
    crosshair_text.clear()

    x_data = event.xdata
    y_data = event.ydata
    
    # Draw new crosshair lines that track the mouse position
    v_line = ax.axvline(x=x_data, color='gray', linestyle=':', linewidth=1)
    h_line = ax.axhline(y=y_data, color='gray', linestyle=':', linewidth=1)
    
    crosshair_vlines.append(v_line)
    crosshair_hlines.append(h_line)
    
    try:
        price_column = None
        if 'close' in price_data.columns:
            price_column = 'close'
        elif 'adj_close' in price_data.columns:
            price_column = 'adj_close'
        elif 'open' in price_data.columns:
            price_column = 'open'

        if price_column:
            # Find the closest date to the cursor's x-position
            closest_date_index = np.argmin(np.abs(mdates.date2num(price_data.index.to_numpy()) - x_data))
            
            closest_date_value = price_data.index[closest_date_index]
            # Get the price corresponding to that closest date
            closest_price_value = price_data.loc[closest_date_value, price_column]

            date_str = closest_date_value.strftime('%Y-%m-%d')
            price_str = f'{closest_price_value:.2f}' # Display the price from the data

            # Add text labels for date and price on the axes
            crosshair_text['date'] = ax.text(x_data, 1.05, date_str, transform=ax.get_xaxis_transform(), ha='center', va='bottom', fontsize=8, color='black', bbox=dict(facecolor='white', edgecolor='none', boxstyle='round,pad=0.2', alpha=0.7))
            
            crosshair_text['price'] = ax.text(1.05, closest_price_value, price_str, transform=ax.get_yaxis_transform(), ha='left', va='center', fontsize=8, color='black', bbox=dict(facecolor='white', edgecolor='none', boxstyle='round,pad=0.2', alpha=0.7))

    except Exception as e:
        # In case of an error, we just print it and continue without the labels
        pass

    fig.canvas.draw_idle()

def update_chart():
    global fig, ax, ax2, price_unit_input, planet_checkboxes, aspect_checkboxes, geocentric_trend_cb, heliocentric_trend_cb, geocentric_lat_trend_cb, heliocentric_lat_trend_cb, convert_lat_cb, target_price_input, orb_input, latitude_aspects_cb, price_data, planet_data
    
    if price_data is None or price_data.empty:
        ax.clear()
        ax.set_title("No price data loaded. Use 'File > Open...' to load a file.")
        ax.set_xlabel("")
        ax.set_ylabel("")
        canvas.draw()
        return

    ax.clear()
    ax2.clear()
    
    try:
        price_unit = float(price_unit_input.text())
        target_price = float(target_price_input.text())
        orb = float(orb_input.text())
    except ValueError:
        price_unit = 1.0
        target_price = 0.0
        orb = 3.0
        QMessageBox.warning(window, "Invalid Input", "Inputs must be numbers. Using default values.")
        price_unit_input.setText(str(price_unit))
        target_price_input.setText(str(target_price))
        orb_input.setText(str(orb))

    price_column = None
    if 'close' in price_data.columns:
        price_column = 'close'
    elif 'adj_close' in price_data.columns:
        price_column = 'adj_close'
    elif 'open' in price_data.columns:
        price_column = 'open'

    if price_column is None:
        QMessageBox.critical(window, "Error", "Could not find a suitable price column ('close', 'adj_close', or 'open').")
        return
        
    ax.plot(price_data.index, price_data[price_column], color='gold', label=f'{price_column}')
        
    ax.set_title("Price Chart with Aspect Overlay")
    ax.set_xlabel("Date")
    ax.set_ylabel("Price")
    # Corrected the syntax error in this line
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d'))
    fig.autofmt_xdate()
    
    selected_planets = [p for p, cb in planet_checkboxes.items() if cb.isChecked()]
    selected_aspects = [a for a, cb in aspect_checkboxes.items() if cb.isChecked()]
    
    available_geo = [p for p in selected_planets if f'geo_{p.lower()}' in planet_data.columns]
    available_helio = [p for p in selected_planets if f'helio_{p.lower()}' in planet_data.columns]
    
    for date, row in planet_data.iterrows():
        # Longitude Aspects
        for i, p1 in enumerate(available_geo):
            for p2 in available_geo[i+1:]:
                geo_angle = abs(row[f'geo_{p1.lower()}'] - row[f'geo_{p2.lower()}']) % 360
                if geo_angle > 180: geo_angle = 360 - geo_angle
                if any(abs(geo_angle - asp) <= orb for asp in selected_aspects):
                    ax2.axvline(date, color='blue', alpha=0.35, linewidth=1.1)
                    
        for i, p1 in enumerate(available_helio):
            for p2 in available_helio[i+1:]:
                helio_angle = abs(row[f'helio_{p1.lower()}'] - row[f'helio_{p2.lower()}']) % 360
                if helio_angle > 180: helio_angle = 360 - helio_angle
                if any(abs(helio_angle - asp) <= orb for asp in selected_aspects):
                    ax2.axvline(date, color='orange', alpha=0.35, linewidth=1.1, linestyle='--')
        
        # Latitude Aspects
        if latitude_aspects_cb.isChecked():
            for i, p1 in enumerate(available_geo):
                for p2 in available_geo[i+1:]:
                    geo_lat_angle = abs(row[f'geo_{p1.lower()}_lat'] - row[f'geo_{p2.lower()}_lat'])
                    if any(abs(geo_lat_angle - asp) <= orb for asp in selected_aspects):
                        ax2.axvline(date, color='green', alpha=0.35, linewidth=1.1, linestyle=':')

    # --- DRAW LONGITUDE TREND LINES ---
    if geocentric_trend_cb.isChecked():
        for planet_name in available_geo:
            lons = planet_data[f'geo_{planet_name.lower()}'].values
            
            start_lon = lons[-1]
            if np.isnan(start_lon):
                continue
            
            start_price = start_lon * price_unit
            offset_cycles = round((target_price - start_price) / (360 * price_unit))
            
            prices = (lons + offset_cycles * 360) * price_unit
            ax.plot(price_data.index, prices, label=f'Geo {planet_name}', linestyle='--', alpha=0.7)

    if heliocentric_trend_cb.isChecked():
        for planet_name in available_helio:
            lons = planet_data[f'helio_{planet_name.lower()}'].values
            
            start_lon = lons[-1]
            if np.isnan(start_lon):
                continue
            
            start_price = start_lon * price_unit
            offset_cycles = round((target_price - start_price) / (360 * price_unit))

            prices = (lons + offset_cycles * 360) * price_unit
            ax.plot(price_data.index, prices, label=f'Helio {planet_name}', linestyle=':', alpha=0.7)

    # --- DRAW LATITUDE TREND LINES ---
    if geocentric_lat_trend_cb.isChecked():
        for planet_name in available_geo:
            lat_col_name = f'geo_{planet_name.lower()}_lat'
            if lat_col_name in planet_data.columns:
                lats = planet_data[lat_col_name].values
                
                if convert_lat_cb.isChecked():
                    lats_converted = np.round(np.abs(lats) * 100) + 360
                    start_lon = lats_converted[-1]
                    if np.isnan(start_lon):
                        continue
                    
                    start_price = start_lon * price_unit
                    offset_cycles = round((target_price - start_price) / (360 * price_unit))
                    prices = (lats_converted + offset_cycles * 360) * price_unit
                    ax.plot(price_data.index, prices, label=f'Geo {planet_name} Lat', linestyle='--', alpha=0.7)
                else:
                    prices = lats * price_unit
                    ax.plot(price_data.index, prices, label=f'Geo {planet_name} Lat', linestyle='--', alpha=0.7)

    if heliocentric_lat_trend_cb.isChecked():
        for planet_name in available_helio:
            lat_col_name = f'helio_{planet_name.lower()}_lat'
            if lat_col_name in planet_data.columns:
                lats = planet_data[lat_col_name].values
                
                if convert_lat_cb.isChecked():
                    lats_converted = np.round(np.abs(lats) * 100) + 360
                    start_lon = lats_converted[-1]
                    if np.isnan(start_lon):
                        continue
                    
                    start_price = start_lon * price_unit
                    offset_cycles = round((target_price - start_price) / (360 * price_unit))
                    prices = (lats_converted + offset_cycles * 360) * price_unit
                    ax.plot(price_data.index, prices, label=f'Helio {planet_name} Lat', linestyle=':', alpha=0.7)
                else:
                    prices = lats * price_unit
                    ax.plot(price_data.index, prices, label=f'Helio {planet_name} Lat', linestyle=':', alpha=0.7)

    ax.legend(loc='best')
    ax2.get_yaxis().set_visible(False)
    ax2.patch.set_visible(False)
    ax2.set_zorder(ax.get_zorder() + 1)
    
    canvas.draw()

    # --- Connect mouse motion event to the new function ---
    fig.canvas.mpl_connect('motion_notify_event', on_mouse_move)
    
if __name__ == "__main__":
    load_planetary_data()
    setup_gui()
    update_chart()
    window.show()
    sys.exit(app.exec())