from typing import Dict, List, Tuple, NamedTuple, Optional
import pandas as pd


class TrackConfig(NamedTuple):
    coordinates: List[Tuple[float, float]]
    labels: List[str]
    sides: List[str]           # 'P' = leave to port, 'S' = leave to starboard
    offsets: List[Optional[float]]  # per-buoy clearance override in metres; None = use global


def ddm_to_decimal(degrees: float, minutes: float, direction: str) -> float:
    """Convert degrees decimal minutes to decimal degrees."""
    decimal = degrees + (minutes / 60.0)
    if direction in ['S', 'W']:
        decimal = -decimal
    return decimal


def load_track_data(file_path: str) -> Dict[str, TrackConfig]:
    """Load track configurations from Excel file.

    Sheet 1: buoy definitions — columns: Marker, Side, Offset (m), Lat Deg, Lat Min, Lon Deg, Lon Min
             Side:      'P' (leave to port) or 'S' (leave to starboard).
             Offset (m): optional per-buoy clearance override. Leave blank to use the global value.
    Sheet 2: track sequences — each column is a config name, rows are buoy names in order.
    """
    df_buoys = pd.read_excel(file_path, sheet_name=0, header=1)

    buoys: Dict[str, Tuple[float, float]] = {}
    buoy_sides: Dict[str, str] = {}
    buoy_offsets: Dict[str, Optional[float]] = {}

    # Detect whether the optional Offset column is present (7 columns vs 6)
    has_offset_col = len(df_buoys.columns) >= 7

    for _, row in df_buoys.iterrows():
        marker = row.iloc[0]
        side = str(row.iloc[1]).strip().upper() if pd.notna(row.iloc[1]) else 'P'

        if has_offset_col:
            raw_offset = row.iloc[2]
            offset: Optional[float] = float(raw_offset) if pd.notna(raw_offset) else None
            lat = ddm_to_decimal(float(row.iloc[3]), float(row.iloc[4]), 'N')
            lon = ddm_to_decimal(float(row.iloc[5]), float(row.iloc[6]), 'E')
        else:
            offset = None
            lat = ddm_to_decimal(float(row.iloc[2]), float(row.iloc[3]), 'N')
            lon = ddm_to_decimal(float(row.iloc[4]), float(row.iloc[5]), 'E')

        buoys[marker] = (lat, lon)
        buoy_sides[marker] = side if side in ('P', 'S') else 'P'
        buoy_offsets[marker] = offset

    df_configs = pd.read_excel(file_path, sheet_name=1)

    configs: Dict[str, TrackConfig] = {}
    for col in df_configs.columns:
        markers = df_configs[col].dropna().tolist()
        coords  = [buoys[m]         for m in markers if m in buoys]
        sides   = [buoy_sides.get(m, 'P')    for m in markers if m in buoys]
        offsets = [buoy_offsets.get(m, None) for m in markers if m in buoys]

        if coords:
            coords.append(coords[0])
            markers.append(markers[0])
            sides.append(sides[0])
            offsets.append(offsets[0])

        configs[col] = TrackConfig(coordinates=coords, labels=markers,
                                   sides=sides, offsets=offsets)

    return configs


def get_sample_data() -> Dict[str, TrackConfig]:
    """Return sample data for testing."""
    return {
        'Start': TrackConfig(
            coordinates=[(45.8447, 9.08225), (45.8412, 9.08017), (45.8408, 9.08142),
                         (45.8408, 9.08158), (45.8447, 9.08225)],
            labels=['P1', 'P2', 'P3', 'P4', 'P1'],
            sides=['P', 'P', 'P', 'P', 'P'],
            offsets=[None, None, None, None, None],
        ),
        'Race': TrackConfig(
            coordinates=[(45.8447, 9.08225), (45.8412, 9.08017), (45.8412, 9.08017),
                         (45.8408, 9.08142), (45.8408, 9.08158), (45.8447, 9.08225)],
            labels=['P1', 'P2', 'P3', 'P4', 'P5', 'P1'],
            sides=['P', 'P', 'P', 'P', 'P', 'P'],
            offsets=[None, None, None, None, None, None],
        ),
        'Long': TrackConfig(
            coordinates=[(45.8447, 9.08225), (45.8412, 9.08017), (45.8412, 9.08017),
                         (45.8408, 9.08142), (45.8408, 9.08158), (45.8447, 9.08225)],
            labels=['P1', 'P2', 'P3', 'P4', 'P5', 'P1'],
            sides=['P', 'P', 'P', 'P', 'P', 'P'],
            offsets=[None, None, None, None, None, None],
        ),
        'Short': TrackConfig(
            coordinates=[(45.8447, 9.08225), (45.8412, 9.08017), (45.8412, 9.08017),
                         (45.8408, 9.08142), (45.8408, 9.08158), (45.8447, 9.08225)],
            labels=['P1', 'P2', 'P3', 'P4', 'P5', 'P1'],
            sides=['P', 'P', 'P', 'P', 'P', 'P'],
            offsets=[None, None, None, None, None, None],
        ),
    }
