# 🚀 Multi-Camera System - Quick Start Guide

## ✅ System Capabilities

Your Vehicle Analytics system has been upgraded to a **Scalable Multi-Camera Grid System**. 

### 🎯 Key Features
1. **Scalable Grid View** - Monitor 1 to 6 cameras simultaneously in a responsive grid.
2. **Direct Zone Creation** - Click to enlarge any camera and draw zones directly in the grid view.
3. **Backend Overlay Rendering** - Zones and vehicle detections are drawn on the server for consistent performance.
4. **Real-Time Statistics** - Live vehicle counting per camera and per zone.
5. **Optimized Performance** - Supports YOLO v11, TensorRT, and Frame Skipping.

---

## 🎮 How to Use

### 1. Starting the Application
Open a terminal in the project directory and run:

```powershell
python app.py
```

Open your browser and go to: **http://localhost:5000**

### 2. Setting Up Cameras
1. **Login** to your account.
2. **Add Cameras**: click "Add New Camera Stream" and enter RTSP URLs.
   - You can add up to 6 cameras for the grid view.

### 3. Accessing Multi-View
1. On the dashboard, **select the checkboxes** for the cameras you want to view (e.g., Camera 1, Camera 2, Camera 3).
2. Click the **"Start Multi-View"** button.
3. You will see the selected cameras arranged in a grid.

### 4. Creating & Editing Zones
No need to leave the page!

1. **Enlarge**: Click on any camera tile to enlarge it.
2. **Draw Zone**: 
   - Click "Start Drawing".
   - Click points on the video to define the zone polygon.
   - Press **Enter** to complete the zone.
3. **Edit Zone**: 
   - Click "Edit Zones".
   - Drag the red points to reshape the zone.
4. **Manage**: Use "Delete" to remove the last zone or "Clear All" to reset.
5. **Return**: Click "Back to Grid" (or "Minimize") to return to the multi-view. 
   - **Note**: Your zones are automatically saved and will be visible on the grid tile.

### 5. Viewing Statistics
The info panel on the right shows real-time data:
- **System Info**: Active cameras, model type.
- **Detection Statistics**: 
  - Total vehicles per camera.
  - Breakdown by vehicle type (Car, Truck, Bus, Motorcycle).
  - **Zone Counts**: Specific counts for each zone you created.

---

## 🔧 Performance Optimization

For best performance with multiple cameras (3+), consider these optimizations:

### Enable TensorRT (NVIDIA GPU Only)
Drastically speeds up inference (3-5x).
```powershell
$env:USE_TENSORRT="1"; python app.py
```

### Enable Frame Skipping
Reduces processing load by skipping frames.
```powershell
$env:FRAME_SKIP_RATE="2"; python app.py
```
*(Process every 2nd frame - good for 4-6 cameras)*

---

## 🐛 Troubleshooting

### Camera Not Showing?
- Verify the RTSP URL is correct and accessible.
- Check if the maximum number of connections for the camera has been reached.

### Zones Not Saving?
- Ensure you click "Back to Grid" or minimize after drawing.
- Check the terminal for any write permission errors in the `data/` directory.

### High CPU/Lag?
- Reduce browser window size (smaller rendering area).
- Enable `FRAME_SKIP_RATE=2` or `3`.
- Ensure hardware acceleration is enabled in your browser.

---

## 📂 Key Files
| File | Purpose |
|------|---------|
| `templates/multi_stream.html` | Main multi-camera interface |
| `services/multi_detect.py` | Multi-threaded detection engine with backend rendering |
| `routes/multi_stream_routes.py` | Routes for individual streams and zone data |
| `data/zones_*.json` | Where your zone definitions are stored |

---

**Enjoy your advanced Multi-Camera Vehicle Analytics System!** 🚀
