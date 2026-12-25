"""Convert a MOV or image to a GIF. Run without arguments to choose a file."""

import argparse
import math
import subprocess
import tempfile
from pathlib import Path

try:
    import imageio_ffmpeg
    from PIL import Image, ImageOps, ImageSequence
except ImportError:
    raise SystemExit("Install the dependencies with: python3 -m pip install -r requirements.txt")


def choose_file():
    try:
        from tkinter import TclError, Tk, filedialog
    except ImportError:
        raise SystemExit("Pass the file path as an argument, e.g. python3 converter.py clip.mov")

    try:
        root = Tk()
    except TclError:
        raise SystemExit("No display available. Pass the file path as an argument.")
    root.withdraw()
    try:
        return filedialog.askopenfilename(title="Choose a MOV or image to convert")
    finally:
        root.destroy()


def save_image(source, destination, size):
    with Image.open(source) as image:
        if not getattr(image, "is_animated", False):
            mode = "RGBA" if "A" in image.getbands() or "transparency" in image.info else "RGB"
            still = ImageOps.exif_transpose(image).convert(mode)
            still.thumbnail((size, size), Image.Resampling.LANCZOS)
            still.save(destination)
            return

        frames = []
        durations = []
        for frame in ImageSequence.Iterator(image):
            resized = frame.convert("RGBA")
            resized.thumbnail((size, size), Image.Resampling.LANCZOS)
            frames.append(resized)
            durations.append(frame.info.get("duration", 100))
        frames[0].save(
            destination, save_all=True, append_images=frames[1:],
            duration=durations, loop=0, disposal=2,
        )


def save_video(source, destination, size, fps, limit):
    # Generate a palette per frame so long clips can be processed as a stream.
    filters = (
        f"fps={fps}:round=up,"
        f"scale='min(iw,{size})':'min(ih,{size})':force_original_aspect_ratio=decrease,"
        "split[a][b];[a]palettegen=stats_mode=single[p];"
        "[b][p]paletteuse=new=1:dither=bayer"
    )
    command = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-loglevel", "error", "-y",
        "-i", str(source), "-map", "0:v:0", "-vf", filters, "-loop", "0",
        # Stop oversized attempts early. Only complete GIFs below the limit are kept.
        "-fs", str(limit + 1), str(destination),
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        raise ValueError(result.stderr.strip() or "FFmpeg could not read the video.")


def convert(source, limit):
    if not source.is_file():
        raise ValueError(f"File not found: {source}")

    video = source.suffix.lower() in {".mov", ".mp4", ".m4v"}
    # Keep the whole clip. Lower resolution and frame rate only when needed.
    attempts = [(640, 15), (480, 12), (360, 10), (240, 8), (160, 6), (96, 5)]
    if not video:
        attempts.insert(0, (1600, None))

    with tempfile.TemporaryDirectory(dir=source.parent) as folder:
        temp = Path(folder) / "converted.gif"
        for attempt, (size, fps) in enumerate(attempts):
            if attempt:
                print(f"Over the size limit. Retrying at up to {size} pixels…")
            if video:
                save_video(source, temp, size, fps, limit)
            else:
                save_image(source, temp, size)
            length = temp.stat().st_size
            if not length:
                raise ValueError("No frames found in the input file.")
            if length <= limit:
                break
        else:
            raise ValueError("Could not fit the GIF. Try a shorter clip or increase --max-mb.")

        output = source.with_suffix(".gif")
        number = 1
        while output.exists():
            output = source.with_name(f"{source.stem} ({number}).gif")
            number += 1
        return temp.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", help="MOV, MP4, PNG, JPEG, WebP or other image")
    parser.add_argument("--max-mb", type=float, default=10, help="Size limit in MB (default 10)")
    args = parser.parse_args()
    if not math.isfinite(args.max_mb) or args.max_mb <= 0:
        parser.error("--max-mb must be a positive number")

    filename = args.file or choose_file()
    if not filename:
        return
    try:
        output = convert(Path(filename).expanduser().absolute(), int(args.max_mb * 1_000_000))
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"Conversion failed: {error}\n")
    print(f"Saved {output} ({output.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
