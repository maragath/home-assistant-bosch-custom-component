"""NEFIT extras: boiler state for the dial and the override presets.

The module has no Home Assistant imports, so it is loaded straight from its
file and tested with fakes for the client's gateway and heating circuit.
"""
import asyncio
import importlib.util
from pathlib import Path

_PATH = Path(__file__).parent.parent / "custom_components" / "bosch" / "nefit_extras.py"
_spec = importlib.util.spec_from_file_location("nefit_extras", _PATH)
ne = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ne)


class FakeSensor:
    def __init__(self, attr_id, state):
        self.attr_id = attr_id
        self.state = state


class FakeGateway:
    def __init__(self, bai="No", put_result=True):
        self.sensors = [FakeSensor("outdoor_t1", 7.0), FakeSensor("boiler_indicator", bai)]
        self.put_result = put_result
        self.puts = []

    async def put(self, path, value):
        self.puts.append((path, value))
        return self.put_result


class FakeCircuit:
    attr_id = "/heatingCircuits/hc1"
    name = "hc1"

    def __init__(self, ha_mode="auto", override="off", set_temp_result=True):
        self.ha_mode = ha_mode
        self.values = {"manual_status": override}
        self.set_temp_result = set_temp_result
        self.calls = []

    def get_value(self, name, default=None):
        return self.values.get(name, default)

    async def set_ha_mode(self, mode):
        self.calls.append(("mode", mode))
        self.ha_mode = mode
        return 1

    async def set_temperature(self, temp):
        self.calls.append(("temp", temp))
        return self.set_temp_result


def run(coro):
    return asyncio.run(coro)


def test_hvac_action_follows_boiler_indicator():
    for bai, expected in (("CH", "heating"), ("No", "idle"), ("HW", "idle"), ("unavailable", None)):
        extras = ne.NefitExtras(FakeGateway(bai=bai), FakeCircuit())
        assert extras.hvac_action == expected, bai


def test_hvac_action_off_when_circuit_off():
    extras = ne.NefitExtras(FakeGateway(bai="CH"), FakeCircuit(ha_mode="off"))
    assert extras.hvac_action == "off"


def test_hvac_action_unknown_without_boiler_sensor():
    gateway = FakeGateway()
    gateway.sensors = []
    extras = ne.NefitExtras(gateway, FakeCircuit())
    assert extras.boiler_sensor is None
    assert extras.hvac_action is None


def test_preset_mode_reflects_override():
    assert ne.NefitExtras(FakeGateway(), FakeCircuit(override="on")).preset_mode == "Temporal"
    assert ne.NefitExtras(FakeGateway(), FakeCircuit(override="off")).preset_mode == "Programa"
    assert ne.NefitExtras(FakeGateway(), FakeCircuit(ha_mode="heat")).preset_mode is None
    assert ne.NefitExtras(FakeGateway(), FakeCircuit(override=None)).preset_mode is None


def test_program_preset_cancels_override():
    gateway, circuit = FakeGateway(), FakeCircuit(override="on")
    assert run(ne.NefitExtras(gateway, circuit).set_preset_mode("Programa", 22.5)) is True
    assert gateway.puts == [("/heatingCircuits/hc1/manualTempOverride/status", "off")]
    assert circuit.calls == []


def test_program_preset_from_manual_switches_to_auto_first():
    gateway, circuit = FakeGateway(), FakeCircuit(ha_mode="heat")
    assert run(ne.NefitExtras(gateway, circuit).set_preset_mode("Programa", 21.0)) is True
    assert circuit.calls == [("mode", "auto")]
    assert gateway.puts == [("/heatingCircuits/hc1/manualTempOverride/status", "off")]


def test_program_preset_rejected_by_gateway():
    for rejected in (None, False):
        gateway = FakeGateway(put_result=rejected)
        assert run(ne.NefitExtras(gateway, FakeCircuit()).set_preset_mode("Programa", 21.0)) is False
    # An empty body is a confirmation (HTTP connector returns "" for 200/204).
    gateway = FakeGateway(put_result="")
    assert run(ne.NefitExtras(gateway, FakeCircuit()).set_preset_mode("Programa", 21.0)) is True


def test_temporary_preset_keeps_current_temperature():
    gateway, circuit = FakeGateway(), FakeCircuit(ha_mode="heat")
    assert run(ne.NefitExtras(gateway, circuit).set_preset_mode("Temporal", 21.5)) is True
    assert circuit.calls == [("mode", "auto"), ("temp", 21.5)]
    assert gateway.puts == []


def test_temporary_preset_needs_a_temperature():
    circuit = FakeCircuit()
    assert run(ne.NefitExtras(FakeGateway(), circuit).set_preset_mode("Temporal", None)) is False
    assert circuit.calls == []


def test_unknown_preset_does_nothing():
    gateway, circuit = FakeGateway(), FakeCircuit()
    assert run(ne.NefitExtras(gateway, circuit).set_preset_mode("eco", 20.0)) is False
    assert gateway.puts == [] and circuit.calls == []
