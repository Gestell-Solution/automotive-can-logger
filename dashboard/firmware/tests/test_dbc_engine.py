"""Tests for DBC database loading, signal decoding, scaling, enums, and multiplexing."""

from app.dbc_engine import BUILTIN_DEMO_DBC_NAME, DbcEngine
from app.models import CanFrame


def test_demo_dbc_loads_and_decodes_multiplexed_and_enum_signals() -> None:
    engine = DbcEngine(load_demo=True)
    assert engine.is_loaded is True
    assert engine.filename == BUILTIN_DEMO_DBC_NAME

    summary = engine.summary()
    assert summary["message_count"] == 3
    assert summary["signal_count"] > 0

    # EngineStatus (0x123 = 291): EngineRPM=10000*0.25=2500, CoolantTemp=45+40=85,
    # EngineState=2 (RUNNING), ThrottlePos=125*0.4=50.0, MuxSelector=0, OilPressure=50*4=200
    payload_m0 = (
        (10000).to_bytes(2, "little")
        + bytes([45, 2, 125, 0, 50, 0])
    )
    frame_m0 = CanFrame(
        timestamp_us=100_000,
        can_id=0x123,
        is_extended=False,
        dlc=8,
        data=payload_m0,
        source_type="SIMULATOR",
    )
    decoded_m0 = engine.decode_frame(frame_m0)
    assert decoded_m0 is not None
    assert decoded_m0.message_name == "EngineStatus"
    assert decoded_m0.cycle_time_ms == 10

    by_name = {s.name: s for s in decoded_m0.signals}
    assert by_name["EngineRPM"].raw_value == 10000
    assert by_name["EngineRPM"].physical_value == 2500.0
    assert by_name["EngineRPM"].unit == "rpm"
    assert by_name["EngineRPM"].start_bit == 0
    assert by_name["EngineRPM"].length == 16
    assert by_name["EngineRPM"].byte_order == "little_endian"
    assert by_name["EngineRPM"].is_signed is False

    assert by_name["CoolantTemp"].physical_value == 85
    assert by_name["CoolantTemp"].is_signed is True
    assert by_name["EngineState"].enum_label == "RUNNING"
    assert by_name["EngineState"].display_value == "RUNNING"
    assert by_name["OilPressure"].physical_value == 200
    assert "BoostPressure" not in by_name

    # Switch mux branch to MuxSelector=1 -> BoostPressure active, OilPressure absent
    payload_m1 = (
        (10000).to_bytes(2, "little")
        + bytes([45, 2, 125, 1, 100, 0])
    )
    frame_m1 = CanFrame(
        timestamp_us=110_000,
        can_id=0x123,
        is_extended=False,
        dlc=8,
        data=payload_m1,
        source_type="SIMULATOR",
    )
    decoded_m1 = engine.decode_frame(frame_m1)
    assert decoded_m1 is not None
    by_name_m1 = {s.name: s for s in decoded_m1.signals}
    assert "BoostPressure" in by_name_m1
    assert by_name_m1["BoostPressure"].physical_value == 100  # 100 * 2 - 100
    assert "OilPressure" not in by_name_m1


def test_dbc_distinguishes_std_and_ext_ids() -> None:
    dbc_text = """VERSION ""
NS_ :
BS_:
BU_: ECU
BO_ 291 StdMsg: 2 ECU
 SG_ SigA : 0|8@1+ (1,0) [0|255] "" ECU
BO_ 2147483939 ExtMsg: 2 ECU
 SG_ SigB : 0|8@1+ (2,0) [0|510] "" ECU
"""
    engine = DbcEngine(load_demo=False)
    engine.load_dbc_string(dbc_text, name="std_ext.dbc")

    std_f = CanFrame(timestamp_us=1, can_id=0x123, is_extended=False, dlc=2, data=b"\x0A\x00")
    ext_f = CanFrame(timestamp_us=2, can_id=0x123, is_extended=True, dlc=2, data=b"\x0A\x00")

    d_std = engine.decode_frame(std_f)
    d_ext = engine.decode_frame(ext_f)
    assert d_std is not None and d_std.message_name == "StdMsg"
    assert d_std.signals[0].physical_value == 10
    assert d_ext is not None and d_ext.message_name == "ExtMsg"
    assert d_ext.signals[0].physical_value == 20
