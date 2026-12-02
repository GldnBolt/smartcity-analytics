"""Períodos que se comparan para la variación de un indicador."""
from __future__ import annotations

from datetime import date, timedelta


def periodos_a_comparar(desde: date, hasta: date, primer_dia: date):
    """Devuelve ((ini, fin) anterior, (ini, fin) actual, descripción), con `fin` exclusivo.

    Si hay datos suficientes antes de `desde`, compara el período elegido con el inmediatamente
    anterior de igual duración. Si no, compara las dos mitades del período elegido. Devuelve None
    cuando el período es de un solo día y no hay un día anterior.
    """
    dias = (hasta - desde).days
    previo = desde - timedelta(days=dias)
    if previo >= primer_dia:
        return (previo, desde), (desde, hasta), f"Frente a los {dias} días anteriores"
    if dias < 2:
        return None
    mitad = desde + timedelta(days=dias // 2)
    return ((desde, mitad), (mitad, hasta),
            "Sin datos anteriores: segunda mitad del período frente a la primera")
