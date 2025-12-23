#!/usr/bin/env python3
"""Quick test to verify YOLO model loading works"""

import sys
import os

# Test 1: Try to load YOLOv11n
print("=" * 60)
print("Testing YOLO Model Loading")
print("=" * 60)

try:
    from ultralytics import YOLO
    
    print("\n[TEST 1] Attempting to load YOLOv11n...")
    model_v11 = YOLO('yolov11n.pt')
    print("✓ YOLOv11n loaded successfully!")
    sys.exit(0)
    
except FileNotFoundError as e:
    print(f"❌ YOLOv11n not found locally: {e}")
    print("\n[TEST 2] Falling back to yolov11n...")
    try:
        model_v8 = YOLO('yolov11n.pt')
        print("✓ yolov11n loaded successfully!")
        sys.exit(0)
    except Exception as e2:
        print(f"❌ yolov11n also failed: {e2}")
        sys.exit(1)
        
except Exception as e:
    print(f"❌ Unexpected error: {type(e).__name__}: {e}")
    print("\n[TEST 2] Falling back to yolov11n...")
    try:
        model_v8 = YOLO('yolov11n.pt')
        print("✓ yolov11n loaded successfully!")
        sys.exit(0)
    except Exception as e2:
        print(f"❌ yolov11n also failed: {e2}")
        sys.exit(1)
