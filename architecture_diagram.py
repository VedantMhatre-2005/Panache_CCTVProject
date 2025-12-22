"""
System Architecture Visualization
Shows the scalable multi-camera processing pipeline (1-N Cameras)
"""

ARCHITECTURE = """
╔══════════════════════════════════════════════════════════════════════════════╗
║                 MULTI-CAMERA VEHICLE ANALYTICS SYSTEM (scalable)             ║
║                  Scalable 1-N Camera Architecture (Optimized)                ║
╚══════════════════════════════════════════════════════════════════════════════╝

                            ┌────────────────────────┐
                            │    Shared Resources    │
                            │  (YOLO v11 / TensorRT) │
                            └───────────┬────────────┘
                                        │
      ┌─────────────────────────────────┼──────────────────────────────────┐
      │                                 │                                  │
      ▼                                 ▼                                  ▼
┌──────────────┐                 ┌──────────────┐                   ┌──────────────┐
│   CAMERA 1   │                 │   CAMERA 2   │                   │   CAMERA N   │
│  PIPELINE    │                 │  PIPELINE    │                   │  PIPELINE    │
└─────┬────────┘                 └──────┬───────┘                   └──────┬───────┘
      │                                 │                                  │
      │   ┌────────────┐                │   ┌────────────┐                 │   ┌────────────┐
      ├──►│ Capture    │                ├──►│ Capture    │                 ├──►│ Capture    │
      │   │ Thread     │                │   │ Thread     │                 │   │ Thread     │
      │   └─────┬──────┘                │   └─────┬──────┘                 │   └─────┬──────┘
      │         │                       │         │                        │         │
      │         ▼                       │         ▼                        │         ▼
      │   ┌────────────┐                │   ┌────────────┐                 │   ┌────────────┐
      ├──►│ Detection  │                ├──►│ Detection  │                 ├──►│ Detection  │
      │   │ Thread     │                │   │ Thread     │                 │   │ Thread     │
      │   └─────┬──────┘                │   └─────┬──────┘                 │   └─────┬──────┘
      │         │ (Inference)           │         │ (Inference)            │         │
      │         ▼                       │         ▼                        │         ▼
      │   ┌────────────┐                │   ┌────────────┐                 │   ┌────────────┐
      ├──►│ Zone Draw  │                ├──►│ Zone Draw  │                 ├──►│ Zone Draw  │
      │   │ (OpenCV)   │                │   │ (OpenCV)   │                 │   │ (OpenCV)   │
      │   └─────┬──────┘                │   └─────┬──────┘                 │   └─────┬──────┘
      │         │                       │         │                        │         │
      │         ▼                       │         ▼                        │         ▼
      │   ┌────────────┐                │   ┌────────────┐                 │   ┌────────────┐
      └──►│ Queue      │                └──►│ Queue      │                 └──►│ Queue      │
          └─────┬──────┘                    └─────┬──────┘                     └─────┬──────┘
                │                                 │                                  │
════════════════╪════════════════════════════════╪══════════════════════════════════╪══════
                │ HIT API                        │ HIT API                          │ HIT API
                ▼                                ▼                                  ▼
    /multi_camera_feed/cam1          /multi_camera_feed/cam2            /multi_camera_feed/camN
                │                                 │                                  │
                │ (MJPEG Stream)                  │ (MJPEG Stream)                   │ (MJPEG Stream)
                ▼                                 ▼                                  ▼
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│                                 FRONTEND GRID VIEW (Browser)                             │
│                                                                                          │
│  ┌──────────────────┐  ┌──────────────────┐  ┌──────────────────┐                        │
│  │   Camera 1       │  │   Camera 2       │  │   Camera N       │                        │
│  │  [Backend Draw]  │  │  [Backend Draw]  │  │  [Backend Draw]  │                        │
│  │  [Click-Enlarge] │  │  [Click-Enlarge] │  │  [Click-Enlarge] │                        │
│  └──────────────────┘  └──────────────────┘  └──────────────────┘                        │
│                                                                                          │
│                  ┌──────────────────────────────────────────────┐                        │
│                  │           Shared Stats Panel update          │                        │
│                  │  (Zone Counts | Vehicle Types | Total)       │                        │
│                  └──────────────────────────────────────────────┘                        │
└──────────────────────────────────────────────────────────────────────────────────────────┘

╔══════════════════════════════════════════════════════════════════════════════╗
║                           PERFORMANCE & SCALING                              ║
║             Optimized for Multi-Stream Independent Processing                ║
╚══════════════════════════════════════════════════════════════════════════════╝

1. Independent Pipelines
   - Each camera runs in its own threads (Capture & Detection).
   - Prevents one slow camera from blocking others.
   - Maximize CPU core usage (1 thread pair per camera).

2. Backend Rendering (New!)
   - Zones and Bounding Boxes are burned into the frame at the server level.
   - Reduces JavaScript load on the client browser.
   - Ensures zero-latency sync between video and overlays.

3. Efficient Streaming
   - Individual Routes (`/multi_camera_feed/<id>`) allow the browser to manage
     connections independently.
   - If a user hides a camera or minimizes the tab, modern browsers optimize
     bandwidth efficiently.

4. Scalability Logic
   - 1 Camera  → 1x CPU/GPU Load
   - 2 Cameras → 2x CPU/GPU Load
   - N Cameras → Nx CPU/GPU Load
   
   RECOMMENDATION: Use `FRAME_SKIP_RATE` setting to manage load as N increases.
   - N=1-3: Skip 0 (Process every frame)
   - N=4-6: Skip 2-3 (Process every 2nd or 3rd frame) to maintain smooth FPS.

5. Zone Persistence Architecture
   - Frontend [Canvas Draw] -> API Save -> `data/zones_id.json`
   - Backend [Read JSON] -> OpenCV Draw -> Stream Frame
   - Cycle ensures WYSIWYG editing and persistence.

"""

if __name__ == "__main__":
    print(ARCHITECTURE)
