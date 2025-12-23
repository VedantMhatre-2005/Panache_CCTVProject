"""
CUDA/Device Detection Test Script
Verifies GPU availability and PyTorch CUDA support
"""

def check_cuda_setup():
    """Check CUDA availability and PyTorch configuration"""
    print("=" * 70)
    print("PYTORCH & CUDA CONFIGURATION CHECK")
    print("=" * 70)
    
    try:
        import torch
        print(f"\n✓ PyTorch Version: {torch.__version__}")
        
        # Check CUDA availability
        cuda_available = torch.cuda.is_available()
        print(f"✓ CUDA Available: {cuda_available}")
        
        if cuda_available:
            device_count = torch.cuda.device_count()
            print(f"✓ CUDA Device Count: {device_count}")
            
            for i in range(device_count):
                device_name = torch.cuda.get_device_name(i)
                device_props = torch.cuda.get_device_properties(i)
                device_memory = device_props.total_memory / (1024**3)
                compute_capability = device_props.major, device_props.minor
                
                print(f"\n  Device {i}: {device_name}")
                print(f"    Memory: {device_memory:.1f} GB")
                print(f"    Compute Capability: {compute_capability[0]}.{compute_capability[1]}")
            
            # Test CUDA operations
            print("\n  Testing CUDA operations...")
            x = torch.randn(1000, 1000).cuda()
            y = torch.randn(1000, 1000).cuda()
            z = torch.matmul(x, y)
            print("  ✓ CUDA operations working correctly")
            
            print("\n" + "=" * 70)
            print("STATUS: ✅ GPU ACCELERATION ENABLED")
            print("=" * 70)
            print("\nYour system will use GPU for YOLO inference:")
            print("  • Expected inference time: 40-60ms per frame")
            print("  • FPS per camera: 12-15 FPS")
            print("  • Total dual camera throughput: 24-30 FPS")
            
        else:
            print("\n⚠ CUDA Not Available - Using CPU Mode")
            print("\nYour system will use CPU for YOLO inference:")
            print("  • Expected inference time: 200-400ms per frame (slower)")
            print("  • FPS per camera: 5-8 FPS")
            print("  • Total dual camera throughput: 10-16 FPS")
            
            print("\n" + "=" * 70)
            print("STATUS: ⚠️ CPU MODE (GPU NOT AVAILABLE)")
            print("=" * 70)
            
            print("\n💡 To enable GPU acceleration:")
            print("  1. Run this command in your terminal:")
            print("     pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu121")
            print("\n  2. Then restart the application")
            
    except ImportError as e:
        print(f"\n✗ Error importing PyTorch: {e}")
        print("\nPlease install PyTorch:")
        print("  pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu121")
    
    print("\n" + "=" * 70)

def check_ultralytics():
    """Check Ultralytics YOLO configuration"""
    print("\nULTRALYTICS CONFIGURATION")
    print("=" * 70)
    
    try:
        from ultralytics import YOLO
        import ultralytics
        
        print(f"✓ Ultralytics Version: {ultralytics.__version__}")
        
        # Check if model exists
        import os
        if os.path.exists('yolov11n.pt'):
            size = os.path.getsize('yolov11n.pt') / (1024**2)
            print(f"✓ yolov11n Model: Found ({size:.1f} MB)")
        else:
            print("⚠ yolov11n Model: Not found (will auto-download on first run)")
        
        print("\n✓ YOLO is ready to use")
        
    except ImportError as e:
        print(f"✗ Error importing Ultralytics: {e}")

def main():
    """Run all checks"""
    check_cuda_setup()
    check_ultralytics()
    
    print("\n" + "=" * 70)
    print("NEXT STEPS")
    print("=" * 70)
    print("\n1. Start your application:")
    print("   python app.py")
    print("\n2. The application will automatically:")
    print("   • Detect your GPU or fall back to CPU")
    print("   • Optimize YOLO inference for your device")
    print("   • Process dual camera streams efficiently")
    print("\n" + "=" * 70)

if __name__ == "__main__":
    main()
