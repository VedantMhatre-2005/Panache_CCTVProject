from flask import Blueprint, render_template, Response, redirect, url_for, session, jsonify, request
from services.multi_detect import MultiCameraManager
from services.camera_state import active_multi_cameras
from utils.user_camera_utils import get_user_cameras
import json
import os

multi_stream_bp = Blueprint('multi_stream', __name__)


@multi_stream_bp.route('/multi_stream')
def multi_stream_page():
    """
    Renders the multi-camera grid view page.
    Accepts camera IDs from query parameter 'cams'.
    Example: /multi_stream?cams=cam1,cam2,cam3
    """
    if not session.get('logged_in'):
        return redirect(url_for('auth.login'))

    username = session['username']
    user_cameras_config = get_user_cameras(username)
    
    # Get selected camera IDs from query parameter
    selected_cam_ids = request.args.get('cams', '').split(',')
    selected_cam_ids = [cid.strip() for cid in selected_cam_ids if cid.strip()]
    
    # Filter out unauthorized cameras
    selected_cam_ids = [cid for cid in selected_cam_ids if cid in user_cameras_config]
    
    if not selected_cam_ids:
        return "No valid cameras selected", 400
    
    # Create camera configs list with friendly names
    camera_configs = []
    camera_names_map = {}  # Map cam_id to friendly name
    for idx, cam_id in enumerate(selected_cam_ids):
        friendly_name = f"Camera {idx + 1}"
        camera_configs.append({
            'id': cam_id,
            'rtsp_url': user_cameras_config[cam_id]['rtsp_url']
        })
        camera_names_map[cam_id] = friendly_name
    
    # Create unique key for this camera combination
    multi_key = '_'.join(sorted(selected_cam_ids))
    
    # Initialize multi-camera manager if not already active
    if multi_key not in active_multi_cameras:
        print(f"\n🔄 Creating new MultiCameraManager for: {selected_cam_ids}")
        active_multi_cameras[multi_key] = MultiCameraManager(camera_configs)
    
    return render_template('multi_stream.html', 
                         camera_ids=','.join(selected_cam_ids),
                         num_cameras=len(selected_cam_ids),
                         camera_names_json=json.dumps(camera_names_map))


@multi_stream_bp.route('/multi_video_feed')
def multi_video_feed():
    """
    Provides real-time multi-camera grid video feed.
    Accepts camera IDs from query parameter 'cams'.
    """
    if not session.get('logged_in'):
        return "Unauthorized", 401

    username = session['username']
    user_cameras_config = get_user_cameras(username)
    
    # Get selected camera IDs
    selected_cam_ids = request.args.get('cams', '').split(',')
    selected_cam_ids = [cid.strip() for cid in selected_cam_ids if cid.strip()]
    
    # Verify authorization
    selected_cam_ids = [cid for cid in selected_cam_ids if cid in user_cameras_config]
    
    if not selected_cam_ids:
        return "No valid cameras", 400
    
    # Get or create multi-camera manager
    multi_key = '_'.join(sorted(selected_cam_ids))
    
    if multi_key not in active_multi_cameras:
        camera_configs = []
        for cam_id in selected_cam_ids:
            camera_configs.append({
                'id': cam_id,
                'rtsp_url': user_cameras_config[cam_id]['rtsp_url']
            })
        active_multi_cameras[multi_key] = MultiCameraManager(camera_configs)
    
    return Response(active_multi_cameras[multi_key].generate(),
                    mimetype='multipart/x-mixed-replace; boundary=frame')


@multi_stream_bp.route('/multi_camera_feed/<cam_id>')
def multi_camera_feed(cam_id):
    """
    Provides individual camera feed for multi-view display.
    This allows each camera to be displayed separately in the grid
    with zones and detections already rendered on the backend.
    
    Args:
        cam_id: Camera ID
        
    Returns:
        Video stream with zones and detections rendered
    """
    if not session.get('logged_in'):
        return "Unauthorized", 401

    username = session['username']
    user_cameras_config = get_user_cameras(username)
    
    if cam_id not in user_cameras_config:
        return "Unauthorized", 401
    
    # Find the multi-camera manager that contains this camera
    for multi_key, manager in active_multi_cameras.items():
        if cam_id in multi_key.split('_'):
            # Return individual camera feed with zones rendered
            return Response(manager.generate_individual(cam_id),
                          mimetype='multipart/x-mixed-replace; boundary=frame')
    
    # If no active manager found, return error
    return "Camera stream not active. Please start multi-view first.", 400


@multi_stream_bp.route('/get_multi_stats/<cam_id>')
def get_multi_stats(cam_id):
    """
    Retrieves statistics for a specific camera in multi-view.
    
    Args:
        cam_id: Camera ID
    
    Returns:
        JSON with detection stats
    """
    if not session.get('logged_in'):
        return "Unauthorized", 401

    username = session['username']
    user_cameras_config = get_user_cameras(username)
    
    if cam_id not in user_cameras_config:
        return "Unauthorized", 401

    try:
        with open(f'data/stats_{cam_id}.json') as f:
            return jsonify(json.load(f))
    except FileNotFoundError:
        return jsonify({})


@multi_stream_bp.route('/save_multi_zones/<cam_id>', methods=['GET', 'POST'])
def save_multi_zones(cam_id):
    """
    Manages zone configurations for individual cameras in multi-view.
    
    Args:
        cam_id: Camera ID
    
    For POST: Saves zone data
    For GET: Returns zone data
    """
    if not session.get('logged_in'):
        return "Unauthorized", 401

    username = session['username']
    user_cameras_config = get_user_cameras(username)
    
    if cam_id not in user_cameras_config:
        return "Unauthorized", 401

    zones_path = f'data/zones_{cam_id}.json'

    if request.method == 'POST':
        zones_data = request.get_json()
        os.makedirs('data', exist_ok=True)
        with open(zones_path, 'w') as f:
            json.dump(zones_data, f, indent=4)
        return '', 200
    else:
        if os.path.exists(zones_path):
            with open(zones_path, 'r') as f:
                return jsonify(json.load(f))
        return jsonify({"zones": []})
