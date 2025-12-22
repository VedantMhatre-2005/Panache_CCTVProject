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
import math

try:
    import torch
    CUDA_AVAILABLE = torch.cuda.is_available()
    if CUDA_AVAILABLE:
        DEVICE = 0
        DEVICE_NAME = torch.cuda.get_device_name(0)
        print(f"✓ CUDA Available: {DEVICE_NAME}")
    else:
        DEVICE = 'cpu'
        DEVICE_NAME = "CPU"
        print("⚠ CUDA not available. Using CPU (slower inference)")
except:
    CUDA_AVAILABLE = False
    DEVICE = 'cpu'
    DEVICE_NAME = "CPU"
    print("⚠ CUDA not available. Using CPU (slower inference)")


class MultiCameraManager:
    """
    Manages N cameras dynamically with scalable grid layout.
    Optimized for 1-6 cameras with automatic resource scaling.
    """

    def __init__(self, camera_configs):
        """
        Initialize multi-camera manager.
        
        Args:
            camera_configs: List of dicts [{'id': 'cam1', 'rtsp_url': 'rtsp://...'}]
        """
        self.camera_configs = camera_configs
        self.num_cameras = len(camera_configs)
        
        print(f"\n🎥 Initializing Multi-Camera Manager for {self.num_cameras} cameras...")
        
        # Auto-scale parameters based on camera count
        self._configure_parameters()
        
        # Camera instances and threading
        self.cameras = {}
        self.frame_queues = {}
        self.result_queues = {}
        self.threads = {}
        self.locks = {}
        
        # Shared YOLO model for efficiency
        print("📦 Loading YOLO 11 model...")
        self.model = YOLO('yolo11n.pt')
        self.model.fuse()  # Fuse layers for speed
        
        # Vehicle class IDs
        self.vehicle_class_ids = {
            2: 'car',
            3: 'motorcycle',
            5: 'bus',
            7: 'truck',
        }
        
        # Grid layout calculation
        self.grid_rows, self.grid_cols = self._calculate_grid_layout()
        print(f"📐 Grid layout: {self.grid_rows}x{self.grid_cols}")
        
        # Control flag
        self.running = True
        
        # Initialize all cameras
        self._initialize_cameras()
        
        # Start processing threads
        self._start_threads()
        
        print(f"✓ Multi-Camera Manager initialized successfully!")

    def _configure_parameters(self):
        """Auto-configure resolution and FPS based on camera count."""
        configs = {
            1: {'width': 1280, 'height': 720, 'fps': 20},
            2: {'width': 854, 'height': 480, 'fps': 15},
            3: {'width': 640, 'height': 360, 'fps': 12},
            4: {'width': 640, 'height': 360, 'fps': 12},
            5: {'width': 480, 'height': 270, 'fps': 10},
            6: {'width': 480, 'height': 270, 'fps': 10},
        }
        
        config = configs.get(self.num_cameras, configs[6])
        self.frame_width = config['width']
        self.frame_height = config['height']
        self.target_fps = config['fps']
        self.raw_image_size = self.frame_width * self.frame_height * 3
        
        # Detection parameters
        self.conf_threshold = 0.5
        self.yolo_imgsz = 320  # Small for multi-camera efficiency
        
        # Annotation flags - enable zone rendering for multi-view
        self.annotate_bboxes = True  # Draw detection boxes
        self.annotate_zones = True   # Draw zone polygons
        
        print(f"⚙️  Config: {self.frame_width}x{self.frame_height} @ {self.target_fps} FPS per camera")

    def _calculate_grid_layout(self):
        """Calculate optimal grid layout (rows x cols)."""
        layouts = {
            1: (1, 1),
            2: (1, 2),
            3: (2, 2),  # 2x2 with one empty
            4: (2, 2),
            5: (2, 3),  # 2x3 with one empty
            6: (2, 3),
        }
        return layouts.get(self.num_cameras, (2, 3))

    def _initialize_cameras(self):
        """Initialize FFmpeg capture for each camera."""
        for cam_config in self.camera_configs:
            cam_id = cam_config['id']
            rtsp_url = cam_config['rtsp_url']
            
            print(f"  → Initializing {cam_id}...")
            
            # Create queues and lock
            self.frame_queues[cam_id] = queue.Queue(maxsize=2)
            self.result_queues[cam_id] = queue.Queue(maxsize=2)
            self.locks[cam_id] = threading.Lock()
            
            # Start FFmpeg process
            try:
                command = [
                    r"C:/ffmpeg-8.0.1-essentials_build/bin/ffmpeg.exe",
                    '-rtsp_transport', 'tcp',
                    '-i', rtsp_url,
                    '-fflags', 'nobuffer',
                    '-flags', 'low_delay',
                    '-vf', f'scale={self.frame_width}:{self.frame_height}:force_original_aspect_ratio=decrease,pad={self.frame_width}:{self.frame_height}:(ow-iw)/2:(oh-ih)/2',
                    '-f', 'image2pipe',
                    '-pix_fmt', 'bgr24',
                    '-vcodec', 'rawvideo',
                    '-an',
                    '-'
                ]
                
                process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=10**8)
                self.cameras[cam_id] = {
                    'process': process,
                    'rtsp_url': rtsp_url,
                    'last_frame': None
                }
                print(f"    ✓ {cam_id} initialized")
            except Exception as e:
                print(f"    ✗ Failed to initialize {cam_id}: {e}")
                self.cameras[cam_id] = None

    def _start_threads(self):
        """Start capture and detection threads for all cameras."""
        for cam_id in self.cameras.keys():
            if self.cameras[cam_id]:
                # Capture thread
                capture_thread = threading.Thread(
                    target=self._capture_loop,
                    args=(cam_id,),
                    daemon=True
                )
                capture_thread.start()
                
                # Detection thread
                detection_thread = threading.Thread(
                    target=self._detection_loop,
                    args=(cam_id,),
                    daemon=True
                )
                detection_thread.start()
                
                self.threads[cam_id] = {
                    'capture': capture_thread,
                    'detection': detection_thread
                }

    def _capture_loop(self, cam_id):
        """Continuous frame capture for a camera."""
        camera = self.cameras[cam_id]
        if not camera:
            return
        
        frame_interval = 1.0 / self.target_fps
        last_time = time.time()
        
        while self.running:
            try:
                current_time = time.time()
                if current_time - last_time < frame_interval:
                    time.sleep(0.001)
                    continue
                
                last_time = current_time
                
                # Read frame from FFmpeg
                raw_frame = camera['process'].stdout.read(self.raw_image_size)
                if raw_frame and len(raw_frame) == self.raw_image_size:
                    frame = np.frombuffer(raw_frame, np.uint8).reshape((self.frame_height, self.frame_width, 3))
                    
                    # Store latest frame
                    camera['last_frame'] = frame
                    
                    # Send to detection queue
                    if not self.frame_queues[cam_id].full():
                        self.frame_queues[cam_id].put(frame)
                else:
                    time.sleep(0.1)
            except Exception as e:
                print(f"Error in capture loop {cam_id}: {e}")
                time.sleep(0.1)

    def _detection_loop(self, cam_id):
        """Detection processing for a camera."""
        while self.running:
            try:
                # Get frame from queue
                frame = self.frame_queues[cam_id].get(timeout=1.0)
                
                # Drain queue to get newest frame
                while True:
                    try:
                        frame = self.frame_queues[cam_id].get_nowait()
                    except queue.Empty:
                        break
                
                # Process frame
                result_frame = self._process_frame(frame, cam_id)
                
                # Send to result queue
                if not self.result_queues[cam_id].full():
                    self.result_queues[cam_id].put(result_frame)
            except queue.Empty:
                continue
            except Exception as e:
                print(f"Error in detection loop {cam_id}: {e}")

    def _process_frame(self, frame, cam_id):
        """Process single frame with YOLO detection."""
        zones_file = f'data/zones_{cam_id}.json'
        stats_file = f'data/stats_{cam_id}.json'
        
        # Load zones
        try:
            zones_data = load_zones(zones_file)
        except:
            zones_data = []
        
        polygons_only = []
        for zone in zones_data:
            if isinstance(zone, dict) and 'points' in zone:
                polygons_only.append(zone['points'])
        
        try:
            # YOLO detection
            desired_class_ids = list(self.vehicle_class_ids.keys())
            results = self.model.predict(
                source=frame,
                conf=self.conf_threshold,
                verbose=False,
                classes=desired_class_ids,
                device=DEVICE,
                imgsz=self.yolo_imgsz
            )
            
            total_vehicles = 0
            vehicle_type_counts = {}
            detections_in_zones = []
            
            if results and results[0].boxes is not None:
                for i, box in enumerate(results[0].boxes.xyxy):
                    x1, y1, x2, y2 = box.tolist()
                    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
                    
                    cls_id = int(results[0].boxes.cls[i])
                    conf = float(results[0].boxes.conf[i])
                    class_name = self.model.names[cls_id]
                    
                    # Check zone
                    zone_idx = check_point_in_zones((cx, cy), polygons_only)
                    
                    if cls_id in self.vehicle_class_ids and zone_idx != -1:
                        total_vehicles += 1
                        vehicle_type_counts[class_name] = vehicle_type_counts.get(class_name, 0) + 1
                        
                        detections_in_zones.append({
                            'box': [x1, y1, x2, y2],
                            'class_name': class_name,
                            'confidence': conf
                        })
            
            # Save stats
            stats_data = {
                "total_vehicles": total_vehicles,
                "vehicle_type_counts": vehicle_type_counts
            }
            
            with self.locks[cam_id]:
                try:
                    os.makedirs('data', exist_ok=True)
                    with open(stats_file, 'w') as f:
                        json.dump(stats_data, f)
                except:
                    pass
            
            # Annotate frame
            annotated_frame = frame.copy()
            
            for det in detections_in_zones:
                x1, y1, x2, y2 = [int(coord) for coord in det['box']]
                class_name = det['class_name']
                confidence = det['confidence']
                
                # Bounding box
                cv2.rectangle(annotated_frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
                
                # Label
                label = f'{class_name} {confidence:.2f}'
                font = cv2.FONT_HERSHEY_SIMPLEX
                font_scale = 0.5
                thickness = 1
                text_size = cv2.getTextSize(label, font, font_scale, thickness)[0]
                
                # Background for text
                cv2.rectangle(annotated_frame, (x1, y1 - text_size[1] - 4), 
                            (x1 + text_size[0], y1), (0, 255, 0), -1)
                cv2.putText(annotated_frame, label, (x1, y1 - 2),
                           font, font_scale, (0, 0, 0), thickness, cv2.LINE_AA)
            
            return annotated_frame
            
        except Exception as e:
            print(f"Error processing frame {cam_id}: {e}")
            return frame

    def generate(self):
        """Generate combined grid stream."""
        while True:
            try:
                frames = []
                
                # Collect latest frame from each camera
                for cam_config in self.camera_configs:
                    cam_id = cam_config['id']
                    
                    try:
                        # Try to get processed frame
                        frame = self.result_queues[cam_id].get_nowait()
                    except queue.Empty:
                        # Use last captured frame if available
                        camera = self.cameras.get(cam_id)
                        if camera and camera.get('last_frame') is not None:
                            frame = camera['last_frame'].copy()
                        else:
                            # Create black placeholder
                            frame = np.zeros((self.frame_height, self.frame_width, 3), dtype=np.uint8)
                            cv2.putText(frame, f"{cam_id} - Loading...", (10, self.frame_height // 2),
                                      cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
                    
                    # Add camera label
                    label_frame = frame.copy()
                    cv2.putText(label_frame, cam_id, (10, 30),
                              cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
                    
                    frames.append(label_frame)
                
                # Combine frames into grid
                grid_frame = self._create_grid(frames)
                
                # Encode to JPEG
                _, jpeg = cv2.imencode('.jpg', grid_frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
                yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + jpeg.tobytes() + b'\r\n')
                
                time.sleep(0.01)
                
            except Exception as e:
                print(f"Error in generate: {e}")
                time.sleep(0.1)

    def _create_grid(self, frames):
        """Combine frames into grid layout."""
        # Fill empty slots with black frames
        while len(frames) < self.grid_rows * self.grid_cols:
            black_frame = np.zeros((self.frame_height, self.frame_width, 3), dtype=np.uint8)
            frames.append(black_frame)
        
        # Create rows
        rows = []
        for i in range(self.grid_rows):
            row_frames = frames[i * self.grid_cols:(i + 1) * self.grid_cols]
            row = np.hstack(row_frames)
            rows.append(row)
        
        # Stack rows vertically
        grid = np.vstack(rows)
        return grid
    
    def generate_individual(self, cam_id):
        """Generate individual camera stream with zones and detections rendered."""
        last_frame = None
        
        while True:
            try:
                # Get latest processed frame for this camera
                if cam_id in self.result_queues:
                    try:
                        last_frame = self.result_queues[cam_id].get_nowait()
                    except queue.Empty:
                        pass
                
                if last_frame is not None:
                    # Draw zones on the frame
                    annotated_frame = self._draw_zones_on_frame(last_frame.copy(), cam_id)
                    
                    # Encode to JPEG
                    _, jpeg = cv2.imencode('.jpg', annotated_frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
                    yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + jpeg.tobytes() + b'\r\n')
                else:
                    time.sleep(0.01)
                    
            except Exception as e:
                print(f"Error in generate_individual for {cam_id}: {e}")
                time.sleep(0.1)
    
    def _draw_zones_on_frame(self, frame, cam_id):
        """Draw zone polygons on the frame."""
        zones_file = f'data/zones_{cam_id}.json'
        
        try:
            zones_data = load_zones(zones_file)
        except:
            return frame
        
        if not zones_data or not self.annotate_zones:
            return frame
        
        overlay = frame.copy()
        alpha = 0.2
        
        for zone in zones_data:
            if isinstance(zone, dict) and 'points' in zone and isinstance(zone['points'], list):
                poly = zone['points']
                if not poly or len(poly) < 3:
                    continue
                
                pts = np.array([(int(x), int(y)) for x, y in poly], np.int32)
                pts = pts.reshape((-1, 1, 2))
                
                # Fill zone with semi-transparent color
                cv2.fillPoly(overlay, [pts], (255, 255, 255))
                # Draw zone border
                cv2.polylines(frame, [pts], True, (255, 255, 255), 2)
                
                # Draw zone name
                if 'name' in zone and zone['name']:
                    # Calculate centroid
                    centroid_x = int(sum(p[0] for p in poly) / len(poly))
                    centroid_y = int(sum(p[1] for p in poly) / len(poly))
                    cv2.putText(frame, zone['name'], (centroid_x - 20, centroid_y),
                              cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 2)
        
        # Blend overlay with original frame
        frame = cv2.addWeighted(overlay, alpha, frame, 1 - alpha, 0)
        return frame

    def cleanup(self):
        """Clean up resources."""
        self.running = False
        
        # Close all FFmpeg processes
        for cam_id, camera in self.cameras.items():
            if camera and camera.get('process'):
                try:
                    camera['process'].terminate()
                    camera['process'].wait(timeout=2)
                except:
                    camera['process'].kill()
        
        print("Multi-camera manager cleaned up")

    def __del__(self):
        """Destructor."""
        try:
            self.cleanup()
        except:
            pass
