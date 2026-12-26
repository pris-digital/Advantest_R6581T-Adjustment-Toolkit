# R6581T Adjustment Toolkit
Transfer the linearity of a better multimeter to your Advantest R6581T.

⚠️ The latest release is untested after code cleanup. Please refer to tag v1.0 for a tested but buggier version. ⚠️

The toolkit steps a DC voltage source through the 10 V range, reads the R6581T
and a reference DMM at every point, computes new integral non-linearity (INL)
correction constants, writes them to the meter and then measures again to show
what changed.

![Correction coefficients](resources/INLCOEFF.png)

## Results

In the sample run in `Generated/`, the largest difference from the 3458A over
the measured points went from about 7 µV to 0.83 µV, under 0.1 ppm of the 10 V
range. With a Datron 4805 and a 3458A, results around ±0.1 µV/V are typical for
this setup at the larger set points.

The R6581T can only become as linear as the reference, plus the noise and drift
of your run. The source matters much less: both meters read it at nearly the
same time, so it mainly has to be stable.

## What you need

| Role | Used here |
|---|---|
| Meter being adjusted | Advantest R6581T |
| Reference DMM | HP 3458A |
| DC source | Datron 4805 calibrator |
| GPIB interface | USB-CDC GPIB adapter |
| Environment log | BME280 on I²C (for example on a Raspberry Pi) |

Software: Python 3, the packages in `requirements.txt`, and a `GPIBPrologix`
module providing a pyvisa-like `ResourceManager` (not included).

```bash
pip install -r requirements.txt
```

PNG export needs `kaleido`, which may also need a Chrome installation. If
plotting fails, the run continues.

## Before you start

- **Record your constants.** Every run saves them to
  `original_hosei.txt`. Keep a copy of the very first one somewhere safe.
- Let all instruments warm up fully, in a room with a stable temperature.
- Connect the source output to both DMMs in parallel, with low-thermal leads.
- The script assumes zero and gain calibration of the meter are already in
  order. It adjusts linearity (and the negative-side gain), nothing else.

## Setup

Edit the settings at the top of `Code/Hosei.py`:

| Setting | Meaning | Default |
|---|---|---|
| `ADAPTER_PORT` | Serial port of the GPIB adapter | `/dev/ttyACM0` |
| `SOURCE_ADDR`, `REF_ADDR`, `DUT_ADDR` | GPIB addresses | 30, 22, 16 |
| `BME280_BUS`, `BME280_ADDR` | Environment sensor | 1, `0x76` |
| `SWEEPS` | Sweeps averaged per measurement | 2 |
| `READINGS` | Readings per set point | 3 |
| `SETTLE_S` | Settling time after a source change | 40 s |
| `NPLC` | Integration time of both DMMs | 100 |
| `ZERO_FIRST` | Clear H0–H15 before measuring | `True` |

`SWEEPS` is a trade-off: more sweeps average out DMM noise, but give thermal
drift more time to creep in.

For a different source or reference, change the functions under
"instrument specific functions".

## Running

```bash
python3 Code/Hosei.py
```

With the defaults it takes roughly an hour at 50 Hz mains. The steps are:

1. Back up the current constants.
2. Configure the instruments and clear H0–H15 (if `ZERO_FIRST`).
3. Sweep 16 set points in random order.
4. Compute the new constants, write them to RAM and read them back.
5. Sweep again to verify.

If the run fails or you press Ctrl+C before the new constants are accepted, the
script writes the original ones back.

Each run gets its own folder, `runs/<date-time>/`:

| File | Content |
|---|---|
| `original_hosei.txt` | Constants before the run |
| `data.csv` | Readings before adjustment |
| `new_hosei.txt` | Constants written by the run |
| `data_post.csv` | Verification readings |
| `inl_evaluation_plots.html` / `.png` | Difference to reference before and after, with a zoom near 0 V |

To redraw the plot of a finished run:

```bash
python3 Code/plot.py runs/<date-time>
```

## Saving the result

**The script only changes RAM. A power cycle brings the old constants back.**

Check the verification plot first. To keep the result, send these yourself,
without switching the meter off in between:

```
CAL:EXT:EEPROM:PROTECTION 1
CAL:INT:DCV:HOSEI:STORE 0
CAL:INT:DCV:HOSEI:STORE 1
   ... one command per constant ...
CAL:INT:DCV:HOSEI:STORE 15
CAL:EXT:EEPROM:PROTECTION 0
```

## Going back

- **Not stored yet:** power cycle the meter.
- **Already stored:** write the values 0–15 from your `original_hosei.txt` with
  `CAL:INT:DCV:HOSEI <number>,<value>`, then store them as above.

## How it works

Both meters have their 0 V offset and +10 V gain removed, so only the shape of
the error remains. The difference between the two is the INL to cancel. The
meter corrects it with a piecewise linear function, and each constant is the
slope of one segment:

| Constant | Segment |
|---|---|
| H0–H4 | 0 to +10 V, in 2 V steps |
| H5–H9 | 0 to −0.1 V, in 20 mV steps |
| H10 | −0.1 to −2 V |
| H11–H14 | −2 to −10 V, in 2 V steps |
| H15 | Gain multiplier for negative voltages |

The math is in `Code/inl.py` and follows section 14.3 of the service manual in
`resources/`. That file needs no instruments, so you can rerun the analysis on
logged data:

```python
import pandas as pd, inl   # run from inside Code/

result = inl.analyse(pd.read_csv("../runs/<date-time>/data.csv"))
print(inl.coefficients(result["Diff"]))
```

The printed values assume the sweep was taken with cleared constants.

## Troubleshooting

| Symptom | Check |
|---|---|
| `No reading from the reference DMM` | GPIB address, cabling, adapter port |
| `-113, Undefined header` on the meter | Service commands need `CAL:EXT:EEPROM:PROTECTION 1` |
| `Read-back mismatch` | GPIB communication, then compare with your backup |
| Verification is noisy or worse | Temperature stability, leads, warm-up, more `SETTLE_S` |

## Use at your own risk

This writes calibration constants in an instrument. Understand the commands
before storing anything to EEPROM, and keep your backup.
