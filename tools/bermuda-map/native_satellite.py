"""Offline 10 m Sentinel-2B map builder. Run with the three 20SLA COGs.

Inputs are the unscaled B04, B03 and B02 files for the product below. The
approved Browser exports are used for colour verification only. Output is
written to a review folder, with no changes to the live asset registration.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance
from pyproj import Transformer
from scipy.ndimage import map_coordinates

import satellite

PRODUCT = "S2B_MSIL2A_20261215T151349_N0513_R125_T20SLA_20261215T184500.SAFE"
BANDS = ("B04", "B03", "B02")


def read_native(folder):
    channels = []
    for band in BANDS:
        with Image.open(folder / f"pearl-{band}.tif") as image:
            tags = image.tag_v2
            if (image.size != (10980, 10980) or image.mode != "I;16"
                    or tags[33922][:5] != (0, 0, 0, 300000, 3600000)
                    or tags[33550][:2] != (10, 10) or 32620 not in tags[34735]):
                raise ValueError(f"Unexpected {band} grid")
            # Only the part of the native UTM grid surrounding the approved extent.
            channels.append(np.array(image.crop((1500, 400, 6040, 3420))))
    return np.stack(channels, axis=-1)


def coordinates(bounds, width, height, mercator):
    west, south, east, north = bounds
    lon = west + (np.arange(width) + .5) * (east - west) / width
    fraction = (np.arange(height) + .5) / height
    if mercator:
        top, bottom = satellite.mercator(north), satellite.mercator(south)
        lat = np.degrees(np.arctan(np.sinh(top - fraction * (top - bottom))))
    else:
        lat = north - fraction * (north - south)
    easting, northing = Transformer.from_crs(4326, 32620, always_xy=True).transform(
        *np.meshgrid(lon, lat))
    return (3600000 - northing) / 10 - 400.5, (easting - 300000) / 10 - 1500.5


# True Color transfer based on the Sentinel Hub L2A optimized visualization.
# https://custom-scripts.sentinel-hub.com/sentinel-2/l2a_optimized/
# The Browser exports match the unshifted digital numbers, including the
# linear dark-water range in Highlight Optimized. Verify against the exports.
def colors(raw):
    v = raw.astype(np.float32) / 10000
    r = np.clip(v / 3, 0, 1)
    a = .13 / 3
    adjusted = r * (1 - r * a) / (a + r * (1 - 2*a))
    light = ((adjusted + .01)**1.8 - .01**1.8) / (1.01**1.8 - .01**1.8)
    light = np.clip(1.2 * light - .2 * light.mean(axis=-1, keepdims=True), 0, 1)
    true = np.where(light <= .0031308, 12.92*light, 1.055*light**(1/2.4) - .055)
    highlight = np.where(v <= .15, 3*v, np.cbrt(.6*v))
    return [np.rint(np.clip(c*255,0,255)).astype('uint8') for c in (true,highlight)]


def verify(raw, bounds, exports):
    y, x = coordinates(bounds, 2500, 1632, False)
    reference = raw[np.rint(y).astype(int), np.rint(x).astype(int)]
    for path, result in zip(exports, colors(reference)):
        image, extent, _ = satellite.read(path)
        if extent != bounds:
            raise ValueError("Unexpected reference bounds")
        error = np.abs(np.asarray(image).astype(float) - result)
        print(path.name, "mean absolute RGB error", round(error.mean(), 3))
        if error.mean() > 2:
            raise ValueError("The native scene does not match the reference export")


def render(raw, bounds):
    west, south, east, north = bounds
    span = math.radians(east - west)
    height_span = satellite.mercator(north) - satellite.mercator(south)
    width = round(6378137 * math.cos(math.radians((south + north) / 2)) * span / 10)
    height = round(width * height_span / span)
    output = Image.new("RGB", (width, height))
    # Sample one continuous tile on the exact Leaflet footprint. Process in
    # strips to limit memory without introducing any tile joins or moving pixels.
    for start in range(0, height, 200):
        stop = min(height, start + 200)
        top = satellite.mercator(north)
        edge = lambda row: math.degrees(math.atan(math.sinh(top - height_span * row / height)))
        grid = coordinates([west, edge(stop), east, edge(start)], width, stop-start, True)
        if (grid[0].min() < 0 or grid[1].min() < 0 or grid[0].max() >= raw.shape[0]-1
                or grid[1].max() >= raw.shape[1]-1):
            raise ValueError("Source crop does not cover the footprint")
        sample = np.stack([map_coordinates(raw[..., i], grid, order=1, output=np.float32)
                           for i in range(3)], axis=-1)
        if np.any(sample == 0):
            raise ValueError("No-data pixel in source footprint")
        true, highlight = map(Image.fromarray, colors(sample))
        muted = ImageEnhance.Color(Image.blend(true, highlight, .46)).enhance(.85)
        output.paste(Image.blend(muted, Image.new("RGB", true.size, "#0b2033"), .13), (0, start))
    return satellite.feather_ocean(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bands", type=Path)
    parser.add_argument("true", type=Path)
    parser.add_argument("highlight", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    bounds = json.loads((satellite.OUTPUT / "registration.json").read_text())["bounds"]
    raw = read_native(args.bands)
    verify(raw, bounds, [args.true, args.highlight])
    image = render(raw, bounds)
    print("Native grid", image.size, bounds)
    image.save(args.output / "reference.png")
    for quality in (79, 83, 89):
        encoded = satellite.encode(image, quality)
        digest = hashlib.sha256(encoded).hexdigest()
        name = f"balanced10-{quality}-{digest[:12]}.webp"
        (args.output / name).write_bytes(encoded)
        print(name, len(encoded))


if __name__ == "__main__":
    main()
