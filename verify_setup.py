"""
Quick verification script for dual camera optimization
Run this to check if all components are properly set up
"""

import sys
import os

def check_file_exists(filepath, description):
    """Check if a file exists"""
    if os.path.exists(filepath):
        print(f"✓ {description}: Found")
        return True
    else:
        print(f"✗ {description}: Missing")
        return False

def check_imports():
    """Check if required packages are installed"""
    print("\n=== Checking Python Packages ===")
    packages = {
        'flask': 'Flask web framework',
        'cv2': 'OpenCV (opencv-python)',
        'ultralytics': 'YOLOv8 (ultralytics)',
        'numpy': 'NumPy',
        'shapely': 'Shapely for zone detection'
    }
    
    all_good = True
    for package, description in packages.items():
        try:
            __import__(package)
            print(f"✓ {description}: Installed")
        except ImportError:
            print(f"✗ {description}: Not installed")
            all_good = False
    
    return all_good

def check_files():
    """Check if all new files are created"""
    print("\n=== Checking New Files ===")
    
    base_path = os.path.dirname(os.path.abspath(__file__))
    
    files = [
        (os.path.join(base_path, 'services', 'dual_detect.py'), 
         'Dual camera detection service'),
        (os.path.join(base_path, 'routes', 'dual_stream_routes.py'), 
         'Dual stream routes'),
        (os.path.join(base_path, 'templates', 'dual_stream.html'), 
         'Dual stream template'),
        (os.path.join(base_path, 'static', 'css', 'dual_stream.css'), 
         'Dual stream CSS'),
        (os.path.join(base_path, 'DUAL_CAMERA_OPTIMIZATION.md'), 
         'Optimization documentation'),
        (os.path.join(base_path, 'yolov8n.pt'), 
         'YOLOv8 nano model'),
    ]
    
    all_good = True
    for filepath, description in files:
        if not check_file_exists(filepath, description):
            all_good = False
    
    return all_good

def check_ffmpeg():
    """Check if FFmpeg is accessible"""
    print("\n=== Checking FFmpeg ===")
    
    ffmpeg_path = r"C:/Users/vedan/Downloads/Panache_CCTVProject/ffmpeg-8.0.1-essentials_build/ffmpeg-8.0.1-essentials_build/bin/ffmpeg.exe"
    
    if os.path.exists(ffmpeg_path):
        print(f"✓ FFmpeg found at: {ffmpeg_path}")
        return True
    else:
        print(f"✗ FFmpeg not found at: {ffmpeg_path}")
        print("  Please update the path in services/dual_detect.py")
        return False

def check_gpu():
    """Check if GPU is available"""
    print("\n=== Checking GPU Availability ===")
    
    try:
        import torch
        if torch.cuda.is_available():
            gpu_name = torch.cuda.get_device_name(0)
            gpu_memory = torch.cuda.get_device_properties(0).total_memory / (1024**3)
            print(f"✓ GPU Available: {gpu_name}")
            print(f"✓ GPU Memory: {gpu_memory:.1f} GB")
            return True
        else:
            print("⚠ No GPU detected - will use CPU (slower)")
            print("  Note: You may need to install PyTorch with CUDA support")
            return False
    except ImportError:
        print("⚠ PyTorch not installed - cannot check GPU")
        print("  YOLOv8 will attempt to use GPU if available")
        return False

def estimate_performance():
    """Estimate expected performance based on system"""
    print("\n=== Performance Estimation ===")
    print("Based on Intel Core i7 240H + 8GB GPU:")
    print("  • Expected FPS per camera: 12-15 FPS")
    print("  • Total processing throughput: 24-30 FPS")
    print("  • GPU utilization: 50-70%")
    print("  • CPU utilization: 40-60%")
    print("  • Estimated latency: < 200ms")
    print("  • Memory usage: 2-4 GB RAM")

def main():
    """Run all verification checks"""
    print("=" * 60)
    print("DUAL CAMERA OPTIMIZATION VERIFICATION")
    print("=" * 60)
    
    results = []
    
    # Check imports
    results.append(("Packages", check_imports()))
    
    # Check files
    results.append(("Files", check_files()))
    
    # Check FFmpeg
    results.append(("FFmpeg", check_ffmpeg()))
    
    # Check GPU
    results.append(("GPU", check_gpu()))
    
    # Show performance estimate
    estimate_performance()
    
    # Summary
    print("\n" + "=" * 60)
    print("VERIFICATION SUMMARY")
    print("=" * 60)
    
    all_passed = all(result for _, result in results)
    
    for component, passed in results:
        status = "✓ PASS" if passed else "✗ FAIL"
        print(f"{component}: {status}")
    
    print("=" * 60)
    
    if all_passed:
        print("\n✓ All checks passed! Ready to run dual camera system.")
        print("\nTo start the application:")
        print("  python app.py")
        print("\nThen navigate to:")
        print("  http://localhost:5000")
        print("\nAdd 2+ cameras and click 'View First Two Cameras Side-by-Side'")
    else:
        print("\n⚠ Some checks failed. Please review the issues above.")
        print("\nCommon fixes:")
        print("  • Install missing packages: pip install -r requirements.txt")
        print("  • Update FFmpeg path in services/dual_detect.py")
        print("  • Ensure YOLOv8 model is downloaded (will auto-download on first run)")
    
    print("\n" + "=" * 60)

if __name__ == "__main__":
    main()
