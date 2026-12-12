"""Load the FPV-DB open dataset (CC BY 4.0, https://fpv-db.com).

The dataset is not vendored here. Fetch motors.json from
https://github.com/fpvdb/fpv-db-data and pass its path to the CLI.
"""
import json


def num(v):
    """Coerce a dataset cell to float, or None. The export mixes numbers and strings."""
    if v is None:
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip())
    except ValueError:
        return None


def load_motors(path):
    with open(path) as fh:
        doc = json.load(fh)
    return doc


def bench_rows(motor):
    """Measured bench rows for one motor that carry rpm, current, voltage and throttle."""
    rows = []
    for x in (motor.get("specs", {}).get("thrust_table") or []):
        r = {
            "prop": x.get("prop_key") or x.get("prop"),
            "kv": num(x.get("kv")),
            "throttle": num(x.get("throttle")),
            "voltage_v": num(x.get("voltage_v")),
            "current_a": num(x.get("current_a")),
            "rpm": num(x.get("rpm")),
            "thrust_g": num(x.get("thrust_g")),
        }
        if any(r[k] is None for k in ("throttle", "voltage_v", "current_a", "rpm")):
            continue
        if r["rpm"] <= 0:
            continue
        rows.append(r)
    return rows
