#!/usr/bin/env python3
"""
Dependency checker for Multi-Camera CCTV System
Run this before starting the application to ensure all packages are installed.
"""

import sys
import subprocess

def check_package(package_name, import_name=None, required=True):
    """Check if a package is installed."""
    if import_name is None:
        import_name = package_name

    try:
        __import__(import_name)
        print(f"✓ {package_name} is installed")
        return True
    except ImportError:
        if required:
            print(f"✗ {package_name} is NOT installed (required)")
        else:
            print(f"⚠ {package_name} is NOT installed (optional for GPU acceleration)")
        return False

def install_package(package_name):
    """Install a package using pip."""
    print(f"Installing {package_name}...")
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", package_name])
        print(f"✓ {package_name} installed successfully")
        return True
    except subprocess.CalledProcessError:
        print(f"✗ Failed to install {package_name}")
        return False

def main():
    print("Checking dependencies for Multi-Camera CCTV System...")
    print("=" * 50)

    # Required packages
    required_packages = [
        ("flask", "flask"),
        ("cv2", "cv2"),
        ("ultralytics", "ultralytics"),
        ("shapely", "shapely"),
        ("dotenv", "python-dotenv")
    ]

    # Optional packages (for GPU acceleration)
    optional_packages = [
        ("tensorrt", "tensorrt")
    ]

    missing_required = []
    missing_optional = []

    print("Checking required packages...")
    for package_name, import_name in required_packages:
        if not check_package(package_name, import_name, required=True):
            missing_required.append(package_name)

    print("\nChecking optional packages...")
    for package_name, import_name in optional_packages:
        if not check_package(package_name, import_name, required=False):
            missing_optional.append(package_name)

    print("\n" + "=" * 50)

    if missing_required:
        print(f"Missing required packages: {', '.join(missing_required)}")
        response = input("Do you want to install missing required packages? (y/n): ").lower().strip()

        if response == 'y' or response == 'yes':
            for package in missing_required:
                if not install_package(package):
                    print(f"Failed to install {package}. Please install manually: pip install {package}")
                    return False
        else:
            print("Please install missing required packages manually:")
            for package in missing_required:
                print(f"  pip install {package}")
            return False

    if missing_optional:
        print(f"\nOptional packages not found: {', '.join(missing_optional)}")
        print("These provide GPU acceleration. You can install them later with:")
        for package in missing_optional:
            print(f"  pip install {package}")
        print("The application will work without them but run on CPU only.")

    if not missing_required:
        print("✓ All required dependencies are installed!")
        if not missing_optional:
            print("✓ GPU acceleration packages are also available!")
        print("\nTo start the application:")
        print("  python app.py")
        print("  or")
        print("  run.bat (on Windows)")

    return True

if __name__ == "__main__":
    main()