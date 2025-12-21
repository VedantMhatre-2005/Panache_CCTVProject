"""
Performance Diagnostic Tool
Identifies bottlenecks in the dual camera pipeline
"""

import time
import psutil
import os

def diagnose_system():
    """Diagnose system performance issues"""
    
    print("=" * 80)
    print("DUAL CAMERA SYSTEM DIAGNOSTIC")
    print("=" * 80)
    
    # CPU Analysis
    print("\n🔍 CPU ANALYSIS")
    print("-" * 80)
    cpu_count = psutil.cpu_count()
    cpu_freq = psutil.cpu_freq()
    cpu_percent = psutil.cpu_percent(interval=1)
    
    print(f"Physical Cores: {psutil.cpu_count(logical=False)}")
    print(f"Logical Cores: {cpu_count}")
    print(f"Current Usage: {cpu_percent}%")
    print(f"Frequency: {cpu_freq.current:.2f} MHz")
    
    if cpu_percent > 80:
        print("⚠️  HIGH CPU USAGE - Might cause frame drops")
    else:
        print("✓ CPU usage normal")
    
    # Memory Analysis
    print("\n🔍 MEMORY ANALYSIS")
    print("-" * 80)
    memory = psutil.virtual_memory()
    print(f"Total RAM: {memory.total / (1024**3):.1f} GB")
    print(f"Used: {memory.used / (1024**3):.1f} GB ({memory.percent}%)")
    print(f"Available: {memory.available / (1024**3):.1f} GB")
    
    if memory.percent > 80:
        print("⚠️  HIGH MEMORY USAGE - Might cause GC pauses and frame drops")
    else:
        print("✓ Memory usage normal")
    
    # Disk I/O Analysis
    print("\n🔍 DISK I/O ANALYSIS")
    print("-" * 80)
    try:
        disk_io = psutil.disk_io_counters()
        print(f"Read Speed: {disk_io.read_bytes / (1024**2):.2f} MB")
        print(f"Write Speed: {disk_io.write_bytes / (1024**2):.2f} MB")
    except:
        print("Could not read disk I/O stats")
    
    # Process Analysis
    print("\n🔍 PROCESS ANALYSIS")
    print("-" * 80)
    
    processes_to_check = ['python.exe', 'ffmpeg.exe', 'mediamtx.exe', 'chrome.exe', 'firefox.exe']
    total_python_memory = 0
    
    for proc in psutil.process_iter(['pid', 'name', 'memory_percent', 'cpu_percent']):
        try:
            if any(proc.name().lower() == p.lower() for p in processes_to_check):
                memory_mb = proc.memory_info().rss / (1024**2)
                cpu_pct = proc.cpu_percent()
                print(f"{proc.name()}: {memory_mb:.1f} MB, CPU: {cpu_pct:.1f}%")
                
                if 'python' in proc.name().lower():
                    total_python_memory += memory_mb
        except:
            pass
    
    print(f"\nTotal Python Memory: {total_python_memory:.1f} MB")
    
    if total_python_memory > 500:
        print("⚠️  PYTHON MEMORY HIGH - Consider memory optimization")
    
    # GPU Analysis
    print("\n🔍 GPU ANALYSIS")
    print("-" * 80)
    try:
        import torch
        if torch.cuda.is_available():
            print(f"GPU: {torch.cuda.get_device_name(0)}")
            memory_allocated = torch.cuda.memory_allocated(0) / (1024**3)
            memory_reserved = torch.cuda.memory_reserved(0) / (1024**3)
            total_memory = torch.cuda.get_device_properties(0).total_memory / (1024**3)
            
            print(f"GPU Memory Allocated: {memory_allocated:.2f} / {total_memory:.1f} GB")
            print(f"GPU Memory Reserved: {memory_reserved:.2f} / {total_memory:.1f} GB")
            
            util_percent = (memory_allocated / total_memory) * 100
            if util_percent > 80:
                print(f"⚠️  GPU MEMORY HIGH ({util_percent:.1f}%) - Might cause slowdowns")
            else:
                print(f"✓ GPU memory normal ({util_percent:.1f}%)")
        else:
            print("GPU not available - Using CPU mode")
    except Exception as e:
        print(f"Could not read GPU stats: {e}")
    
    # Network Analysis
    print("\n🔍 NETWORK ANALYSIS")
    print("-" * 80)
    try:
        net_io = psutil.net_io_counters()
        print(f"Network Bytes Sent: {net_io.bytes_sent / (1024**2):.2f} MB")
        print(f"Network Bytes Recv: {net_io.bytes_recv / (1024**2):.2f} MB")
        print(f"Network Errors: {net_io.errin + net_io.errout}")
        print(f"Network Dropped: {net_io.dropin + net_io.dropout}")
        
        if net_io.errin + net_io.errout > 0:
            print("⚠️  NETWORK ERRORS DETECTED - Check RTSP connections")
    except:
        print("Could not read network stats")
    
    print("\n" + "=" * 80)
    print("RECOMMENDATIONS")
    print("=" * 80)
    
    if cpu_percent > 70:
        print("\n1. HIGH CPU USAGE:")
        print("   • Reduce YOLO image size (from 640 to 480)")
        print("   • Lower FPS target (from 15 to 10)")
        print("   • Reduce FFmpeg threads per stream")
        print("   • Disable FP16 if using CPU mode")
    
    if memory.percent > 70:
        print("\n2. HIGH MEMORY USAGE:")
        print("   • Reduce frame queue sizes")
        print("   • Disable stats file writes or batch them")
        print("   • Clear matplotlib/opencv caches")
        print("   • Restart application periodically")
    
    if total_python_memory > 400:
        print("\n3. PYTHON MEMORY HIGH:")
        print("   • Check for memory leaks in detection loop")
        print("   • Profile with memory_profiler")
        print("   • Reduce number of zones per camera")
    
    print("\n" + "=" * 80)

if __name__ == "__main__":
    diagnose_system()
