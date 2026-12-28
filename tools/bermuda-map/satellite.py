"""Offline Sentinel-2 preparation. Run with Python, Pillow and NumPy.

Pass the two original Copernicus Browser GeoTIFFs in True Color, Highlight order.
The source files are opened read-only. WebP assets and their registration are
written separately, with a comparison of candidate encodings in the console.
"""
import argparse
import hashlib
import io
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "app/static/wind-map/satellite"
SOURCE_DATE = "2026-12-15"


def read(path):
    with Image.open(path) as image:
        tags = image.tag_v2
        keys = tags[34735]
        geo = {keys[i]: keys[i+3] for i in range(4, len(keys), 4) if keys[i+1] == 0}
        if (geo.get(2048), geo.get(1025), image.mode, image.size) != (4326, 1, "RGB", (2500, 1632)):
            raise ValueError("Expected WGS84 pixel areas and 2500 × 1632 RGB")
        if tags[33922][:3] != (0, 0, 0) or 34264 in tags:
            raise ValueError("Unsupported GeoTIFF transform")
        west, north = tags[33922][3:5]
        dx, dy = tags[33550][:2]
        if min(dx, dy) <= 0:
            raise ValueError("Expected north-up pixels")
        bounds = [west, north - image.height * dy, west + image.width * dx, north]
        return image.copy(), bounds, [dx, dy]


def mercator(latitude):
    return math.asinh(math.tan(math.radians(latitude)))


def project(image, bounds):
    # Longitude maps linearly. Invert Mercator at each destination pixel centre
    # and interpolate only between neighbouring source rows, keeping all edges.
    west, south, east, north = bounds
    top, bottom = mercator(north), mercator(south)
    height = round(image.width * (top - bottom) / math.radians(east - west))
    rows = top - (np.arange(height) + 0.5) * (top - bottom) / height
    latitudes = np.degrees(np.arctan(np.sinh(rows)))
    source = np.clip((north - latitudes) * image.height / (north - south) - 0.5, 0, image.height - 1)
    index = source.astype(int)
    weight = (source - index)[:, None, None].astype(np.float32)
    rgb = np.asarray(image)
    result = rgb[index] * (1 - weight) + rgb[np.minimum(index+1, image.height-1)] * weight
    return Image.fromarray(np.rint(result).astype(np.uint8))


def feather_ocean(image):
    """Fade the outer water into the map background without moving any pixels."""
    # The southern shore is nearest to the crop. Keep its offshore reefs clear.
    def ramp(size, first, last):
        pixels = np.arange(size)
        distance = np.minimum(pixels / first, (size - 1 - pixels) / last)
        t = np.clip(distance, 0, 1)
        return t * t * (3 - 2 * t)

    scale = image.width / 2500
    horizontal = ramp(image.width, 180 * scale, 180 * scale)
    vertical = ramp(image.height, 160 * scale, 100 * scale)
    alpha = np.rint(255 * vertical[:, None] * horizontal).astype(np.uint8)
    result = image.copy()
    result.putalpha(Image.fromarray(alpha))
    return result


def encode(image, quality):
    output = io.BytesIO()
    image.save(output, format="WEBP", quality=quality, method=6)
    return output.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("true", type=Path)
    parser.add_argument("highlight", type=Path)
    args = parser.parse_args()
    true, bounds, degrees = read(args.true)
    highlight, other_bounds, other_degrees = read(args.highlight)
    if bounds != other_bounds or degrees != other_degrees:
        raise ValueError("The two GeoTIFF grids differ")
    true, highlight = project(true, bounds), project(highlight, bounds)
    muted = ImageEnhance.Color(Image.blend(true, highlight, .46)).enhance(.85)
    balanced = feather_ocean(Image.blend(muted, Image.new("RGB", true.size, "#0b2033"), .13))
    OUTPUT.mkdir(parents=True, exist_ok=True)
    info = dict(source="Copernicus Browser · Sentinel-2 L2A", date=SOURCE_DATE,
                source_crs="EPSG:4326", bounds=bounds, pixel_degrees=degrees,
                projection="EPSG:3857", size=true.size, variants={})
    print(bounds, true.size)
    for name, image in (("true", true), ("highlight", highlight), ("balanced", balanced)):
        for width, quality in [(1600, 82), (2000, 82), (2500, 76), (2500, 84), (2500, 90)]:
            sample = image if width == image.width else image.resize(
                (width, round(width * image.height / image.width)), Image.Resampling.LANCZOS)
            raw = encode(sample, quality)
            decoded = np.asarray(Image.open(io.BytesIO(raw)), dtype=np.float32)
            error = np.sqrt(np.mean((decoded - np.asarray(sample)) ** 2))
            print(name, width, quality, len(raw), "RMSE", round(error, 2))
            if width == 2500 and quality == (76 if name == "true" else 84):
                digest = hashlib.sha256(raw).hexdigest()
                filename = f"{name}-{digest[:12]}.webp"
                (OUTPUT / filename).write_bytes(raw)
                info["variants"][name] = dict(filename=filename, bytes=len(raw), sha256=digest, quality=quality)
                if name == "balanced":
                    info["variants"][name]["feather_pixels"] = dict(west=180, east=180, north=160, south=100)
    (OUTPUT / "registration.json").write_text(json.dumps(info, indent=2) + "\n")


if __name__ == "__main__":
    main()
