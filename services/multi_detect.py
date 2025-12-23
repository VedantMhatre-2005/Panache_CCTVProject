import cv2
from ultralytics import YOLO
from utils.zones import load_zones, check_point_in_zones
import json
import os
import numpy as np
import time
import subprocess
import threading
import queue
from concurrent.futures import ThreadPoolExecutor
import multiprocessing as mp
from pathlib import Path
import shutil

# Prevent OpenCV from oversubscribing CPU threads
try:
    cv2.setNumThreads(0)
except Exception:
    pass

# Check CUDA availability
try:
    import torch
    CUDA_AVAILABLE = torch.cuda.is_available()
    if CUDA_AVAILABLE:
        DEVICE = 0  # Use first GPU
        DEVICE_NAME = torch.cuda.get_device_name(0)
        # Let cuDNN pick optimal algorithms for current shapes
        try:
            torch.backends.cudnn.benchmark = True
        except Exception:
            pass
        print(f"✓ CUDA Available: {DEVICE_NAME}")
    else:
        DEVICE = 'cpu'
        DEVICE_NAME = "CPU"
        print("⚠ CUDA not available. Using CPU (slower inference)")
except Exception as e:
    CUDA_AVAILABLE = False
    DEVICE = 'cpu'
    DEVICE_NAME = "CPU"
    print(f"⚠ Error checking CUDA: {e}. Using CPU")

class OptimizedMultiVideoCamera:
    """
    Manages multiple video streams in a grid layout with multithreading for optimal performance.
    Optimized for Intel i7 240H with 8GB GPU and 16GB RAM.
    """

    def __init__(self, rtsp_urls, cam_ids, use_subprocess_ffmpeg=True):
        """
        Initialize multi video camera processing with threading.

        Args:
            rtsp_urls (list): List of RTSP URLs for cameras
            cam_ids (list): List of camera IDs
            use_subprocess_ffmpeg (bool): Use FFmpeg subprocess for capture
        """
        self.rtsp_urls = rtsp_urls
        self.cam_ids = cam_ids
        self.num_cameras = len(cam_ids)
        self.use_subprocess_ffmpeg = use_subprocess_ffmpeg

        # Optimized parameters for smoother multi-camera playback
        # Adjusted frame size for grid layout
        self.frame_width = 640
        self.frame_height = 360

        # Tunables with environment overrides
        self.target_fps = int(os.getenv('MULTI_TARGET_FPS', '10'))
        self.conf_threshold = 0.5

        # Inference tuning
        self.yolo_imgsz = int(os.getenv('YOLO_IMGSZ', '256'))
        self.max_detections = 20

        # JPEG encode tuning
        self.jpeg_quality = int(os.getenv('JPEG_QUALITY', '60'))

        # Optional slight blur on output before JPEG (kernel size; 0 disables)
        try:
            self.output_blur_kernel = int(os.getenv('OUTPUT_BLUR', '0'))
        except Exception:
            self.output_blur_kernel = 0

        # Lightweight runtime preprocessing (enhance contrast for YOLO)
        self.enable_runtime_preprocessing = True

        # Annotation flags (backend): draw detection boxes or zones overlays
        try:
            self.annotate_bboxes = bool(int(os.getenv('ANNOTATE_BBOXES', '1')))
        except Exception:
            self.annotate_bboxes = True
        try:
            self.annotate_zones = bool(int(os.getenv('ANNOTATE_ZONES', '0')))
        except Exception:
            self.annotate_zones = False

        # TensorRT optimization support (3-5x speedup on NVIDIA GPUs)
        # Force disable TensorRT for now since it's not properly installed
        self.use_tensorrt = False  # os.getenv('USE_TENSORRT', '0').lower() in ('1', 'true', 'yes')
        self.tensorrt_dir = 'models/tensorrt'

        print(f"DEBUG: TensorRT disabled for compatibility - using PyTorch model")

        # Frame skipping for performance tuning (process every Nth frame)
        self.frame_skip_rate = int(os.getenv('FRAME_SKIP_RATE', '3'))  # More aggressive skipping for multi-camera
        if self.frame_skip_rate < 1:
            self.frame_skip_rate = 1

        # Zone overlap threshold for partial bbox inclusion (0.0..1.0)
        try:
            self.zone_overlap_threshold = float(os.getenv('ZONE_OVERLAP_THRESHOLD', '0.5'))
        except Exception:
            self.zone_overlap_threshold = 0.5

        # Frame queues for each camera (size 1 to minimize latency)
        self.frame_queues = [queue.Queue(maxsize=1) for _ in range(self.num_cameras)]
        self.result_queues = [queue.Queue(maxsize=1) for _ in range(self.num_cameras)]

        # Capture objects
        self.caps = [None] * self.num_cameras
        self.ffmpeg_processes = [None] * self.num_cameras
        self.raw_image_size = self.frame_width * self.frame_height * 3

        # Initialize captures for all cameras
        for i in range(self.num_cameras):
            self._initialize_capture(i)

        # Connection status
        self.is_connected = [cap is not None for cap in self.caps]

        # YOLO models - using separate instances for parallel processing
        model_path = self._get_or_convert_model()
        self.models = []
        for i in range(self.num_cameras):
            model = YOLO(model_path)
            model.fuse()  # Fuse model layers for speed
            self.models.append(model)

        # Store device for inference
        self.device = DEVICE
        self.device_name = DEVICE_NAME

        print(f"Models initialized on device: {self.device_name}")
        if self.frame_skip_rate > 1:
            print(f"✓ Frame skipping enabled: process 1 of every {self.frame_skip_rate} frames")
        if self.use_tensorrt and CUDA_AVAILABLE:
            print(f"✓ TensorRT optimization will be enabled (converts .pt to .engine on first run)")

        # Zone and stats files for each camera
        self.zones_files = [f'data/zones_{cam_id}.json' for cam_id in self.cam_ids]
        self.stats_files = [f'data/stats_{cam_id}.json' for cam_id in self.cam_ids]
        os.makedirs('data', exist_ok=True)

        # Frame skip counters
        self.frame_skip_counters = [0] * self.num_cameras

        # Caches and timing
        self.zones_cache = {}
        self.zones_lock = threading.Lock()
        self.last_stats_write = {cam_id: 0.0 for cam_id in self.cam_ids}
        self.proc_time_avg = {cam_id: 0.0 for cam_id in self.cam_ids}
        
        # Cumulative vehicle tracking per camera
        self.total_vehicles = {cam_id: 0 for cam_id in self.cam_ids}
        self.vehicle_type_totals = {cam_id: {} for cam_id in self.cam_ids}
        self.zone_vehicle_totals = {cam_id: {} for cam_id in self.cam_ids}
        
        # Tracking state
        self.counted_track_ids = {cam_id: set() for cam_id in self.cam_ids}  # Global unique IDs per camera
        self.zone_counted_track_ids = {cam_id: {} for cam_id in self.cam_ids}  # Zone-specific unique IDs per camera
        
        self.detection_timeout = 30  # Frames before forgetting a detection

        # Vehicle class IDs
        self.vehicle_class_ids = {
            2: 'car',
            3: 'motorcycle',
            5: 'bus',
            7: 'truck',
        }

        # Threading locks for each camera
        self.locks = [threading.Lock() for _ in range(self.num_cameras)]

        # Thread executor for parallel processing
        self.executor = ThreadPoolExecutor(max_workers=self.num_cameras * 2)

        # Control flags
        self.running = True

        # Start capture threads for each camera
        self.capture_threads = []
        for i in range(self.num_cameras):
            thread = threading.Thread(target=self._capture_loop, args=(i,), daemon=True)
            self.capture_threads.append(thread)
            thread.start()

        # Start detection threads for each camera
        self.detection_threads = []
        for i in range(self.num_cameras):
            thread = threading.Thread(target=self._detection_loop, args=(i,), daemon=True)
            self.detection_threads.append(thread)
            thread.start()

    def _initialize_capture(self, cam_index):
        """Initialize capture for a specific camera."""
        try:
            if self.use_subprocess_ffmpeg:
                # Use FFmpeg subprocess for more reliable RTSP streaming
                ffmpeg_cmd = [
                    'ffmpeg',
                    '-rtsp_transport', 'tcp',
                    '-i', self.rtsp_urls[cam_index],
                    '-f', 'rawvideo',
                    '-pix_fmt', 'bgr24',
                    '-vf', f'scale={self.frame_width}:{self.frame_height}',
                    '-r', str(self.target_fps),
                    '-'
                ]

                self.ffmpeg_processes[cam_index] = subprocess.Popen(
                    ffmpeg_cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    bufsize=self.raw_image_size
                )
                print(f"✓ FFmpeg capture initialized for camera {self.cam_ids[cam_index]}")
            else:
                # Use OpenCV VideoCapture
                self.caps[cam_index] = cv2.VideoCapture(self.rtsp_urls[cam_index])
                self.caps[cam_index].set(cv2.CAP_PROP_FRAME_WIDTH, self.frame_width)
                self.caps[cam_index].set(cv2.CAP_PROP_FRAME_HEIGHT, self.frame_height)
                self.caps[cam_index].set(cv2.CAP_PROP_FPS, self.target_fps)
                print(f"✓ OpenCV capture initialized for camera {self.cam_ids[cam_index]}")

        except Exception as e:
            print(f"✗ Failed to initialize capture for camera {self.cam_ids[cam_index]}: {e}")
            self.caps[cam_index] = None
            if self.ffmpeg_processes[cam_index]:
                self.ffmpeg_processes[cam_index].terminate()

    def _get_or_convert_model(self):
        """Get model path, converting to TensorRT if needed and available."""
        model_path = 'yolov11n.pt'

        # Check if TensorRT is actually available
        tensorrt_available = False
        if self.use_tensorrt and CUDA_AVAILABLE:
            try:
                import tensorrt as trt
                tensorrt_available = True
            except ImportError:
                print("⚠ TensorRT not installed. Using PyTorch model (slower but compatible)")
                tensorrt_available = False

        if tensorrt_available:
            engine_path = f'{self.tensorrt_dir}/yolov11n.engine'
            if not os.path.exists(engine_path):
                print("Converting YOLO model to TensorRT format...")
                os.makedirs(self.tensorrt_dir, exist_ok=True)

                # Load and convert model
                model = YOLO(model_path)
                try:
                    model.export(format='engine', device=0, imgsz=self.yolo_imgsz)
                    shutil.move('yolov11n.engine', engine_path)
                    print(f"✓ TensorRT model saved to {engine_path}")
                    return engine_path
                except Exception as e:
                    print(f"⚠ TensorRT conversion failed: {e}. Using PyTorch model.")
                    return model_path
            else:
                return engine_path

        return model_path

    def _capture_loop(self, cam_index):
        """Capture loop for a specific camera."""
        while self.running:
            try:
                if self.use_subprocess_ffmpeg and self.ffmpeg_processes[cam_index]:
                    # Read from FFmpeg subprocess
                    raw_frame = self.ffmpeg_processes[cam_index].stdout.read(self.raw_image_size)
                    if len(raw_frame) == self.raw_image_size:
                        frame = np.frombuffer(raw_frame, dtype=np.uint8).reshape((self.frame_height, self.frame_width, 3))
                        frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    else:
                        time.sleep(0.1)
                        continue
                elif self.caps[cam_index] and self.caps[cam_index].isOpened():
                    # Read from OpenCV
                    ret, frame = self.caps[cam_index].read()
                    if not ret:
                        time.sleep(0.1)
                        continue
                    frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    frame = cv2.resize(frame, (self.frame_width, self.frame_height))
                else:
                    time.sleep(0.1)
                    continue

                # Try to put frame in queue (non-blocking)
                try:
                    self.frame_queues[cam_index].put_nowait(frame)
                except queue.Full:
                    # Remove old frame and add new one
                    try:
                        self.frame_queues[cam_index].get_nowait()
                        self.frame_queues[cam_index].put_nowait(frame)
                    except queue.Empty:
                        pass

            except Exception as e:
                print(f"Error in capture loop for camera {self.cam_ids[cam_index]}: {e}")
                time.sleep(0.5)

    def _detection_loop(self, cam_index):
        """Detection loop for a specific camera."""
        cam_id = self.cam_ids[cam_index]

        while self.running:
            try:
                # Get frame from queue
                try:
                    frame = self.frame_queues[cam_index].get(timeout=1)
                except queue.Empty:
                    continue

                # Frame skipping for performance
                self.frame_skip_counters[cam_index] += 1
                if self.frame_skip_counters[cam_index] % self.frame_skip_rate != 0:
                    continue

                start_time = time.time()

                # Runtime preprocessing
                if self.enable_runtime_preprocessing:
                    # Enhance contrast for better YOLO detection
                    lab = cv2.cvtColor(frame, cv2.COLOR_RGB2LAB)
                    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
                    lab[:, :, 0] = clahe.apply(lab[:, :, 0])
                    frame = cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)

                # Run inference with tracking
                # Use ByteTrack for robust tracking across frames
                results = self.models[cam_index].track(frame, persist=True, conf=self.conf_threshold, max_det=self.max_detections, device=self.device, verbose=False, tracker="bytetrack.yaml")

                # Process detections
                current_frame_detections = {}  # Track unique vehicles in current frame (by zone and type)
                annotated_frame = frame.copy()
                zone_detection_count = [0] * 10  # Max 10 zones

                if results and len(results) > 0:
                    result = results[0]

                    # Load zones for this camera
                    zones = self._load_zones_cached(cam_id, self.zones_files[cam_index])
                    
                    # Initialize zone tracking sets if needed
                    if cam_id not in self.zone_counted_track_ids:
                        self.zone_counted_track_ids[cam_id] = {}
                    
                    for z_idx in range(len(zones)):
                        if z_idx not in self.zone_counted_track_ids[cam_id]:
                            self.zone_counted_track_ids[cam_id][z_idx] = set()

                    # Process each detection
                    if result.boxes is not None and result.boxes.id is not None:
                        boxes = result.boxes
                        for i, box in enumerate(boxes.xyxy):
                            x1, y1, x2, y2 = box.cpu().numpy()
                            conf = boxes.conf[i].cpu().numpy()
                            cls = int(boxes.cls[i].cpu().numpy())
                            
                            # Get track ID
                            track_id = int(boxes.id[i]) if boxes.id is not None else None

                            # Only process vehicle classes
                            if cls in self.vehicle_class_ids:
                                vehicle_type = self.vehicle_class_ids[cls]

                                # Check if detection is in any zone
                                center_x = (x1 + x2) / 2
                                center_y = (y1 + y2) / 2

                                # Extract polygons from zones data
                                polygons_only = [zone['points'] for zone in zones if 'points' in zone]

                                zone_idx = check_point_in_zones((center_x, center_y), polygons_only)

                                if zone_idx != -1:
                                    # Track current frame detections (for real-time display)
                                    frame_key = f"{zone_idx}_{vehicle_type}"
                                    if frame_key not in current_frame_detections:
                                        current_frame_detections[frame_key] = 0
                                    current_frame_detections[frame_key] += 1
                                    
                                    # Count unique vehicles using track ID
                                    if track_id is not None:
                                        # Global unique count for this camera
                                        if track_id not in self.counted_track_ids[cam_id]:
                                            self.counted_track_ids[cam_id].add(track_id)
                                            self.total_vehicles[cam_id] = self.total_vehicles.get(cam_id, 0) + 1
                                            self.vehicle_type_totals[cam_id][vehicle_type] = \
                                                self.vehicle_type_totals[cam_id].get(vehicle_type, 0) + 1
                                        
                                        # Zone-specific unique count
                                        if track_id not in self.zone_counted_track_ids[cam_id][zone_idx]:
                                            self.zone_counted_track_ids[cam_id][zone_idx].add(track_id)
                                            
                                            # Update zone totals
                                            if zone_idx < len(zones):
                                                zone_name = zones[zone_idx].get('name', f'Zone {zone_idx}')
                                                if zone_name not in self.zone_vehicle_totals[cam_id]:
                                                    self.zone_vehicle_totals[cam_id][zone_name] = 0
                                                self.zone_vehicle_totals[cam_id][zone_name] += 1
                                    
                                    # Draw bounding box if enabled
                                    if self.annotate_bboxes:
                                        cv2.rectangle(annotated_frame, (int(x1), int(y1)), (int(x2), int(y2)), (0, 255, 0), 2)
                                        label = f'{vehicle_type} {conf:.2f}'
                                        if track_id is not None:
                                            label += f' ID:{track_id}'
                                        cv2.putText(annotated_frame, label, (int(x1), int(y1)-10),
                                                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)

                    # Draw zones if enabled
                    if self.annotate_zones and zones:
                        for zone in zones:
                            points = np.array(zone['points'], np.int32)
                            cv2.polylines(annotated_frame, [points], True, (255, 0, 0), 2)
                            if points.size > 0:
                                centroid = np.mean(points, axis=0)
                                cv2.putText(annotated_frame, zone['name'], (int(centroid[0])-20, int(centroid[1])),
                                           cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 0, 0), 2)

                # Calculate processing time
                proc_time = (time.time() - start_time) * 1000  # ms

                # Update moving average
                alpha = 0.1
                self.proc_time_avg[cam_id] = alpha * proc_time + (1 - alpha) * self.proc_time_avg[cam_id]

                # Calculate FPS
                fps = 1000 / self.proc_time_avg[cam_id] if self.proc_time_avg[cam_id] > 0 else 0

                # Clean up old tracked detections (forget vehicles that haven't been seen for too long)
                # Note: With ByteTrack, we don't need manual cleanup of tracked_detections based on position
                # But we might want to clear old IDs from memory if the set gets too large over days
                if len(self.counted_track_ids[cam_id]) > 10000:
                    # Reset if too many IDs (simple strategy for long running)
                    # In a real production system, you'd want a more sophisticated expiration
                    pass

                # Prepare stats
                stats = {
                    'processing_time': round(self.proc_time_avg[cam_id], 2),
                    'fps': round(fps, 2),
                    'current_frame_vehicles': current_frame_detections,  # Real-time vehicles in zones
                    'total_vehicles': self.total_vehicles.get(cam_id, 0),  # Cumulative unique vehicles
                    'vehicle_type_counts': self.vehicle_type_totals.get(cam_id, {}),  # Cumulative by type
                    'zone_vehicle_counts': list(self.zone_vehicle_totals.get(cam_id, {}).values()),
                    'timestamp': time.time()
                }

                # Write stats periodically
                current_time = time.time()
                if current_time - self.last_stats_write[cam_id] > 1.0:  # Update every second
                    with self.locks[cam_index]:
                        with open(self.stats_files[cam_index], 'w') as f:
                            json.dump(stats, f, indent=2)
                    self.last_stats_write[cam_id] = current_time

                # Try to put result in queue (non-blocking)
                try:
                    self.result_queues[cam_index].put_nowait(annotated_frame)
                except queue.Full:
                    # Remove old result and add new one
                    try:
                        self.result_queues[cam_index].get_nowait()
                        self.result_queues[cam_index].put_nowait(annotated_frame)
                    except queue.Empty:
                        pass

            except Exception as e:
                print(f"Error in detection loop for camera {cam_id}: {e}")
                time.sleep(0.1)

    def generate(self):
        """
        Generate combined grid video stream.
        Yields JPEG frames for Flask streaming.
        """
        last_frames = [None] * self.num_cameras

        while True:
            try:
                # Get latest processed frames from all cameras
                frames_updated = False
                for i in range(self.num_cameras):
                    try:
                        last_frames[i] = self.result_queues[i].get_nowait()
                        frames_updated = True
                    except queue.Empty:
                        pass

                # If we have frames from all cameras, combine them in a grid
                if all(frame is not None for frame in last_frames):
                    # Create grid layout
                    grid_cols = int(np.ceil(np.sqrt(self.num_cameras)))
                    grid_rows = int(np.ceil(self.num_cameras / grid_cols))

                    # Resize frames to fit grid cells
                    cell_width = self.frame_width // grid_cols
                    cell_height = self.frame_height // grid_rows

                    resized_frames = []
                    for frame in last_frames:
                        resized = cv2.resize(frame, (cell_width, cell_height))
                        resized_frames.append(resized)

                    # Create grid
                    grid_rows_list = []
                    for row in range(grid_rows):
                        row_frames = []
                        for col in range(grid_cols):
                            idx = row * grid_cols + col
                            if idx < self.num_cameras:
                                row_frames.append(resized_frames[idx])
                            else:
                                # Fill empty cells with black
                                black_frame = np.zeros((cell_height, cell_width, 3), dtype=np.uint8)
                                row_frames.append(black_frame)
                        grid_rows_list.append(np.hstack(row_frames))

                    combined_frame = np.vstack(grid_rows_list)

                    # Optional slight blur to reduce high-frequency noise before JPEG
                    k = self.output_blur_kernel
                    if k and k % 2 == 1 and k >= 3:
                        try:
                            combined_frame = cv2.GaussianBlur(combined_frame, (k, k), 0)
                        except Exception:
                            pass

                    # Add camera labels
                    label_y = 20
                    for i, cam_id in enumerate(self.cam_ids):
                        row = i // grid_cols
                        col = i % grid_cols
                        label_x = col * cell_width + 10
                        label_y_pos = row * cell_height + label_y
                        cv2.putText(combined_frame, f'Cam {cam_id}', (label_x, label_y_pos),
                                   cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)

                    # Encode to JPEG with configured quality
                    _, jpeg = cv2.imencode('.jpg', combined_frame, [cv2.IMWRITE_JPEG_QUALITY, self.jpeg_quality])
                    yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + jpeg.tobytes() + b'\r\n')
                else:
                    time.sleep(0.01)

            except Exception as e:
                print(f"Error in generate: {e}")
                time.sleep(0.1)

    def cleanup(self):
        """Clean up resources."""
        self.running = False

        # Wait for threads to finish
        for thread in self.capture_threads:
            if thread.is_alive():
                thread.join(timeout=2)

        for thread in self.detection_threads:
            if thread.is_alive():
                thread.join(timeout=2)

        # Close FFmpeg processes
        for process in self.ffmpeg_processes:
            if process:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()

        # Shutdown executor
        self.executor.shutdown(wait=False)

        print("Multi camera system cleaned up")

    def __del__(self):
        """Destructor."""
        self.cleanup()

    def _load_zones_cached(self, cam_id, zones_file):
        """Load zones with mtime-based caching to avoid repeated disk reads."""
        try:
            mtime = os.path.getmtime(zones_file)
        except Exception:
            mtime = 0.0
        with self.zones_lock:
            cached = self.zones_cache.get(cam_id)
            if cached and cached['mtime'] == mtime:
                return cached['zones']

            # Load from file
            zones = load_zones(zones_file)
            self.zones_cache[cam_id] = {'mtime': mtime, 'zones': zones}
            return zones