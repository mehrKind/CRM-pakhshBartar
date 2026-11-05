"""Jalali month boundary using the Borkowski break-year calendar algorithm.
Only date arithmetic is used; no time zone conversion is performed here.
"""
from datetime import date, timedelta

BREAKS = [-61, 9, 38, 199, 426, 686, 756, 818, 1111, 1181, 1210,
          1635, 2060, 2097, 2192, 2262, 2324, 2394, 2456, 3178]

def nowruz(jy):
    if not BREAKS[0] <= jy < BREAKS[-1]:
        raise ValueError('Jalali year out of range')
    gy, leap_j, previous = jy + 621, -14, BREAKS[0]
    for boundary in BREAKS[1:]:
        jump = boundary - previous
        if jy < boundary:
            break
        leap_j += jump // 33 * 8 + (jump % 33) // 4
        previous = boundary
    n = jy - previous
    leap_j += n // 33 * 8 + (n % 33 + 3) // 4
    if jump % 33 == 4 and jump - n == 4:
        leap_j += 1
    leap_g = gy // 4 - ((gy // 100 + 1) * 3) // 4 - 150
    return date(gy, 3, 20 + leap_j - leap_g)

def jalali_month_start(today):
    year = today.year - 621
    first = nowruz(year)
    if today < first:
        first = nowruz(year - 1)
    days = (today - first).days
    offset = days // 31 * 31 if days < 186 else 186 + (days - 186) // 30 * 30
    return first + timedelta(days=offset)
