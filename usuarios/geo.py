from math import asin, cos, radians, sin, sqrt

RADIO_TIERRA_KM = 6371.0088


def distancia_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Distancia de círculo máximo (Haversine) entre dos puntos, en kilómetros."""
    dlat = radians(lat2 - lat1)
    dlng = radians(lng2 - lng1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlng / 2) ** 2
    return 2 * RADIO_TIERRA_KM * asin(sqrt(a))


def distancia_aproximada_km(lat1: float, lng1: float, lat2: float, lng2: float) -> int:
    """Distancia en km ENTEROS (redondeada). Se expone así para no revelar la posición exacta"""
    return int(round(distancia_km(lat1, lng1, lat2, lng2)))