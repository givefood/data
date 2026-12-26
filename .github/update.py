"""Fetch files from the Give Food API, and save each one only if it passes these checks:

- the download succeeded
- it parses as its format, and holds a list of records
- it doesn't have far fewer records than the file it replaces

A file that fails keeps its last good version. The others are still saved, then the script
exits with an error so the run shows as failed.

Usage: python3 .github/update.py foodbanks needs
Set ALLOW_SMALLER=true to accept a real drop in the number of records.
"""

import csv
import json
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import yaml

API = "https://www.givefood.org.uk/api/2"
FORMATS = {
    "foodbanks": ["csv", "geojson", "json", "xml", "yaml"],
    "locations": ["csv", "geojson", "json", "xml", "yaml"],
    "donationpoints": ["csv", "geojson", "json", "xml", "yaml"],
    "needs": ["csv", "json", "xml", "yaml"],
    "constituencies": ["csv", "json", "xml", "yaml"],
}
SMALLEST_SHARE = 0.8


def count_records(path, name, extension):
    """How many records a file holds. Raises an error if it isn't valid."""
    # JSON and XML that stop early don't parse, but CSV and YAML still can
    if extension in ("csv", "yaml") and not path.read_bytes().endswith(b"\n"):
        raise ValueError("empty or cut short")
    if extension == "csv":
        with open(path, encoding="utf-8", newline="") as file:
            header, *records = csv.reader(file, strict=True)
        if len(header) < 2 or any(len(record) != len(header) for record in records):
            raise ValueError("rows don't match the header")
    elif extension == "xml":
        records = ElementTree.parse(path).getroot()
        if records.tag != name:
            raise ValueError(f"expected <{name}>, found <{records.tag}>")
    elif extension == "yaml":
        with open(path, encoding="utf-8") as file:
            records = yaml.load(file, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    else:
        with open(path, encoding="utf-8") as file:
            records = json.load(file)
        if extension == "geojson":
            records = records["features"]
    if extension != "xml" and not isinstance(records, list):
        raise ValueError("not a list of records")
    if len(records) == 0:
        raise ValueError("no records")
    return len(records)


def update(name, extension, folder):
    target = Path(f"{name}.{extension}")
    download = Path(folder) / target
    subprocess.run(
        ["curl", "--fail", "--silent", "--show-error", "--max-time", "60"]
        + ["--retry", "3", "--retry-all-errors", "--output", download]
        + [f"{API}/{name}/?format={extension}"],
        check=True,
    )
    new = count_records(download, name, extension)
    if target.exists() and os.environ.get("ALLOW_SMALLER") != "true":
        old = count_records(target, name, extension)
        if new < old * SMALLEST_SHARE:
            raise ValueError(f"only {new} records, was {old}")
    target.write_bytes(download.read_bytes())
    print(f"{target}: {new} records")


def main(names):
    failed = False
    with tempfile.TemporaryDirectory() as folder:
        for name in names:
            for extension in FORMATS[name]:
                try:
                    update(name, extension, folder)
                except Exception as error:
                    failed = True
                    if isinstance(error, subprocess.CalledProcessError):
                        error = "download failed"
                    print(f"::error::{name}.{extension} not updated: {error}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
