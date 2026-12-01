"""Pure, consistent occupancy rules for SmartWMS 1.3.

Capacity is the number of distinct SKU/lot records with qty > 0, not physical volume.
"""

NEAR_FULL_THRESHOLD = 75.0


def location_utilization(location, occupied):
    """Return occupancy metadata, with blocking distinct from physical fullness."""
    count = max(0, int(occupied or 0))
    capacity = max(0, int(location.capacity or 0))
    percent = min(100.0, round(100.0 * count / capacity, 1)) if capacity else 100.0
    if location.blocked:
        state, label = 'blocked', 'Blokovaná'
    elif capacity == 0 or count >= capacity:
        state, label = 'full', 'Plná'
    elif count == 0:
        state, label = 'empty', 'Prázdna'
    elif percent >= NEAR_FULL_THRESHOLD:
        state, label = 'almost', 'Takmer plná'
    else:
        state, label = 'free', 'Voľná'
    return {'state': state, 'label': label, 'occupied': count, 'capacity': capacity,
            'percent': percent, 'free_slots': max(0,capacity-count)}


def warehouse_occupancy(locations, occupied):
    data = {loc.id: location_utilization(loc, occupied.get(loc.id, 0)) for loc in locations}
    counts = {key: sum(v['state']==key for v in data.values()) for key in ('empty','free','almost','full','blocked')}
    counts['total'] = len(data)
    return data, counts
