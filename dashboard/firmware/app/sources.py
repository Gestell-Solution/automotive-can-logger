"""Backward-compatible re-exports for stream adapters."""

from .adapters import (
    DbcSimulatorAdapter as SimulatedSource,
    Esp32SerialAdapter as SerialPortSource,
    SourceAdapter as StreamSource,
    list_serial_ports,
)

__all__ = [
    "SimulatedSource",
    "SerialPortSource",
    "StreamSource",
    "list_serial_ports",
]
