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

class OptimizedDualVideoCamera:
    """
    Manages dual video streams side-by-side with multithreading for optimal performance.
    Optimized for Intel i7 240H with 8GB GPU and 16GB RAM.
    """

    def __init__(self, rtsp_url_1, rtsp_url_2, cam_id_1, cam_id_2, use_subprocess_ffmpeg=True):
        """
        Initialize dual video camera processing with threading.
        
        Args:
            rtsp_url_1 (str): RTSP URL for left camera
            rtsp_url_2 (str): RTSP URL for right camera
            cam_id_1 (str): ID for left camera
            cam_id_2 (str): ID for right camera
            use_subprocess_ffmpeg (bool): Use FFmpeg subprocess for capture
        """
        self.rtsp_url_1 = rtsp_url_1
        self.rtsp_url_2 = rtsp_url_2
        self.cam_id_1 = cam_id_1
        self.cam_id_2 = cam_id_2
        self.use_subprocess_ffmpeg = use_subprocess_ffmpeg
        
        # Optimized parameters for smoother dual-camera playback
        # Increased to 854x480 for better dashboard visibility
        self.frame_width = 854
        self.frame_height = 480
        # Tunables with environment overrides
        self.target_fps = int(os.getenv('DUAL_TARGET_FPS', '12'))
        self.conf_threshold = 0.5

        # Inference tuning
        self.yolo_imgsz = int(os.getenv('YOLO_IMGSZ', '320'))
        self.max_detections = 30

        # JPEG encode tuning
        self.jpeg_quality = int(os.getenv('JPEG_QUALITY', '70'))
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
        self.use_tensorrt = os.getenv('USE_TENSORRT', '0').lower() in ('1', 'true', 'yes')
        self.tensorrt_dir = 'models/tensorrt'
        
        # Frame skipping for performance tuning (process every Nth frame)
        self.frame_skip_rate = int(os.getenv('FRAME_SKIP_RATE', '1'))  # 1 = no skip, 2 = skip 1 of 2, etc.
        if self.frame_skip_rate < 1:
            self.frame_skip_rate = 1
        self.frame_skip_counter_1 = 0
        self.frame_skip_counter_2 = 0

        # Zone overlap threshold for partial bbox inclusion (0.0..1.0)
        try:
            self.zone_overlap_threshold = float(os.getenv('ZONE_OVERLAP_THRESHOLD', '0.5'))
        except Exception:
            self.zone_overlap_threshold = 0.5

        # Frame queues (size 1 to minimize latency and stale frames)
        self.frame_queue_1 = queue.Queue(maxsize=1)
        self.frame_queue_2 = queue.Queue(maxsize=1)
        self.result_queue_1 = queue.Queue(maxsize=1)
        self.result_queue_2 = queue.Queue(maxsize=1)
        
        # Capture objects
        self.cap_1 = None
        self.cap_2 = None
        self.ffmpeg_process_1 = None
        self.ffmpeg_process_2 = None
        self.raw_image_size = self.frame_width * self.frame_height * 3
        
        # Initialize captures
        self._initialize_capture_1()
        self._initialize_capture_2()
        
        # Connection status
        self.is_connected_1 = self.cap_1 is not None
        self.is_connected_2 = self.cap_2 is not None
        
        # YOLO models - using two separate instances for parallel processing
        # Upgraded to YOLO v11 (nano) for better accuracy with optional TensorRT conversion
        # Optimized for GPU with lower precision and batch processing
        model_path = self._get_or_convert_model()
        self.model_1 = YOLO(model_path)
        self.model_1.fuse()  # Fuse model layers for speed
        self.model_2 = YOLO(model_path)
        self.model_2.fuse()
        
        # Store device for inference
        self.device = DEVICE
        self.device_name = DEVICE_NAME
        
        print(f"Models initialized on device: {self.device_name}")
        if self.frame_skip_rate > 1:
            print(f"✓ Frame skipping enabled: process 1 of every {self.frame_skip_rate} frames")
        if self.use_tensorrt and CUDA_AVAILABLE:
            print(f"✓ TensorRT optimization will be enabled (converts .pt to .engine on first run)")
        
        # Zone and stats files
        self.zones_file_1 = f'data/zones_{cam_id_1}.json'
        self.zones_file_2 = f'data/zones_{cam_id_2}.json'
        self.stats_file_1 = f'data/stats_{cam_id_1}.json'
        self.stats_file_2 = f'data/stats_{cam_id_2}.json'
        os.makedirs('data', exist_ok=True)

        # Caches and timing
        self.zones_cache = {}
        self.zones_lock = threading.Lock()
        self.last_stats_write = {self.cam_id_1: 0.0, self.cam_id_2: 0.0}
        self.proc_time_avg = {self.cam_id_1: 0.0, self.cam_id_2: 0.0}
        
        # Vehicle class IDs
        self.vehicle_class_ids = {
            2: 'car',
            3: 'motorcycle',
            5: 'bus',
            7: 'truck',
        }
        
        # Threading locks
        self.lock_1 = threading.Lock()
        self.lock_2 = threading.Lock()
        
        # Thread executor for parallel processing
        self.executor = ThreadPoolExecutor(max_workers=4)
        
        # Control flags
        self.running = True
        
        # Start capture threads
        self.capture_thread_1 = threading.Thread(target=self._capture_loop_1, daemon=True)
        self.capture_thread_2 = threading.Thread(target=self._capture_loop_2, daemon=True)
        self.capture_thread_1.start()
        self.capture_thread_2.start()
        
        # Start detection threads
        self.detection_thread_1 = threading.Thread(target=self._detection_loop_1, daemon=True)
        self.detection_thread_2 = threading.Thread(target=self._detection_loop_2, daemon=True)
        self.detection_thread_1.start()
        self.detection_thread_2.start()

    def _initialize_capture_1(self):
        """Initialize video capture for camera 1."""
        if self.use_subprocess_ffmpeg:
            try:
                command = [
                    r"C:/Users/vedan/Downloads/Panache_CCTVProject/ffmpeg-8.0.1-essentials_build/ffmpeg-8.0.1-essentials_build/bin/ffmpeg.exe",
                    '-rtsp_transport', 'tcp',
                    '-i', self.rtsp_url_1,
                    '-fflags', 'nobuffer',
                    '-flags', 'low_delay',
                    '-probesize', '32000',
                    '-analyzeduration', '0',
                    '-use_wallclock_as_timestamps', '1',
                    '-vf', f'scale={self.frame_width}:{self.frame_height}:force_original_aspect_ratio=decrease,pad={self.frame_width}:{self.frame_height}:(ow-iw)/2:(oh-ih)/2',
                    '-f', 'image2pipe',
                    '-pix_fmt', 'bgr24',
                    '-vcodec', 'rawvideo',
                    '-threads', '2',  # Limit threads per stream
                    '-an',
                    '-'
                ]
                self.ffmpeg_process_1 = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=10**8)
                self.cap_1 = "ffmpeg_subprocess"
                print(f"Camera 1 ({self.cam_id_1}) initialized successfully")
            except Exception as e:
                print(f"Failed to initialize camera 1: {e}")
                self.ffmpeg_process_1 = None
                self.cap_1 = None
        else:
            self.cap_1 = cv2.VideoCapture(self.rtsp_url_1, cv2.CAP_FFMPEG)
            self.cap_1.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            self.cap_1.set(cv2.CAP_PROP_FPS, self.target_fps)

    def _initialize_capture_2(self):
        """Initialize video capture for camera 2."""
        if self.use_subprocess_ffmpeg:
            try:
                command = [
                    r"C:/Users/vedan/Downloads/Panache_CCTVProject/ffmpeg-8.0.1-essentials_build/ffmpeg-8.0.1-essentials_build/bin/ffmpeg.exe",
                    '-rtsp_transport', 'tcp',
                    '-i', self.rtsp_url_2,
                    '-fflags', 'nobuffer',
                    '-flags', 'low_delay',
                    '-probesize', '32000',
                    '-analyzeduration', '0',
                    '-use_wallclock_as_timestamps', '1',
                    '-vf', f'scale={self.frame_width}:{self.frame_height}:force_original_aspect_ratio=decrease,pad={self.frame_width}:{self.frame_height}:(ow-iw)/2:(oh-ih)/2',
                    '-f', 'image2pipe',
                    '-pix_fmt', 'bgr24',
                    '-vcodec', 'rawvideo',
                    '-threads', '2',  # Limit threads per stream
                    '-an',
                    '-'
                ]
                self.ffmpeg_process_2 = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=10**8)
                self.cap_2 = "ffmpeg_subprocess"
                print(f"Camera 2 ({self.cam_id_2}) initialized successfully")
            except Exception as e:
                print(f"Failed to initialize camera 2: {e}")
                self.ffmpeg_process_2 = None
                self.cap_2 = None
        else:
            self.cap_2 = cv2.VideoCapture(self.rtsp_url_2, cv2.CAP_FFMPEG)
            self.cap_2.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            self.cap_2.set(cv2.CAP_PROP_FPS, self.target_fps)

    def _capture_loop_1(self):
        """Continuous capture loop for camera 1 with frame skipping support."""
        frame_interval = 1.0 / self.target_fps
        last_time = time.time()
        
        while self.running:
            try:
                current_time = time.time()
                if current_time - last_time < frame_interval:
                    time.sleep(0.001)
                    continue
                
                last_time = current_time
                
                if self.use_subprocess_ffmpeg and self.ffmpeg_process_1:
                    raw_frame = self.ffmpeg_process_1.stdout.read(self.raw_image_size)
                    if raw_frame and len(raw_frame) == self.raw_image_size:
                        frame = np.frombuffer(raw_frame, np.uint8).reshape((self.frame_height, self.frame_width, 3))
                        # Frame skipping: only enqueue every Nth frame
                        if self.frame_skip_counter_1 == 0 and not self.frame_queue_1.full():
                            self.frame_queue_1.put(frame)
                        self.frame_skip_counter_1 = (self.frame_skip_counter_1 + 1) % self.frame_skip_rate
                    else:
                        time.sleep(0.1)
                else:
                    if isinstance(self.cap_1, cv2.VideoCapture) and self.cap_1.isOpened():
                        ret, frame = self.cap_1.read()
                        if ret:
                            frame = cv2.resize(frame, (self.frame_width, self.frame_height))
                            # Frame skipping: only enqueue every Nth frame
                            if self.frame_skip_counter_1 == 0 and not self.frame_queue_1.full():
                                self.frame_queue_1.put(frame)
                            self.frame_skip_counter_1 = (self.frame_skip_counter_1 + 1) % self.frame_skip_rate
                    else:
                        time.sleep(0.1)
            except Exception as e:
                print(f"Error in capture loop 1: {e}")
                time.sleep(0.1)

    def _capture_loop_2(self):
        """Continuous capture loop for camera 2 with frame skipping support."""
        frame_interval = 1.0 / self.target_fps
        last_time = time.time()
        
        while self.running:
            try:
                current_time = time.time()
                if current_time - last_time < frame_interval:
                    time.sleep(0.001)
                    continue
                
                last_time = current_time
                
                if self.use_subprocess_ffmpeg and self.ffmpeg_process_2:
                    raw_frame = self.ffmpeg_process_2.stdout.read(self.raw_image_size)
                    if raw_frame and len(raw_frame) == self.raw_image_size:
                        frame = np.frombuffer(raw_frame, np.uint8).reshape((self.frame_height, self.frame_width, 3))
                        # Frame skipping: only enqueue every Nth frame
                        if self.frame_skip_counter_2 == 0 and not self.frame_queue_2.full():
                            self.frame_queue_2.put(frame)
                        self.frame_skip_counter_2 = (self.frame_skip_counter_2 + 1) % self.frame_skip_rate
                    else:
                        time.sleep(0.1)
                else:
                    if isinstance(self.cap_2, cv2.VideoCapture) and self.cap_2.isOpened():
                        ret, frame = self.cap_2.read()
                        if ret:
                            frame = cv2.resize(frame, (self.frame_width, self.frame_height))
                            # Frame skipping: only enqueue every Nth frame
                            if self.frame_skip_counter_2 == 0 and not self.frame_queue_2.full():
                                self.frame_queue_2.put(frame)
                            self.frame_skip_counter_2 = (self.frame_skip_counter_2 + 1) % self.frame_skip_rate
                    else:
                        time.sleep(0.1)
            except Exception as e:
                print(f"Error in capture loop 2: {e}")
                time.sleep(0.1)

    def _detection_loop_1(self):
        """Detection processing loop for camera 1."""
        while self.running:
            try:
                frame = self.frame_queue_1.get(timeout=1.0)
                # Drain queue to get the newest frame (avoid stale frames)
                while True:
                    try:
                        frame = self.frame_queue_1.get_nowait()
                    except queue.Empty:
                        break
                result = self._process_frame(frame, self.model_1, self.cam_id_1, 
                                             self.zones_file_1, self.stats_file_1, 
                                             self.lock_1)
                if not self.result_queue_1.full():
                    self.result_queue_1.put(result)
            except queue.Empty:
                continue
            except Exception as e:
                print(f"Error in detection loop 1: {e}")

    def _detection_loop_2(self):
        """Detection processing loop for camera 2."""
        while self.running:
            try:
                frame = self.frame_queue_2.get(timeout=1.0)
                # Drain queue to get the newest frame (avoid stale frames)
                while True:
                    try:
                        frame = self.frame_queue_2.get_nowait()
                    except queue.Empty:
                        break
                result = self._process_frame(frame, self.model_2, self.cam_id_2, 
                                             self.zones_file_2, self.stats_file_2, 
                                             self.lock_2)
                if not self.result_queue_2.full():
                    self.result_queue_2.put(result)
            except queue.Empty:
                continue
            except Exception as e:
                print(f"Error in detection loop 2: {e}")

    def _process_frame(self, frame, model, cam_id, zones_file, stats_file, lock):
        """
        Process a single frame with detection and zone analysis.
        Optimized for speed with GPU acceleration.
        """
        start_time = time.time()
        zones_data = self._load_zones_cached(cam_id, zones_file)
        
        # Frame dimensions (zones should already be in frame coordinates from frontend)
        frame_h, frame_w = frame.shape[:2]
        
        print(f"DEBUG {cam_id}: frame size={frame_w}x{frame_h}, zones_data count={len(zones_data)}")
        
        polygons_only = []
        valid_zones = []
        for zone in zones_data:
            if isinstance(zone, dict) and 'points' in zone and isinstance(zone['points'], list):
                # Zones are already scaled to frame coordinates (854x480) from frontend
                # No additional scaling needed
                scaled_points = zone['points']
                
                print(f"DEBUG {cam_id}: Zone '{zone.get('name', 'unknown')}' has {len(scaled_points)} points")
                polygons_only.append(scaled_points)
                valid_zones.append(zone)
        
        try:
            # YOLO detection with optimizations
            desired_class_ids = list(self.vehicle_class_ids.keys())
            
            # Use FP16 only if on GPU, CPU doesn't support it efficiently
            use_half = isinstance(self.device, int) or (isinstance(self.device, str) and self.device != 'cpu')
            # Optional lightweight preprocessing for better detections on low-quality streams
            src_frame = frame
            if self.enable_runtime_preprocessing:
                try:
                    src_frame = self._preprocess_frame(frame)
                except Exception:
                    src_frame = frame

            try:
                results = model.predict(
                    source=src_frame, 
                    conf=self.conf_threshold, 
                    verbose=False, 
                    classes=desired_class_ids,
                    device=self.device,  # Use detected device (GPU or CPU)
                    half=use_half,  # Use FP16 for GPU, FP32 for CPU
                    imgsz=self.yolo_imgsz,
                    max_det=self.max_detections
                )
            except Exception as e:
                msg = str(e)
                # Handle CUDA runtime failures by falling back to CPU
                if ('CUDA' in msg and 'error' in msg) or ('no kernel image' in msg):
                    print(f"⚠ GPU inference error on {cam_id}: {msg}. Falling back to CPU.")
                    self._fallback_to_cpu()
                    use_half = False
                    results = model.predict(
                        source=src_frame,
                        conf=self.conf_threshold,
                        verbose=False,
                        classes=desired_class_ids,
                        device='cpu',
                        half=False,
                        imgsz=self.yolo_imgsz,
                        max_det=self.max_detections
                    )
                else:
                    raise
            
            total_vehicles = 0
            vehicle_type_counts = {}
            zone_vehicle_counts = [{} for _ in range(len(polygons_only))]
            detections_in_zones = []
            
            if results and results[0].boxes is not None:
                print(f"DEBUG {cam_id}: Found {len(results[0].boxes)} detections")
                for i, box in enumerate(results[0].boxes.xyxy):
                    x1, y1, x2, y2 = box.tolist()
                    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
                    
                    cls_id = int(results[0].boxes.cls[i])
                    conf = float(results[0].boxes.conf[i])
                    class_name = model.names[cls_id]
                    
                    # Check zone membership by centroid first, then by bbox corners
                    zone_idx = check_point_in_zones((cx, cy), polygons_only)
                    if zone_idx == -1:
                        corners = [(x1, y1), (x2, y2), (x1, y2), (x2, y1)]
                        for pt in corners:
                            zc = check_point_in_zones(pt, polygons_only)
                            if zc != -1:
                                zone_idx = zc
                                break
                    # If still not inside, use coarse overlap sampling of the bbox
                    if zone_idx == -1 and polygons_only:
                        try:
                            samples = 10
                            total = samples * samples
                            # Avoid division by zero
                            bw = max(int(x2 - x1), 1)
                            bh = max(int(y2 - y1), 1)
                            inside_counts = [0] * len(polygons_only)
                            for i_s in range(samples):
                                for j_s in range(samples):
                                    sx = x1 + (i_s + 0.5) * bw / samples
                                    sy = y1 + (j_s + 0.5) * bh / samples
                                    zc = check_point_in_zones((sx, sy), polygons_only)
                                    if zc != -1:
                                        inside_counts[zc] += 1
                            # Pick the zone with maximum coverage above threshold
                            threshold = max(min(self.zone_overlap_threshold, 1.0), 0.0)
                            best_zone = -1
                            best_cov = 0.0
                            for zi, cnt in enumerate(inside_counts):
                                cov = cnt / total
                                if cov > best_cov and cov >= threshold:
                                    best_cov = cov
                                    best_zone = zi
                            if best_zone != -1:
                                zone_idx = best_zone
                        except Exception:
                            pass
                    print(f"DEBUG {cam_id}: Detection {i} ({class_name}) at ({cx:.1f}, {cy:.1f}) -> zone_idx={zone_idx}")
                    
                    # Only count vehicles that are in zones and are vehicle classes
                    if cls_id in self.vehicle_class_ids and zone_idx != -1:
                        total_vehicles += 1
                        vehicle_type_counts[class_name] = vehicle_type_counts.get(class_name, 0) + 1
                        
                        if zone_idx < len(zone_vehicle_counts):
                            zone_vehicle_counts[zone_idx][class_name] = zone_vehicle_counts[zone_idx].get(class_name, 0) + 1
                        
                        detections_in_zones.append({
                            'box': [x1, y1, x2, y2],
                            'class_name': class_name,
                            'confidence': conf
                        })
            else:
                print(f"DEBUG {cam_id}: No detections found")
            
            # Save stats
            stats_data = {
                "total_vehicles": total_vehicles,
                "vehicle_type_counts": vehicle_type_counts,
                "zone_vehicle_counts": zone_vehicle_counts
            }
            
            now = time.time()
            # Throttle stats writes to reduce I/O (max 2 writes/sec per camera)
            if now - self.last_stats_write.get(cam_id, 0.0) >= 0.5:
                with lock:
                    try:
                        with open(stats_file, 'w') as f:
                            json.dump(stats_data, f)
                        self.last_stats_write[cam_id] = now
                    except Exception:
                        pass

            # Update simple moving average for processing time
            elapsed = now - start_time
            prev = self.proc_time_avg.get(cam_id, 0.0)
            self.proc_time_avg[cam_id] = 0.9 * prev + 0.1 * elapsed if prev else elapsed
            
            # Annotate frame
            annotated_frame = self._annotate_frame(frame.copy(), detections_in_zones, valid_zones)
            
            return annotated_frame
            
        except Exception as e:
            print(f"Error processing frame for {cam_id}: {e}")
            return frame

    def _annotate_frame(self, frame, detections, zones_data):
        """Annotate frame with detections and/or zones based on flags."""
        # If neither annotation is enabled, return raw frame
        if not (getattr(self, 'annotate_bboxes', True) or getattr(self, 'annotate_zones', False)):
            return frame

        # Draw detection bounding boxes and labels if enabled
        if getattr(self, 'annotate_bboxes', True):
            for det in detections:
                x1, y1, x2, y2 = [int(coord) for coord in det['box']]
                class_name = det['class_name']
                confidence = det['confidence']

                # Bounding box
                cv2.rectangle(frame, (x1, y1), (x2, y2), (255, 255, 255), 2)

                # Label with background
                label = f'{class_name} {confidence:.2f}'
                font = cv2.FONT_HERSHEY_SIMPLEX
                font_scale = 0.5
                font_thickness = 1
                text_size = cv2.getTextSize(label, font, font_scale, font_thickness)[0]
                text_x = x1
                text_y = y1 - 5 if y1 - 5 > text_size[1] else y1 + text_size[1] + 5
                cv2.rectangle(frame, (text_x, text_y - text_size[1] - 2),
                              (text_x + text_size[0] + 2, text_y + 2), (255, 255, 255), -1)
                cv2.putText(frame, label, (text_x, text_y),
                            font, font_scale, (0, 0, 0), font_thickness, cv2.LINE_AA)

        # Draw zones overlay if enabled
        if getattr(self, 'annotate_zones', False):
            overlay = frame.copy()
            alpha = 0.2
            for zone in zones_data:
                poly = zone['points']
                if not poly:
                    continue
                pts = np.array([(int(x), int(y)) for x, y in poly], np.int32)
                pts = pts.reshape((-1, 1, 2))
                if len(pts) > 2:
                    cv2.fillPoly(overlay, [pts], (255, 255, 255))
                    cv2.polylines(frame, [pts], True, (255, 255, 255), 2)
            frame = cv2.addWeighted(overlay, alpha, frame, 1 - alpha, 0)

        return frame

    def generate(self):
        """
        Generate combined side-by-side video stream.
        Yields JPEG frames for Flask streaming.
        """
        last_frame_1 = None
        last_frame_2 = None
        
        while True:
            try:
                # Get latest processed frames
                try:
                    last_frame_1 = self.result_queue_1.get_nowait()
                except queue.Empty:
                    pass
                
                try:
                    last_frame_2 = self.result_queue_2.get_nowait()
                except queue.Empty:
                    pass
                
                # If we have both frames, combine them
                if last_frame_1 is not None and last_frame_2 is not None:
                    # Combine frames side by side
                    combined_frame = np.hstack((last_frame_1, last_frame_2))

                    # Optional slight blur to reduce high-frequency noise before JPEG
                    k = self.output_blur_kernel
                    if k and k % 2 == 1 and k >= 3:
                        try:
                            combined_frame = cv2.GaussianBlur(combined_frame, (k, k), 0)
                        except Exception:
                            pass
                    
                    # Add camera labels
                    cv2.putText(combined_frame, f'Camera: {self.cam_id_1}', (10, 30),
                               cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
                    cv2.putText(combined_frame, f'Camera: {self.cam_id_2}', (self.frame_width + 10, 30),
                               cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
                    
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
        if self.capture_thread_1.is_alive():
            self.capture_thread_1.join(timeout=2)
        if self.capture_thread_2.is_alive():
            self.capture_thread_2.join(timeout=2)
        if self.detection_thread_1.is_alive():
            self.detection_thread_1.join(timeout=2)
        if self.detection_thread_2.is_alive():
            self.detection_thread_2.join(timeout=2)
        
        # Close FFmpeg processes
        if self.ffmpeg_process_1:
            self.ffmpeg_process_1.terminate()
            try:
                self.ffmpeg_process_1.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.ffmpeg_process_1.kill()
        
        if self.ffmpeg_process_2:
            self.ffmpeg_process_2.terminate()
            try:
                self.ffmpeg_process_2.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.ffmpeg_process_2.kill()
        
        # Shutdown executor
        self.executor.shutdown(wait=False)
        
        print("Dual camera system cleaned up")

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
            if cached and cached.get('mtime') == mtime:
                return cached.get('zones', [])
            # Load from disk (uses existing loader for consistency)
            try:
                zones = load_zones(zones_file)
            except Exception:
                zones = []
            self.zones_cache[cam_id] = {'mtime': mtime, 'zones': zones}
            return zones

    def _get_or_convert_model(self):
        """
        Get YOLO model path, optionally converting to TensorRT if enabled.
        TensorRT conversion provides 3-5x speedup on NVIDIA GPUs.
        Returns path to .pt or .engine model file.
        Automatically downloads model if not cached locally.
        """
        model_name = 'yolov11n'  # YOLO v11 nano (better accuracy/speed than v8)
        fallback_model = 'yolov8n'  # Fallback if v11 download fails
        engine_name = 'yolov11n.engine'
        engine_dir = self.tensorrt_dir
        engine_path = Path(engine_dir) / engine_name
        
        # Try to ensure model is downloaded
        try:
            print("📦 Ensuring YOLOv11n model is available (downloading if needed)...")
            # Create temporary YOLO instance to trigger download
            test_model = YOLO(f'{model_name}.pt')
            print("✓ YOLOv11n model ready")
            model_to_use = f'{model_name}.pt'
        except Exception as e:
            print(f"⚠ YOLOv11n download/load failed: {e}")
            print(f"   Falling back to YOLOv8n (already cached)...")
            model_to_use = f'{fallback_model}.pt'
        
        # Check if TensorRT conversion is enabled and GPU is available
        if self.use_tensorrt and CUDA_AVAILABLE:
            if not engine_path.exists():
                print(f"\n🔄 Converting {model_to_use} to TensorRT engine (one-time operation)...")
                print("   This may take 2-5 minutes on first run...")
                try:
                    os.makedirs(engine_dir, exist_ok=True)
                    # Load base model
                    model = YOLO(model_to_use)
                    # Export to TensorRT with half precision for faster inference
                    print("   Exporting to TensorRT format...")
                    export_path = model.export(format='engine', imgsz=320, half=True, device=DEVICE)
                    # Move to tensorrt directory
                    if export_path:
                        shutil.move(str(export_path), str(engine_path))
                        print(f"✓ TensorRT engine created: {engine_path}")
                        print(f"✓ Expected 3-5x speedup on YOLO inference")
                        return str(engine_path)
                except Exception as e:
                    print(f"⚠ TensorRT conversion failed: {e}")
                    print(f"   Using standard .pt model instead")
                    return model_to_use
            else:
                print(f"✓ Using cached TensorRT engine: {engine_path}")
                return str(engine_path)
        
        # Use standard .pt model if TensorRT not enabled
        return model_to_use

    def _fallback_to_cpu(self):
        """Switch runtime to CPU if GPU kernels are unsupported at runtime."""
        if self.device != 'cpu':
            self.device = 'cpu'
            self.device_name = 'CPU'
            # Move models to CPU if supported by Ultralytics
            try:
                self.model_1.to('cpu')
                self.model_2.to('cpu')
            except Exception:
                pass
            # Slightly reduce inference size for CPU
            if self.yolo_imgsz > 384:
                self.yolo_imgsz = 384
            print("⚠ Switched to CPU inference due to GPU runtime error")

    def _preprocess_frame(self, frame):
        """Apply cheap contrast enhancement using CLAHE on luminance channel."""
        # Convert to YCrCb to operate on luminance
        ycrcb = cv2.cvtColor(frame, cv2.COLOR_BGR2YCrCb)
        y = ycrcb[:, :, 0]
        # Contrast Limited Adaptive Histogram Equalization
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        y_enh = clahe.apply(y)
        ycrcb[:, :, 0] = y_enh
        # Back to BGR
        enhanced = cv2.cvtColor(ycrcb, cv2.COLOR_YCrCb2BGR)
        return enhanced
