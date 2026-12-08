import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from demostradores import DashboardG3 as dashboard
from dronLink.Dron import Dron


class DashboardTelemetryTests(unittest.TestCase):
    def setUp(self):
        self.labels = {key: {'text': '--'} for key in (
            'alt', 'heading', 'groundSpeed', 'battery_remaining',
            'voltage_battery', 'current_battery', 'power', 'lat', 'lon',
            'flightMode', 'state', 'distance_home',
        )}
        self.window = Mock()
        self.map = Mock()
        self.image = Mock(target_size=(60, 60))
        globals_patch = patch.multiple(
            dashboard, create=True, telemetry_labels=self.labels,
            ventana=self.window, map_widget=self.map, drone_base_img=self.image,
            mostrar_datos_panel=True, home_coords=(0, 0), current_drone_coords=None,
            current_alt=5.0, current_heading=0.0, first_gps_fix=True,
            drone_marker=None, drone_path=None, heading_line=None, track_line=None,
            path_points=[], StartTelemBtn=Mock(), StopTelemBtn=Mock(),
        )
        globals_patch.start()
        self.addCleanup(globals_patch.stop)
        image_patch = patch.object(dashboard.ImageTk, 'PhotoImage')
        image_patch.start()
        self.addCleanup(image_patch.stop)

    def deliver(self, packet):
        dashboard.showTelemetryInfo(packet)
        delay, callback, snapshot = self.window.after.call_args.args
        self.assertEqual(delay, 0)
        self.assertIsNot(snapshot, packet)
        callback(snapshot)

    def test_real_packet_keys_units_and_zero_latitude(self):
        self.deliver({
            'alt': 12.5, 'heading': 90, 'groundSpeed': 2.5,
            'lat': 0, 'lon': 1, 'battery_remaining': 73,
            'voltage_battery': 12, 'current_battery': 2,
            'flightMode': 'GUIDED', 'state': 'flying',
            'battery': 99, 'mode': 'wrong alias',
        })
        expected = {
            'alt': '12.5 m', 'heading': '90°', 'groundSpeed': '2.5 m/s',
            'battery_remaining': '73%', 'voltage_battery': '12.00 V',
            'current_battery': '2.00 A', 'power': '24.0 W',
            'lat': '0.000000°', 'lon': '1.000000°',
            'flightMode': 'GUIDED', 'state': 'flying',
        }
        for key, text in expected.items():
            with self.subTest(key=key):
                self.assertEqual(self.labels[key]['text'], text)
        self.assertGreater(int(self.labels['distance_home']['text'].split()[0]), 111000)
        self.map.set_position.assert_called_with(0, 1)
        self.map.set_marker.assert_called_once()

    def test_missing_fields_clear_values_without_inventing_mode(self):
        self.deliver({'battery_remaining': 73, 'flightMode': 'GUIDED'})
        self.deliver({'state': 'connected'})
        for key, label in self.labels.items():
            with self.subTest(key=key):
                self.assertEqual(label['text'], 'connected' if key == 'state' else '--')
        self.map.set_marker.assert_not_called()

    def test_invalid_values_and_unknown_heading_do_not_crash_map(self):
        marker, heading_line, track_line = Mock(), Mock(), Mock()
        dashboard.drone_marker = marker
        dashboard.heading_line = heading_line
        dashboard.track_line = track_line
        with self.assertLogs(level='WARNING'):
            self.deliver({
                'battery_remaining': -1, 'voltage_battery': 65.535,
                'current_battery': -0.01, 'groundSpeed': float('nan'),
                'alt': float('inf'), 'heading': 655.35, 'lat': 1, 'lon': 0,
            })
        for key in ('alt', 'heading', 'groundSpeed', 'battery_remaining',
                    'voltage_battery', 'current_battery', 'power'):
            self.assertEqual(self.labels[key]['text'], '--')
        self.assertEqual(self.labels['lon']['text'], '0.000000°')
        self.map.set_position.assert_called_with(1, 0)
        marker.delete.assert_called_once()
        heading_line.delete.assert_called_once()
        track_line.delete.assert_called_once()
        self.image.rotate.assert_not_called()

    def test_power_needs_both_inputs_and_zero_is_valid(self):
        for packet in ({'voltage_battery': 12}, {'current_battery': 2}):
            with self.subTest(packet=packet):
                self.deliver(packet)
                self.assertEqual(self.labels['power']['text'], '--')
        self.deliver({
            'voltage_battery': 12, 'current_battery': 0, 'battery_remaining': 0,
        })
        self.assertEqual(self.labels['power']['text'], '0.0 W')
        self.assertEqual(self.labels['battery_remaining']['text'], '0%')

    def test_hiding_clears_all_cards_but_keeps_map_updates(self):
        packet = {
            'lat': 41, 'lon': 2, 'alt': 5, 'heading': 90, 'groundSpeed': 1,
            'battery_remaining': 73, 'voltage_battery': 12, 'current_battery': 2,
            'flightMode': 'GUIDED', 'state': 'flying',
        }
        self.deliver(packet)
        marker = dashboard.drone_marker
        dashboard.stopTelem()
        self.deliver(dict(packet, lat=41.001))
        self.assertTrue(all(label['text'] == '--' for label in self.labels.values()))
        marker.set_position.assert_called_with(41.001, 2)
        dashboard.startTelem()
        self.deliver(packet)
        self.assertEqual(self.labels['power']['text'], '24.0 W')
        self.assertEqual(self.labels['flightMode']['text'], 'GUIDED')


class BatteryTelemetryTests(unittest.TestCase):
    def test_no_battery_measurement_is_not_zero_percent(self):
        dron = Dron()
        self.assertIsNone(dron.voltage_battery)
        self.assertIsNone(dron.current_battery)
        self.assertIsNone(dron.battery_remaining)

    def test_mavlink_units_and_unknown_values(self):
        dron = Dron()
        dron._record_battery_info(SimpleNamespace(
            voltage_battery=12000, current_battery=200, battery_remaining=73,
        ))
        self.assertEqual(
            (dron.voltage_battery, dron.current_battery, dron.battery_remaining),
            (12, 2, 73),
        )
        dron._record_battery_info(SimpleNamespace(
            voltage_battery=65535, current_battery=-1, battery_remaining=-1,
        ))
        self.assertIsNone(dron.voltage_battery)
        self.assertIsNone(dron.current_battery)
        self.assertIsNone(dron.battery_remaining)
        dron._record_battery_info(SimpleNamespace(
            voltage_battery=12000, current_battery=0, battery_remaining=0,
        ))
        self.assertEqual(dron.current_battery, 0)
        self.assertEqual(dron.battery_remaining, 0)


if __name__ == '__main__':
    unittest.main()
