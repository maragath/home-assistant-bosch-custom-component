"""NEFIT (CT100) extras for the heating circuit climate entity.

* hvac_action from the boiler indicator (/ecus/rrc/uiStatus, field BAI):
  the dial shows whether the boiler is heating the house right now.
* Two presets in clock mode: "Programa" cancels a temporary override,
  "Temporal" keeps the current temperature until the next switch point.

No Home Assistant imports here, so it can be tested on its own.
"""
from __future__ import annotations

import logging
from typing import Any

_LOGGER = logging.getLogger(__name__)

BOILER_SENSOR_ID = "boiler_indicator"
OVERRIDE_STATUS = "manual_status"
OVERRIDE_STATUS_SUFFIX = "/manualTempOverride/status"

PRESET_PROGRAM = "Programa"
PRESET_TEMPORARY = "Temporal"
PRESETS = [PRESET_PROGRAM, PRESET_TEMPORARY]

HA_AUTO = "auto"
HA_OFF = "off"

# BAI: "CH" burner on for central heating, "HW" for hot water, "No" off.
BOILER_HEATING = "CH"
BOILER_IDLE = ("No", "HW")


def _rejected(result: Any) -> bool:
    """A PUT the gateway did not confirm (same rule as the client)."""
    return result is None or result is False


class NefitExtras:
    """Boiler state and override presets for one NEFIT heating circuit."""

    def __init__(self, gateway: Any, circuit: Any) -> None:
        self._gateway = gateway
        self._circuit = circuit
        self.boiler_sensor = next(
            (
                sensor
                for sensor in (getattr(gateway, "sensors", None) or [])
                if getattr(sensor, "attr_id", None) == BOILER_SENSOR_ID
            ),
            None,
        )

    @property
    def hvac_action(self) -> str | None:
        """'heating', 'idle', 'off' or None when unknown."""
        if self._circuit.ha_mode == HA_OFF:
            return "off"
        if self.boiler_sensor is None:
            return None
        value = self.boiler_sensor.state
        if value == BOILER_HEATING:
            return "heating"
        if value in BOILER_IDLE:
            return "idle"
        return None

    @property
    def preset_modes(self) -> list[str]:
        return list(PRESETS)

    @property
    def preset_mode(self) -> str | None:
        """Only meaningful while the thermostat runs its program."""
        if self._circuit.ha_mode != HA_AUTO:
            return None
        status = self._circuit.get_value(OVERRIDE_STATUS)
        if status == "on":
            return PRESET_TEMPORARY
        if status == "off":
            return PRESET_PROGRAM
        return None

    async def _ensure_auto(self) -> None:
        if self._circuit.ha_mode != HA_AUTO:
            await self._circuit.set_ha_mode(HA_AUTO)

    async def set_preset_mode(self, preset: str, target_temperature: float | None) -> bool:
        if preset == PRESET_PROGRAM:
            await self._ensure_auto()
            path = f"{self._circuit.attr_id}{OVERRIDE_STATUS_SUFFIX}"
            result = await self._gateway.put(path, "off")
            if _rejected(result):
                _LOGGER.warning("Gateway did not confirm cancelling the override of %s", self._circuit.name)
                return False
            return True
        if preset == PRESET_TEMPORARY:
            if target_temperature is None:
                _LOGGER.warning("No temperature to keep for %s", self._circuit.name)
                return False
            await self._ensure_auto()
            return bool(await self._circuit.set_temperature(target_temperature))
        _LOGGER.warning("Unknown preset %s for %s", preset, self._circuit.name)
        return False
