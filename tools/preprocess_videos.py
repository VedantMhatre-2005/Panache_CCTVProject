import os
import subprocess
import sys
import argparse

"""
Offline video preprocessor for smoother real-time YOLO inference.
- Downscales resolution to 480p (maintain aspect ratio with padding)
- Limits FPS to 15
- Transcodes to H.264 with low-latency tuning
- Sets GOP to 30 for predictable decode
- Removes audio

Usage:
  python tools/preprocess_videos.py <input_video_path> [<output_path>]
Examples:
  python tools/preprocess_videos.py test_server/test1.mp4
  python tools/preprocess_videos.py C:/videos/clip.mp4 C:/videos/clip_optimized.mp4
"""

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def find_ffmpeg():
    candidates = [
        os.path.join(PROJECT_ROOT, "test_server", "ffmpeg.exe"),
        r"C:/Users/vedan/Downloads/Panache_CCTVProject/ffmpeg-8.0.1-essentials_build/ffmpeg-8.0.1-essentials_build/bin/ffmpeg.exe",
        "ffmpeg",
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
        # allow 'ffmpeg' on PATH
        if c == "ffmpeg":
            return c
    raise FileNotFoundError("ffmpeg not found. Install or place ffmpeg.exe in test_server/")


def preprocess_video(
    input_path: str,
    output_path: str,
    width: int = 854,
    height: int = 480,
    fps: int = 15,
    crf: int = 26,
    bitrate: str | None = None,
    baseline: bool = False,
    nvenc: bool = False,
    blur_sigma: float | None = None,
):
    if not os.path.exists(input_path):
        raise FileNotFoundError(f"Input not found: {input_path}")
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    # 854x480 keeps 16:9, pad to exact size; tune for low-latency streaming
    # Build filter chain: scale -> pad -> fps -> optional blur
    vf_parts = [
        f"scale=w={width}:h={height}:force_original_aspect_ratio=decrease",
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2",
        f"fps={fps}",
    ]
    if blur_sigma and blur_sigma > 0:
        # Gaussian blur reduces high-frequency detail -> smaller bitrate, easier decode
        vf_parts.append(f"gblur=sigma={blur_sigma}")
    vf = ",".join(vf_parts)

    codec = "h264_nvenc" if nvenc else "libx264"
    profile = "baseline" if baseline else ("high" if not nvenc else "high")

    cmd = [
        find_ffmpeg(),
        "-y",
        "-i", input_path,
        "-vf", vf,
        "-c:v", codec,
        "-preset", "veryfast",
        "-tune", "zerolatency",
        "-profile:v", profile,
        *( ["-rc", "cbr"] if nvenc else [] ),
        *( ["-b:v", bitrate, "-maxrate", bitrate, "-bufsize", bitrate] if (bitrate and nvenc) else [] ),
        *( ["-crf", str(crf)] if not nvenc else [] ),
        # Decoder-friendly params for libx264
        *( ["-x264-params", "cabac=0:ref=1:bframes=0:scenecut=0:deblock=0"] if baseline and not nvenc else [] ),
        "-g", "30",           # keyint (GOP) size
        "-keyint_min", "30",
        "-sc_threshold", "0",
        *( ["-maxrate", bitrate, "-bufsize", bitrate] if (bitrate and not nvenc) else [] ),
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-an",
        output_path,
    ]

    print("Running:")
    print(" ".join(cmd))
    proc = subprocess.run(cmd)
    if proc.returncode != 0:
        raise RuntimeError("ffmpeg failed; see output above")
    print(f"✓ Wrote optimized video: {output_path}")


def main():
    parser = argparse.ArgumentParser(description="Offline video preprocessor for smoother real-time YOLO inference")
    parser.add_argument("input", help="Input video path")
    parser.add_argument("output", nargs="?", help="Output path (default: *_optimized.mp4)")
    parser.add_argument("--fps", type=int, default=15, help="Output FPS")
    parser.add_argument("--width", type=int, default=854, help="Output width")
    parser.add_argument("--height", type=int, default=480, help="Output height")
    parser.add_argument("--crf", type=int, default=26, help="CRF quality (lower=better quality)")
    parser.add_argument("--vbv", type=str, default=None, help="VBV maxrate/bufsize (e.g., 800k)")
    parser.add_argument("--baseline", action="store_true", help="Encode with H.264 baseline profile, CABAC off (easier to decode)")
    parser.add_argument("--nvenc", action="store_true", help="Use NVIDIA NVENC for faster encoding; use --vbv for bitrate")
    parser.add_argument("--blur", type=float, default=0.0, help="Gaussian blur sigma (e.g., 0.8 or 1.2)")
    args = parser.parse_args()

    input_path = args.input
    output_path = args.output
    if not output_path:
        base, ext = os.path.splitext(os.path.basename(input_path))
        output_path = os.path.join(
            os.path.dirname(input_path), f"{base}_optimized{ext or '.mp4'}"
        )

    preprocess_video(
        input_path,
        output_path,
        width=args.width,
        height=args.height,
        fps=args.fps,
        crf=args.crf,
        bitrate=args.vbv,
        baseline=args.baseline,
        nvenc=args.nvenc,
        blur_sigma=args.blur,
    )


if __name__ == "__main__":
    main()
