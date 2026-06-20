from .exceptions import NoReachableStationError

# Vehicle constants — see prompt for rationale behind using 450 (90% of 500) everywhere.
MAX_RANGE_MILES = 500
EFFECTIVE_RANGE_MILES = 450  # planning range with safety buffer
MPG = 10


def plan_refueling(stops: list[dict], total_distance_miles: float) -> dict:
    """
    Greedy refuel strategy: buy just enough to reach the next cheaper station;
    if nothing cheaper is reachable, fill to the effective range limit.

    Args:
        stops: stations sorted by mile_marker ascending, each a dict with at least
               {mile_marker, price, name, address, city, state, lat, lng}.
        total_distance_miles: total route length from OSRM.

    Returns:
        {fuel_stops, total_fuel_cost, total_gallons_purchased}

    Raises:
        NoReachableStationError: if a gap > EFFECTIVE_RANGE_MILES exists with no station.
    """
    pos = 0.0
    fuel_range_left = float(EFFECTIVE_RANGE_MILES)  # vehicle starts with a full tank
    total_cost = 0.0
    total_gallons = 0.0
    fuel_stops = []

    while (total_distance_miles - pos) > fuel_range_left:
        reachable = [s for s in stops if pos < s['mile_marker'] <= pos + fuel_range_left]
        if not reachable:
            raise NoReachableStationError(
                f'No fuel station reachable from mile {pos:.0f} — '
                f'gap exceeds {EFFECTIVE_RANGE_MILES}-mile effective range'
            )

        # Drive to the nearest reachable station first, then decide how much to buy.
        next_station = min(reachable, key=lambda s: s['mile_marker'])
        fuel_range_left -= next_station['mile_marker'] - pos
        pos = next_station['mile_marker']
        current_price = next_station['price']

        dist_to_destination = total_distance_miles - pos
        reachable_ahead = [s for s in stops if pos < s['mile_marker'] <= pos + EFFECTIVE_RANGE_MILES]
        cheaper_ahead = [s for s in reachable_ahead if s['price'] < current_price]

        nearest_cheaper_dist = (
            min(s['mile_marker'] for s in cheaper_ahead) - pos if cheaper_ahead else None
        )

        if dist_to_destination <= EFFECTIVE_RANGE_MILES and (
            nearest_cheaper_dist is None or dist_to_destination < nearest_cheaper_dist
        ):
            # Can reach the destination from here; buy only what's needed to finish.
            target_distance = dist_to_destination
        elif cheaper_ahead:
            # Coast to the cheaper station on minimum fuel.
            target_distance = nearest_cheaper_dist
        else:
            # Best price available within range — fill up fully.
            target_distance = EFFECTIVE_RANGE_MILES

        # Round before checking, not after: cumulative floating-point drift from
        # summing thousands of haversine segments can leave a near-zero residual
        # (e.g. 0.0003 gal) that would pass `> 0` but display as "0.0" — producing
        # a phantom zero-gallon stop in the response. Rounding first keeps the
        # check and the displayed value in agreement.
        gallons_needed = round(max(0.0, (target_distance - fuel_range_left) / MPG), 1)

        if gallons_needed > 0:
            cost = gallons_needed * current_price
            total_cost += cost
            total_gallons += gallons_needed
            fuel_range_left += gallons_needed * MPG
            fuel_stops.append({
                'name': next_station['name'],
                'address': next_station['address'],
                'city': next_station['city'],
                'state': next_station['state'],
                'lat': next_station['lat'],
                'lng': next_station['lng'],
                'price_per_gallon': current_price,
                'gallons_purchased': round(gallons_needed, 1),
                'cost': round(cost, 2),
                'mile_marker': round(pos),
            })

    return {
        'fuel_stops': fuel_stops,
        'total_fuel_cost': round(total_cost, 2),
        'total_gallons_purchased': round(total_gallons, 1),
    }