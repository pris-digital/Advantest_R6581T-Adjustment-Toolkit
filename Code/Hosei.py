"""Adjust the INL correction of an Advantest R6581T against a reference DMM.

New constants are written to the meter's RAM only. See readme.md for how to
store them in EEPROM once you are happy with the verification sweep.

Run from anywhere:  python3 Code/Hosei.py
"""
import csv
import datetime
import random
import time
from pathlib import Path

import bme280
import pandas as pd
import smbus2

import GPIBPrologix
import inl
from plot import save_plot

# ---------------------------------------------------------------- settings
ADAPTER_PORT = "/dev/ttyACM0"
SOURCE_ADDR = 30      # Datron 4805
REF_ADDR = 22         # HP 3458A
DUT_ADDR = 16         # Advantest R6581T
BME280_BUS = 1
BME280_ADDR = 0x76

SWEEPS = 2            # sweeps averaged: less DMM noise, but more thermal drift
READINGS = 3          # readings per set point
SETTLE_S = 40         # wait after each change of the source
NPLC = 100
ZERO_FIRST = True     # False: measure on top of the constants now in the meter

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "runs"
CSV_HEADER = ["DateTime", "SetVolts", "RefVolts", "DutVolts",
              "Env Pressure", "Env Temperature", "Env Humidity"]


# ------------------------------------------- instrument specific functions
# Change these to use a different source or reference.

def setup_source(source):
    source.query("F0=")        # DCV
    source.query("R6=")        # 10 V range
    source.write("G0=")        # local guard
    source.write("S0=")        # local sense
    source.query("M-11.5=")    # initial level
    source.query("O1=")        # output on


def set_source(source, volts):
    source.query(f"M{volts}=")
    time.sleep(SETTLE_S)


def source_off(source):
    source.query("M0=")
    source.query("O0=")


def setup_reference(ref):
    for command in ("MEM OFF", "OFORMAT ASCII", "END ALWAYS", "TARM HOLD",
                    "TRIG AUTO", "DCV 10", "NRDGS 1,AUTO", f"NPLC {NPLC}",
                    "NDIG 9", "AZERO ON"):
        ref.write(command)


def read_reference(ref):
    ref.write("TARM SGL,1")
    for _ in range(10):
        reply = ref.read()
        if reply:
            return float(reply)
    raise TimeoutError("No reading from the reference DMM")


def setup_dut(dut):
    for command in (":BEEP:STAT OFF", ":CONF:VOLT:DC",
                    ":SENS:VOLT:DC:RANG 10", f":SENS:VOLT:DC:NPLC {NPLC}",
                    ":SENS:VOLT:DC:DIG MAX", ":ZERO:AUTO ON"):
        dut.write(command)


def read_dut(dut):
    return float(dut.query("FETch?"))


# ------------------------------------------------------- DUT constants

def read_hosei(dut):
    return dut.query("CAL:INT:DCV:HOSEI?")


def write_hosei(dut, values):
    """Write H0..H15 to RAM and check that the meter took them."""
    for i, value in enumerate(values):
        print(f"CAL:INT:DCV:HOSEI {i},{value}")
        dut.write(f"CAL:INT:DCV:HOSEI {i},{value}")
    stored = inl.parse_hosei(read_hosei(dut))
    bad = [i for i in range(16) if abs(stored[i] - values[i]) > 2e-8]
    if bad:
        raise RuntimeError(f"Read-back mismatch for H{bad}")


# ------------------------------------------------------------- measuring

def retry(action, attempts=3, wait=15):
    for attempt in range(1, attempts + 1):
        try:
            return action()
        except Exception as error:
            print(f"Attempt {attempt}/{attempts} failed: {error}")
            if attempt == attempts:
                raise
            time.sleep(wait)


def sweep(path, source, ref, dut, bus, env_params):
    """Run SWEEPS randomised sweeps, log every reading, return the data."""
    total = SWEEPS * len(inl.SWEEP_POINTS)
    done = 0
    start = time.monotonic()
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(CSV_HEADER)
        for _ in range(SWEEPS):
            # Random order, so thermal drift does not look like INL
            for volts in random.sample(inl.SWEEP_POINTS, len(inl.SWEEP_POINTS)):
                retry(lambda: set_source(source, volts))
                for _ in range(READINGS):
                    ref_v = retry(lambda: read_reference(ref))
                    dut_v = retry(lambda: read_dut(dut))
                    env = retry(lambda: bme280.sample(bus, BME280_ADDR, env_params))
                    row = [datetime.datetime.now().isoformat(" ", "seconds"),
                           volts, ref_v, dut_v, round(env.pressure, 2),
                           round(env.temperature, 2), round(env.humidity, 2)]
                    writer.writerow(row)
                    f.flush()
                    print(row)
                done += 1
                left = (time.monotonic() - start) / done * (total - done)
                print(f"{done}/{total}, about "
                      f"{datetime.timedelta(seconds=int(left))} left")
    return pd.read_csv(path)


# ------------------------------------------------------------------ main

def main():
    run_dir = OUTPUT_DIR / datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True)
    print(f"Logging to {run_dir}")

    gpib = GPIBPrologix.ResourceManager(ADAPTER_PORT)
    source = gpib.open_resource(SOURCE_ADDR)
    ref = gpib.open_resource(REF_ADDR)
    dut = gpib.open_resource(DUT_ADDR)
    bus = smbus2.SMBus(BME280_BUS)
    env_params = bme280.load_calibration_params(bus, BME280_ADDR)

    # Back up the constants before anything can change them
    dut.write("CAL:EXT:EEPROM:PROTECTION 1")   # allows service commands
    original_reply = read_hosei(dut)
    original = inl.parse_hosei(original_reply)
    (run_dir / "original_hosei.txt").write_text(original_reply)

    adjusted = False
    try:
        setup_source(source)
        setup_reference(ref)
        setup_dut(dut)

        if ZERO_FIRST:
            write_hosei(dut, [0] * 15 + [1])
        active = inl.parse_hosei(read_hosei(dut))

        before = inl.analyse(sweep(run_dir / "data.csv",
                                   source, ref, dut, bus, env_params))
        save_plot(run_dir, before)

        new = inl.combine(active, inl.coefficients(before["Diff"]))
        write_hosei(dut, new)
        adjusted = True
        (run_dir / "new_hosei.txt").write_text(read_hosei(dut))

        after = inl.analyse(sweep(run_dir / "data_post.csv",
                                  source, ref, dut, bus, env_params))
        save_plot(run_dir, before, after)

        print(f"Largest DUT-REF difference: "
              f"{before['Diff'].abs().max() * 1e6:.2f} uV before, "
              f"{after['Diff'].abs().max() * 1e6:.2f} uV after")
    finally:
        try:
            if not adjusted:
                print("Not adjusted, restoring the original constants")
                write_hosei(dut, original)
        finally:
            dut.write("CAL:EXT:EEPROM:PROTECTION 0")
            try:
                source_off(source)
            except Exception as error:
                print(f"Could not switch the source off: {error}")


if __name__ == "__main__":
    main()
