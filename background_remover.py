#!/usr/bin/env python3
"""Remove a background using the four image corners and optional cut-out rules.

The base rule samples the four outermost corner pixels, builds an inclusive
per-channel RGB range, expands it by a tolerance (10 by default), and makes all
matching pixels transparent. Additional hard-coded color ranges, extra picked
colors and a normalized rectangular region can be removed in the same pass.

Run without arguments to launch the PyQt6 desktop UI. Use ``--cli`` (or pass
image files/options) for command-line batch processing.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_INPUT_DIR = PROJECT_DIR / "original_images"
DEFAULT_OUTPUT_DIR = PROJECT_DIR / "processed_images"

SUPPORTED_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".bmp",
    ".gif",
    ".tif",
    ".tiff",
}

#: Default outward expansion for every corner-sampled RGB channel and for
#: colors picked with the eyedropper. Change it here or with --tolerance.
DEFAULT_TOLERANCE = 10

def _validate_tolerance(tolerance: int) -> int:
    if not isinstance(tolerance, int) or isinstance(tolerance, bool):
        raise TypeError("tolerance must be an integer between 0 and 255.")
    if not 0 <= tolerance <= 255:
        raise ValueError("tolerance must be between 0 and 255.")
    return tolerance


@dataclass(frozen=True)
class RGBRange:
    """Inclusive per-channel RGB bounds."""

    r_min: int
    r_max: int
    g_min: int
    g_max: int
    b_min: int
    b_max: int

    @classmethod
    def from_corners(
        cls,
        corner_pixels: Iterable[tuple[int, int, int]],
        tolerance: int = DEFAULT_TOLERANCE,
    ) -> RGBRange:
        """Build the range spanned by the supplied corner colors.

        ``tolerance`` widens the range on every channel; the default is 10, so
        every channel's minimum is reduced and its maximum increased by 10.
        """

        colors = list(corner_pixels)
        if not colors:
            raise ValueError("At least one corner color is required.")
        tolerance = _validate_tolerance(tolerance)

        reds = [color[0] for color in colors]
        greens = [color[1] for color in colors]
        blues = [color[2] for color in colors]

        return cls(
            r_min=max(0, min(reds) - tolerance),
            r_max=min(255, max(reds) + tolerance),
            g_min=max(0, min(greens) - tolerance),
            g_max=min(255, max(greens) + tolerance),
            b_min=max(0, min(blues) - tolerance),
            b_max=min(255, max(blues) + tolerance),
        )

    @classmethod
    def from_color(
        cls,
        rgb: tuple[int, int, int],
        tolerance: int = DEFAULT_TOLERANCE,
    ) -> RGBRange:
        """Build a range around one picked color, expanded by tolerance."""

        tolerance = _validate_tolerance(tolerance)
        red, green, blue = rgb[:3]
        if any(not 0 <= channel <= 255 for channel in (red, green, blue)):
            raise ValueError("RGB channels must be between 0 and 255.")

        return cls(
            r_min=max(0, red - tolerance),
            r_max=min(255, red + tolerance),
            g_min=max(0, green - tolerance),
            g_max=min(255, green + tolerance),
            b_min=max(0, blue - tolerance),
            b_max=min(255, blue + tolerance),
        )

    @property
    def bounds(self) -> tuple[tuple[int, int], tuple[int, int], tuple[int, int]]:
        """Return ((R min, R max), (G min, G max), (B min, B max))."""

        return (
            (self.r_min, self.r_max),
            (self.g_min, self.g_max),
            (self.b_min, self.b_max),
        )

    def contains(self, rgb: tuple[int, int, int]) -> bool:
        """Return whether an RGB value is inside the inclusive range."""

        red, green, blue = rgb[:3]
        return (
            self.r_min <= red <= self.r_max
            and self.g_min <= green <= self.g_max
            and self.b_min <= blue <= self.b_max
        )


@dataclass(frozen=True)
class CustomColorRange:
    """A hand-written RGB range that removes matching colors.

    This is the structure stored in :data:`CUSTOM_COLOR_RANGES`. Edit that list
    directly in this file to add more hard-coded masks.
    """

    name: str
    red: tuple[int, int]
    green: tuple[int, int]
    blue: tuple[int, int]

    def __post_init__(self) -> None:
        for label, channel in (
            ("red", self.red),
            ("green", self.green),
            ("blue", self.blue),
        ):
            try:
                low, high = channel
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{label} must be a (low, high) pair.") from exc
            if not (isinstance(low, int) and isinstance(high, int)):
                raise TypeError(f"{label} bounds must be integers.")
            if not 0 <= low <= high <= 255:
                raise ValueError(
                    f"{label} bounds must satisfy 0 <= low <= high <= 255."
                )

    def to_rgb_range(self) -> RGBRange:
        return RGBRange(
            r_min=self.red[0],
            r_max=self.red[1],
            g_min=self.green[0],
            g_max=self.green[1],
            b_min=self.blue[0],
            b_max=self.blue[1],
        )

    def describe(self) -> str:
        return (
            f"{self.name}: "
            f"R {self.red[0]}–{self.red[1]} · "
            f"G {self.green[0]}–{self.green[1]} · "
            f"B {self.blue[0]}–{self.blue[1]}"
        )


#: Hard-coded custom ranges. Add or remove entries in this list.
#: The included example removes most saturated greens (the classic green
#: screen/chroma-key range). Delete or edit it if your images contain green
#: subject colors you want to keep.
CUSTOM_COLOR_RANGES: list[CustomColorRange] = [
    CustomColorRange(
        name="example_remove_green",
        red=(0, 120),
        green=(80, 255),
        blue=(0, 120),
    ),
    CustomColorRange(
        name="example_remove_green_edges",
        red=(0, 115),
        green=(140, 255),
        blue=(0, 155),
    ),
]


@dataclass(frozen=True)
class NormalizedRect:
    """A rectangle expressed as fractions (0–1) of an image's dimensions."""

    left: float
    top: float
    right: float
    bottom: float

    def __post_init__(self) -> None:
        values = (self.left, self.top, self.right, self.bottom)
        if any(not 0.0 <= value <= 1.0 for value in values):
            raise ValueError("Rectangle values must be between 0 and 1.")
        if self.left >= self.right or self.top >= self.bottom:
            raise ValueError("Rectangle must have a positive width and height.")

    def to_pixel_rect(self, width: int, height: int) -> tuple[int, int, int, int]:
        """Return half-open pixel bounds (left, top, right, bottom)."""

        if width <= 0 or height <= 0:
            raise ValueError("Image dimensions must be positive.")
        x1 = min(width - 1, max(0, round(self.left * width)))
        y1 = min(height - 1, max(0, round(self.top * height)))
        x2 = min(width, max(x1 + 1, round(self.right * width)))
        y2 = min(height, max(y1 + 1, round(self.bottom * height)))
        return x1, y1, x2, y2

    @classmethod
    def from_pixel_rect(
        cls,
        left: int,
        top: int,
        right: int,
        bottom: int,
        width: int,
        height: int,
    ) -> NormalizedRect:
        if width <= 0 or height <= 0:
            raise ValueError("Image dimensions must be positive.")
        if right <= left or bottom <= top:
            raise ValueError("Pixel rectangle must have a positive width and height.")
        return cls(
            left=max(0.0, min(1.0, left / width)),
            top=max(0.0, min(1.0, top / height)),
            right=max(0.0, min(1.0, right / width)),
            bottom=max(0.0, min(1.0, bottom / height)),
        )

    def describe_percent(self) -> str:
        return (
            f"左 {self.left * 100:.0f}% · 上 {self.top * 100:.0f}% · "
            f"右 {self.right * 100:.0f}% · 下 {self.bottom * 100:.0f}%"
        )


#: The default rectangle is the bottom-right 30% x 9% of each image, where
#: AI-generated labels/watermarks commonly appear. All images in a batch use
#: the same normalized region.
DEFAULT_REMOVE_RECT = NormalizedRect(left=0.70, top=0.91, right=1.0, bottom=1.0)


def corner_coordinates(width: int, height: int) -> dict[str, tuple[int, int]]:
    """Return the four outermost corner coordinates of an image."""

    if width < 2 or height < 2:
        raise ValueError("Image must be at least 2x2 pixels to define four corners.")

    return {
        "top_left": (0, 0),
        "bottom_right": (width - 1, height - 1),
        "top_right": (width - 1, 0),
        "bottom_left": (0, height - 1),
    }


def sample_corner_pixels(image: Image.Image) -> dict[str, tuple[int, int, int]]:
    """Read the RGB values at the four outermost corner pixels."""

    rgba = image.convert("RGBA")
    coordinates = corner_coordinates(*rgba.size)
    return {
        name: rgba.getpixel(position)[:3]
        for name, position in coordinates.items()
    }


def _channel_range_mask(
    channel: Image.Image,
    low: int,
    high: int,
) -> Image.Image:
    """Return a 0/255 mask for pixels whose channel value is in range."""

    lookup = [255 if low <= value <= high else 0 for value in range(256)]
    return channel.point(lookup)


def create_background_mask(
    image: Image.Image,
    color_range: RGBRange,
) -> Image.Image:
    """Create a 0/255 mask; 255 marks pixels that should be removed."""

    red, green, blue = image.convert("RGB").split()
    mask = _channel_range_mask(red, color_range.r_min, color_range.r_max)
    mask = ImageChops.darker(
        mask,
        _channel_range_mask(green, color_range.g_min, color_range.g_max),
    )
    return ImageChops.darker(
        mask,
        _channel_range_mask(blue, color_range.b_min, color_range.b_max),
    )


def create_removal_mask(
    image: Image.Image,
    color_ranges: Iterable[RGBRange],
    remove_rect: NormalizedRect | None = None,
) -> Image.Image:
    """Combine every color range and an optional rectangular area into one mask."""

    rgba = image.convert("RGBA")
    mask = Image.new("L", rgba.size, 0)
    for color_range in color_ranges:
        mask = ImageChops.lighter(mask, create_background_mask(rgba, color_range))

    if remove_rect is not None:
        x1, y1, x2, y2 = remove_rect.to_pixel_rect(*rgba.size)
        ImageDraw.Draw(mask).rectangle((x1, y1, x2 - 1, y2 - 1), fill=255)
    return mask


def default_custom_ranges() -> list[RGBRange]:
    """Return the hard-coded :data:`CUSTOM_COLOR_RANGES` as RGB ranges."""

    return [rule.to_rgb_range() for rule in CUSTOM_COLOR_RANGES]


def remove_background(
    image: Image.Image,
    tolerance: int = DEFAULT_TOLERANCE,
    *,
    custom_ranges: Iterable[RGBRange] | None = None,
    extra_color_ranges: Iterable[RGBRange] = (),
    remove_rect: NormalizedRect | None = DEFAULT_REMOVE_RECT,
) -> Image.Image:
    """Return an RGBA copy with the selected pixels transparent.

    Parameters
    ----------
    tolerance:
        Outward expansion (0–255) of every corner-sampled channel. Default 10.
    custom_ranges:
        Hard-coded extra ranges. ``None`` (the default) means use the list in
        :data:`CUSTOM_COLOR_RANGES`; pass an empty list to disable them.
    extra_color_ranges:
        Additional pixel ranges, typically built with
        :meth:`RGBRange.from_color` for colors picked in the GUI.
    remove_rect:
        Normalized rectangle to clear regardless of color. ``None`` disables
        the default bottom-right cut-out.
    """

    tolerance = _validate_tolerance(tolerance)
    rgba = image.convert("RGBA")
    corner_pixels = sample_corner_pixels(rgba)
    ranges: list[RGBRange] = [
        RGBRange.from_corners(corner_pixels.values(), tolerance=tolerance)
    ]

    if custom_ranges is None:
        ranges.extend(default_custom_ranges())
    else:
        ranges.extend(custom_ranges)
    ranges.extend(extra_color_ranges)

    mask = create_removal_mask(rgba, ranges, remove_rect)
    transparent = Image.new("RGBA", rgba.size, (0, 0, 0, 0))
    return Image.composite(transparent, rgba, mask)


def _find_images(directory: Path) -> list[Path]:
    return sorted(
        path
        for path in directory.iterdir()
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS
    )


def _byte_value(value: str) -> int:
    number = int(value)
    if not 0 <= number <= 255:
        raise argparse.ArgumentTypeError("must be between 0 and 255")
    return number


def _color_value(value: str) -> tuple[int, int, int]:
    parts = value.split(",")
    if len(parts) != 3:
        raise argparse.ArgumentTypeError("color must be formatted as R,G,B")
    try:
        red, green, blue = (int(part) for part in parts)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("color channels must be integers") from exc
    if any(not 0 <= channel <= 255 for channel in (red, green, blue)):
        raise argparse.ArgumentTypeError("color channels must be between 0 and 255")
    return red, green, blue


def _rect_value(values: list[float]) -> NormalizedRect:
    try:
        return NormalizedRect(*values)
    except (TypeError, ValueError) as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _print_analysis(
    corners: dict[str, tuple[int, int, int]],
    color_range: RGBRange,
    *,
    custom_enabled: bool,
    extra_ranges: Sequence[RGBRange],
    remove_rect: NormalizedRect | None,
) -> None:
    print("  corners:")
    for name, rgb in corners.items():
        print(f"    {name}: RGB{rgb}")
    print(f"  corner RGB range: {color_range.bounds}")
    print("  custom ranges:")
    if custom_enabled:
        if CUSTOM_COLOR_RANGES:
            for rule in CUSTOM_COLOR_RANGES:
                print(f"    {rule.describe()}")
        else:
            print("    (empty)")
    else:
        print("    disabled")
    if extra_ranges:
        print("  extra color ranges:")
        for index, extra_range in enumerate(extra_ranges, 1):
            print(f"    #{index}: {extra_range.bounds}")
    if remove_rect is None:
        print("  remove rect: disabled")
    else:
        print(f"  remove rect: {remove_rect.describe_percent()}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Make pixels inside the four-corner RGB range and extra removal "
            "rules transparent. Run with no arguments to open the PyQt6 UI, "
            "or add --cli to batch-process original_images in the terminal."
        )
    )
    parser.add_argument(
        "files",
        nargs="*",
        type=Path,
        help="Optional image files to process instead of scanning original_images.",
    )
    parser.add_argument(
        "-i",
        "--input-dir",
        type=Path,
        default=DEFAULT_INPUT_DIR,
        help=f"Directory scanned when no files are given (default: {DEFAULT_INPUT_DIR}).",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Directory receiving transparent PNG files (default: {DEFAULT_OUTPUT_DIR}).",
    )
    parser.add_argument(
        "--cli",
        action="store_true",
        help="Force command-line batch mode with the default folders.",
    )
    parser.add_argument(
        "--tolerance",
        type=_byte_value,
        default=DEFAULT_TOLERANCE,
        help=(
            "Expand every RGB channel outward by this amount; also used for "
            f"picked colors (default: {DEFAULT_TOLERANCE})."
        ),
    )
    parser.add_argument(
        "--no-custom-ranges",
        action="store_true",
        help="Do not apply the hard-coded CUSTOM_COLOR_RANGES list.",
    )
    parser.add_argument(
        "--extra-color",
        action="append",
        default=[],
        type=_color_value,
        metavar="R,G,B",
        help="Additional color to remove, repeatable; uses --tolerance.",
    )
    parser.add_argument(
        "--rect",
        nargs=4,
        type=float,
        metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
        help="Custom normalized removal rectangle, e.g. 0.7 0.91 1 1.",
    )
    parser.add_argument(
        "--no-remove-rect",
        action="store_true",
        help="Disable the default bottom-right rectangular removal.",
    )
    parser.add_argument(
        "--show-range",
        action="store_true",
        help="Print sampled corners, active ranges and the removal rectangle.",
    )
    return parser


def _launch_gui() -> int:
    try:
        from background_remover_gui import main as gui_main
    except ImportError as exc:
        print(f"PyQt6 is required for the GUI: {exc}", file=sys.stderr)
        print(
            'Install dependencies or run "python background_remover.py --cli" '
            "for command-line batch processing.",
            file=sys.stderr,
        )
        return 1
    return gui_main()


def main(argv: Sequence[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    if not raw_args or raw_args[0] == "--gui":
        return _launch_gui()

    parser = build_parser()
    args = parser.parse_args(raw_args)

    if args.no_remove_rect and args.rect is not None:
        parser.error("--rect and --no-remove-rect cannot be used together.")

    if args.no_remove_rect:
        remove_rect: NormalizedRect | None = None
    elif args.rect is not None:
        try:
            remove_rect = _rect_value(args.rect)
        except argparse.ArgumentTypeError as exc:
            parser.error(str(exc))
    else:
        remove_rect = DEFAULT_REMOVE_RECT

    custom_ranges = [] if args.no_custom_ranges else None
    extra_ranges = [RGBRange.from_color(rgb, args.tolerance) for rgb in args.extra_color]

    if args.files:
        input_files = list(args.files)
    else:
        if not args.input_dir.is_dir():
            print(f"Input directory not found: {args.input_dir}", file=sys.stderr)
            return 1
        input_files = _find_images(args.input_dir)
        if not input_files:
            print(f"No supported images found in: {args.input_dir}")
            print("Add images to original_images or pass image files on the command line.")
            return 0

    failures = 0
    for input_path in input_files:
        output_path = args.output_dir / f"{input_path.stem}_transparent.png"
        try:
            with Image.open(input_path) as source:
                result = remove_background(
                    source,
                    tolerance=args.tolerance,
                    custom_ranges=custom_ranges,
                    extra_color_ranges=extra_ranges,
                    remove_rect=remove_rect,
                )
                if args.show_range:
                    corners = sample_corner_pixels(source)
                    base_range = RGBRange.from_corners(
                        corners.values(),
                        tolerance=args.tolerance,
                    )

            output_path.parent.mkdir(parents=True, exist_ok=True)
            result.save(output_path, format="PNG", optimize=True)
        except (OSError, ValueError) as exc:
            failures += 1
            print(f"[FAILED] {input_path}: {exc}", file=sys.stderr)
            continue

        print(f"[OK] {input_path} -> {output_path}")
        if args.show_range:
            _print_analysis(
                corners,
                base_range,
                custom_enabled=not args.no_custom_ranges,
                extra_ranges=extra_ranges,
                remove_rect=remove_rect,
            )

    if failures:
        print(f"{failures} image(s) failed.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
