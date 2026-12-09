import math
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from demostradores import DashboardG3 as dashboard
from dronLink.modules.dron_connect import _record_telemetry_info
from dronLink.modules.dron_mission import _executeFlightPlan


class FigurasTests(unittest.TestCase):
    def test_figuras_son_cerradas_y_estan_dentro_del_radio(self):
        centro = (41.2764, 1.9886)
        for nombre, cantidad in (('Rectángulo', 5), ('Triángulo', 4),
                                 ('Círculo', 17), ('Estrella', 11)):
            with self.subTest(nombre=nombre):
                puntos = dashboard.calcular_figura(nombre, *centro, 10)
                self.assertEqual(len(puntos), cantidad)
                self.assertEqual(puntos[0], puntos[-1])
                self.assertEqual(len(set(puntos[:-1])), cantidad - 1)
                for punto in puntos:
                    self.assertLessEqual(dashboard.calcular_distancia_metros(*centro, *punto), 10.001)
        estrella = dashboard.calcular_figura('Estrella', *centro, 10)
        self.assertAlmostEqual(dashboard.calcular_distancia_metros(*centro, *estrella[1]), 4.2, places=2)

    def test_datos_invalidos_no_generan_figuras(self):
        for nombre, lat, lon, radio in (
                ('otro', 41, 2, 10), ('Círculo', 91, 2, 10),
                ('Círculo', 41, 2, 1), ('Círculo', 41, 2, 51),
                ('Círculo', 41, 2, math.nan)):
            with self.subTest(nombre=nombre, lat=lat, radio=radio):
                with self.assertRaises(ValueError):
                    dashboard.calcular_figura(nombre, lat, lon, radio)

    def test_la_posicion_se_registra_al_recibir_el_mensaje(self):
        dron = SimpleNamespace(state='connected')
        msg = Mock()
        msg.to_dict.return_value = {
            'lat': 412764000, 'lon': 19886000, 'relative_alt': 0,
            'hdg': 0, 'vx': 0, 'vy': 0,
        }
        with patch.object(dashboard.time, 'monotonic', return_value=100):
            _record_telemetry_info(dron, msg)
        self.assertEqual(dron.position_snapshot, (41.2764, 1.9886, 100))


class FigurasInterfazTests(unittest.TestCase):
    def setUp(self):
        self.dron = SimpleNamespace(vehicle=object(), state='connected',
                                    position_snapshot=(41.2764, 1.9886, 100),
                                    executeFlightPlan=Mock())
        self.figure = Mock()
        self.figure.get.return_value = 'Círculo'
        self.radio = Mock()
        self.radio.get.return_value = '10'
        self.labels = patch.multiple(
            dashboard, create=True, dron=self.dron, figuraVar=self.figure, radioFiguraVar=self.radio,
            waypoints_coords=[], figura_mision=None, figura_centro=None, figura_en_ejecucion=False,
            statusLbl=Mock(), ventana=Mock(), modo_planificacion=False,
        )
        self.labels.start()
        self.addCleanup(self.labels.stop)
        self.clock = patch.object(dashboard.time, 'monotonic', return_value=101)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.redraw = patch.object(dashboard, 'redibujar_waypoints')
        self.redraw.start()
        self.addCleanup(self.redraw.stop)
        self.dialogs = patch.multiple(dashboard.messagebox, showwarning=Mock(),
                                     showerror=Mock(), askyesno=Mock(return_value=True))
        self.dialogs.start()
        self.addCleanup(self.dialogs.stop)

    def test_previsualizar_no_ejecuta_y_confirma_reemplazo(self):
        dashboard.generar_figura()
        self.assertEqual(len(dashboard.waypoints_coords), 17)
        self.assertEqual(dashboard.figura_mision, 'Círculo')
        self.dron.executeFlightPlan.assert_not_called()
        anterior = dashboard.waypoints_coords
        dashboard.messagebox.askyesno.return_value = False
        dashboard.generar_figura()
        self.assertIs(dashboard.waypoints_coords, anterior)

    def test_posicion_antigua_o_radio_invalido_no_sustituye_la_mision(self):
        dashboard.waypoints_coords = [(1, 2)]
        self.dron.position_snapshot = (41, 2, 98)
        dashboard.generar_figura()
        self.assertEqual(dashboard.waypoints_coords, [(1, 2)])
        dashboard.messagebox.showwarning.assert_called_once()
        self.dron.position_snapshot = (41, 2, 100)
        self.radio.get.return_value = 'nan'
        dashboard.generar_figura()
        self.assertEqual(dashboard.waypoints_coords, [(1, 2)])
        dashboard.messagebox.showerror.assert_called_once()

    def test_ejecucion_exige_confirmacion_y_posicion_reciente(self):
        dashboard.generar_figura()
        dashboard.messagebox.askyesno.return_value = False
        with patch.object(dashboard.threading, 'Thread') as thread:
            dashboard.ejecutar_mision()
            thread.assert_not_called()
            dashboard.messagebox.askyesno.return_value = True
            dashboard.ejecutar_mision()
            thread.assert_called_once()
            plan = thread.call_args.kwargs['args'][0]
            self.assertEqual(plan['takeOffAlt'], 5)
            self.assertEqual(len(plan['waypoints']), 17)
            self.assertTrue(all(wp['alt'] == 5 for wp in plan['waypoints']))
            self.assertTrue(dashboard.figura_en_ejecucion)
            dashboard.ejecutar_mision()
            thread.assert_called_once()
        self.dron.executeFlightPlan.assert_not_called()

    def test_figura_no_puede_ejecutarse_con_estado_o_posicion_inseguros(self):
        dashboard.generar_figura()
        with patch.object(dashboard.threading, 'Thread') as thread:
            self.dron.state = 'flying'
            dashboard.ejecutar_mision()
            self.dron.state = 'connected'
            self.dron.position_snapshot = (41, 2, 90)
            dashboard.ejecutar_mision()
            self.dron.position_snapshot = (41.2770, 1.9886, 100)
            dashboard.ejecutar_mision()
            thread.assert_not_called()
        self.dron.executeFlightPlan.assert_not_called()

    def test_error_del_hilo_se_notifica_en_la_interfaz(self):
        self.dron.executeFlightPlan.side_effect = RuntimeError('fallo')
        with self.assertLogs(level='ERROR'):
            dashboard.ejecutar_figura_en_hilo({'waypoints': []})
        args = dashboard.ventana.after.call_args.args
        self.assertEqual(args[2], 'fallo')
        args[1](args[2])
        dashboard.messagebox.showerror.assert_called_once()
        self.assertFalse(dashboard.figura_en_ejecucion)


class PlanVueloTests(unittest.TestCase):
    def test_un_fallo_al_armar_no_envia_waypoints(self):
        dron = Mock()
        dron.verbose = False
        dron.state = 'connected'
        dron.arm.return_value = True
        with self.assertRaisesRegex(RuntimeError, 'armar'):
            _executeFlightPlan(dron, {'takeOffAlt': 5, 'waypoints': [{'lat': 1}]})
        dron.takeOff.assert_not_called()
        dron.goto.assert_not_called()
        dron.RTL.assert_not_called()

    def test_plan_completo_invoca_puntos_en_orden_y_retorna(self):
        dron = Mock()
        dron.verbose = False
        dron.state = 'connected'

        def armar():
            dron.state = 'armed'
            return True

        dron.arm.side_effect = armar
        dron.takeOff.return_value = True
        plan = {'takeOffAlt': 5, 'waypoints': [
            {'lat': 41.0, 'lon': 2.0, 'alt': 5},
            {'lat': 41.1, 'lon': 2.1, 'alt': 5},
        ]}
        _executeFlightPlan(dron, plan)
        dron.takeOff.assert_called_once_with(5)
        self.assertEqual(dron.goto.call_args_list, [
            unittest.mock.call(41.0, 2.0, 5.0),
            unittest.mock.call(41.1, 2.1, 5.0),
        ])
        dron.RTL.assert_called_once_with()


if __name__ == '__main__':
    unittest.main()
