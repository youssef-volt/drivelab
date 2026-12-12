# Data attribution

**Dataset:** FPV-DB open dataset (FPV-DB: open dataset of FPV drone component specifications)
**Source:** https://github.com/fpvdb/fpv-db-data , exported from https://fpv-db.com
**DOI:** https://doi.org/10.5281/zenodo.23613812
**Licence:** CC BY 4.0. Attribution is required, with a link to fpv-db.com.
**Snapshot used:** `motors.json`, generated 2026-12-09, 200 motors.

Fields used here: per motor `brand`, `model`, `slug`, `specs.kv_options`, and the `specs.thrust_table` rows carrying `throttle`, `voltage_v`, `current_a`, `rpm`, `prop_key`. Rows without a published rpm are skipped, which is why only motors with bench rpm appear in the report.

The dataset is not copied into this repository. `motors.json` is fetched from the source above and stays out of version control. Any published table, page or image produced from it must credit fpv-db.com.

Caveat from the dataset's own README: specs are aggregated from manufacturer pages and retailer listings, and version differences are flagged in `note` fields. The fit inherits any error in those numbers.
