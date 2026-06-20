from django.test import TestCase
from routing.services.refuel import plan_refueling, EFFECTIVE_RANGE_MILES
from routing.services.exceptions import NoReachableStationError


def make_stop(mile_marker, price, name='Test Station'):
    return {
        'mile_marker': mile_marker,
        'price': price,
        'name': name,
        'address': '100 Highway Rd',
        'city': 'Anytown',
        'state': 'TX',
        'lat': 30.0,
        'lng': -90.0,
    }


class ShortTripTest(TestCase):
    """Trip shorter than EFFECTIVE_RANGE_MILES needs no fuel."""

    def test_no_stops_no_cost(self):
        stops = [make_stop(100, 3.5), make_stop(300, 3.2)]
        result = plan_refueling(stops, total_distance_miles=400)
        self.assertEqual(result['fuel_stops'], [])
        self.assertEqual(result['total_fuel_cost'], 0)
        self.assertEqual(result['total_gallons_purchased'], 0)

    def test_exactly_at_range_boundary(self):
        stops = [make_stop(400, 3.0)]
        result = plan_refueling(stops, total_distance_miles=EFFECTIVE_RANGE_MILES)
        self.assertEqual(result['fuel_stops'], [])


class GallonsAccountForExistingFuelTest(TestCase):
    """
    gallons_needed must account for fuel already in the tank, not assume empty.
    This tests the CRITICAL comment in refuel.py — a real bug during design.
    """

    def test_buys_only_the_gap(self):
        # 600-mile trip, one stop at mile 400.
        # After driving 400 miles: fuel_range_left = 450 - 400 = 50.
        # dist_to_destination = 200, target_distance = 200.
        # gallons_needed = (200 - 50) / 10 = 15, NOT 20.
        stops = [make_stop(400, 3.0)]
        result = plan_refueling(stops, total_distance_miles=600)
        self.assertEqual(len(result['fuel_stops']), 1)
        self.assertAlmostEqual(result['fuel_stops'][0]['gallons_purchased'], 15.0, places=1)
        self.assertAlmostEqual(result['total_fuel_cost'], 45.0, places=2)

    def test_buys_zero_when_tank_sufficient(self):
        # Station at mile 100 with abundant range remaining — should not appear in output.
        stops = [make_stop(100, 3.5), make_stop(500, 3.0)]
        result = plan_refueling(stops, total_distance_miles=600)
        for stop in result['fuel_stops']:
            self.assertGreater(stop['gallons_purchased'], 0)


class NoZeroGallonStopsTest(TestCase):
    def test_no_station_with_zero_gallons(self):
        stops = [
            make_stop(100, 4.0),
            make_stop(200, 3.5),
            make_stop(300, 3.0),
            make_stop(700, 3.8),
        ]
        result = plan_refueling(stops, total_distance_miles=900)
        for stop in result['fuel_stops']:
            self.assertGreater(stop['gallons_purchased'], 0)


class FloatDriftRegressionTest(TestCase):
    """
    Cumulative haversine summation over thousands of route points can leave a
    near-zero residual (e.g. 0.00003 mi) instead of an exact 0 at a station's
    mile_marker. Found via real Dallas→LA output where a middle station landed
    a fractional residual that rounded to "0.0 gal" for display but still
    passed an unrounded `> 0` check, leaking a phantom stop into the response.
    Round before checking, not after.
    """

    def test_drift_residual_does_not_leak_phantom_stop(self):
        stops = [
            make_stop(394, 2.899, 'A'),
            # 514.00003 instead of a clean 514 — simulates float drift from
            # summing route-segment distances.
            make_stop(514.00003, 3.099, 'Plateau'),
            make_stop(612, 2.80233333, 'C'),
        ]
        result = plan_refueling(stops, total_distance_miles=900)
        names = [s['name'] for s in result['fuel_stops']]
        self.assertNotIn('Plateau', names)
        for stop in result['fuel_stops']:
            self.assertGreater(stop['gallons_purchased'], 0)


class NoReachableStationTest(TestCase):
    def test_gap_exceeding_range_raises(self):
        # Station at mile 100, then nothing until mile 700 — gap of 600 > 450.
        stops = [make_stop(100, 3.5), make_stop(700, 3.2)]
        with self.assertRaises(NoReachableStationError):
            plan_refueling(stops, total_distance_miles=1000)

    def test_no_stations_at_all_raises(self):
        with self.assertRaises(NoReachableStationError):
            plan_refueling([], total_distance_miles=600)


class GreedyStrategyTest(TestCase):
    def test_buys_only_enough_to_reach_cheaper_station(self):
        # A at mile 200 ($4.00), B at mile 300 ($3.00), total trip = 700 miles.
        # At A: cheaper B is 100 miles ahead; tank has 250 miles left → gallons = 0, skip A.
        # At B (150 miles left): dist_to_dest = 400 ≤ 450, buy just enough to finish (25 gal).
        stops = [make_stop(200, 4.0, 'Expensive'), make_stop(300, 3.0, 'Cheap')]
        result = plan_refueling(stops, total_distance_miles=700)
        names = [s['name'] for s in result['fuel_stops']]
        self.assertNotIn('Expensive', names)
        self.assertIn('Cheap', names)

    def test_fills_up_when_nothing_cheaper_ahead(self):
        # A at mile 200 ($3.50), B at mile 600 ($3.80, more expensive), total = 900.
        # At A: dist_to_dest=700 > 450, B is reachable but pricier → fill to 450.
        # gallons at A = (450 - 250) / 10 = 20.
        stops = [make_stop(200, 3.5, 'Cheap'), make_stop(600, 3.8, 'Pricier')]
        result = plan_refueling(stops, total_distance_miles=900)
        first_stop = next(s for s in result['fuel_stops'] if s['name'] == 'Cheap')
        self.assertAlmostEqual(first_stop['gallons_purchased'], 20.0, places=1)