"""OSGB36 grid (easting/northing, metres) -> WGS84 lat/lon. Pure stdlib.

place_name_mapping_os.csv stores OSGB36 NORTHING in its 'latitude' column and
EASTING in its 'longitude' column. Conversion: inverse Transverse Mercator on
the Airy 1830 ellipsoid -> OSGB36 lat/lon -> geocentric cartesian ->
7-parameter Helmert transform -> WGS84(GRS80) lat/lon.

Check: Westminster E=530162, N=179670 -> approx lat 51.500, lon -0.126.
Accuracy of the Helmert approach is ~5 m, ample for mapping.
"""

from __future__ import annotations

import math

# Airy 1830 (OSGB36)
_A_AIRY = 6377563.396
_B_AIRY = 6356256.909
# GRS80 / WGS84
_A_GRS = 6378137.000
_B_GRS = 6356752.3141

# National Grid projection constants
_F0 = 0.9996012717
_LAT0 = math.radians(49.0)
_LON0 = math.radians(-2.0)
_N0 = -100000.0
_E0 = 400000.0

# Helmert OSGB36 -> WGS84 (OS standard values)
_TX, _TY, _TZ = 446.448, -125.157, 542.060
_S = 20.4894e-6  # scale (ppm)
_RX = math.radians(0.1502 / 3600.0)
_RY = math.radians(0.2470 / 3600.0)
_RZ = math.radians(0.8421 / 3600.0)


def _en_to_osgb36_latlon(E: float, N: float) -> tuple[float, float]:
    a, b = _A_AIRY, _B_AIRY
    e2 = 1 - (b * b) / (a * a)
    n = (a - b) / (a + b)

    lat = _LAT0
    M = 0.0
    while True:
        lat = (N - _N0 - M) / (a * _F0) + lat
        Ma = (1 + n + 1.25 * n**2 + 1.25 * n**3) * (lat - _LAT0)
        Mb = (3 * n + 3 * n**2 + 2.625 * n**3) * math.sin(lat - _LAT0) * math.cos(lat + _LAT0)
        Mc = (1.875 * n**2 + 1.875 * n**3) * math.sin(2 * (lat - _LAT0)) * math.cos(2 * (lat + _LAT0))
        Md = (35.0 / 24.0) * n**3 * math.sin(3 * (lat - _LAT0)) * math.cos(3 * (lat + _LAT0))
        M = b * _F0 * (Ma - Mb + Mc - Md)
        if abs(N - _N0 - M) < 1e-5:
            break

    sin_lat = math.sin(lat)
    cos_lat = math.cos(lat)
    tan_lat = math.tan(lat)
    nu = a * _F0 / math.sqrt(1 - e2 * sin_lat**2)
    rho = a * _F0 * (1 - e2) * (1 - e2 * sin_lat**2) ** -1.5
    eta2 = nu / rho - 1

    VII = tan_lat / (2 * rho * nu)
    VIII = tan_lat / (24 * rho * nu**3) * (5 + 3 * tan_lat**2 + eta2 - 9 * tan_lat**2 * eta2)
    IX = tan_lat / (720 * rho * nu**5) * (61 + 90 * tan_lat**2 + 45 * tan_lat**4)
    X = 1.0 / (cos_lat * nu)
    XI = 1.0 / (cos_lat * 6 * nu**3) * (nu / rho + 2 * tan_lat**2)
    XII = 1.0 / (cos_lat * 120 * nu**5) * (5 + 28 * tan_lat**2 + 24 * tan_lat**4)
    XIIA = 1.0 / (cos_lat * 5040 * nu**7) * (61 + 662 * tan_lat**2 + 1320 * tan_lat**4 + 720 * tan_lat**6)

    dE = E - _E0
    lat_out = lat - VII * dE**2 + VIII * dE**4 - IX * dE**6
    lon_out = _LON0 + X * dE - XI * dE**3 + XII * dE**5 - XIIA * dE**7
    return lat_out, lon_out


def _latlon_to_cartesian(lat: float, lon: float, a: float, b: float, h: float = 0.0):
    e2 = 1 - (b * b) / (a * a)
    nu = a / math.sqrt(1 - e2 * math.sin(lat) ** 2)
    x = (nu + h) * math.cos(lat) * math.cos(lon)
    y = (nu + h) * math.cos(lat) * math.sin(lon)
    z = ((1 - e2) * nu + h) * math.sin(lat)
    return x, y, z


def _helmert(x: float, y: float, z: float):
    x2 = _TX + (1 + _S) * x - _RZ * y + _RY * z
    y2 = _TY + _RZ * x + (1 + _S) * y - _RX * z
    z2 = _TZ - _RY * x + _RX * y + (1 + _S) * z
    return x2, y2, z2


def _cartesian_to_latlon(x: float, y: float, z: float, a: float, b: float):
    e2 = 1 - (b * b) / (a * a)
    p = math.hypot(x, y)
    lat = math.atan2(z, p * (1 - e2))
    for _ in range(10):
        nu = a / math.sqrt(1 - e2 * math.sin(lat) ** 2)
        lat_new = math.atan2(z + e2 * nu * math.sin(lat), p)
        if abs(lat_new - lat) < 1e-12:
            lat = lat_new
            break
        lat = lat_new
    lon = math.atan2(y, x)
    return lat, lon


def osgb_to_wgs84(easting: float, northing: float) -> tuple[float, float]:
    """OSGB36 National Grid E/N (metres) -> (lat, lon) in WGS84 degrees."""
    lat36, lon36 = _en_to_osgb36_latlon(easting, northing)
    x, y, z = _latlon_to_cartesian(lat36, lon36, _A_AIRY, _B_AIRY)
    x, y, z = _helmert(x, y, z)
    lat, lon = _cartesian_to_latlon(x, y, z, _A_GRS, _B_GRS)
    return round(math.degrees(lat), 6), round(math.degrees(lon), 6)
