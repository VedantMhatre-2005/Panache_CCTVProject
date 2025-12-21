from flask import Blueprint, render_template, Response, redirect, url_for, session, jsonify, request
from services.dual_detect import OptimizedDualVideoCamera
from services.camera_state import active_dual_cameras
from utils.user_camera_utils import get_user_cameras
import json
import os

dual_stream_bp = Blueprint('dual_stream', __name__)


@dual_stream_bp.route('/dual_stream/<cam_id_1>/<cam_id_2>')
def dual_stream_page(cam_id_1, cam_id_2):
    """
    Renders the dual camera stream page showing two cameras side by side.
    
    Args:
        cam_id_1: ID of the left camera
        cam_id_2: ID of the right camera
    """
    if not session.get('logged_in'):
        return redirect(url_for('auth.login'))

    username = session['username']
    user_cameras_config = get_user_cameras(username)

    # Verify both cameras are authorized for this user
    if cam_id_1 not in user_cameras_config or cam_id_2 not in user_cameras_config:
        return "Unauthorized", 401

    rtsp_url_1 = user_cameras_config[cam_id_1]['rtsp_url']
    rtsp_url_2 = user_cameras_config[cam_id_2]['rtsp_url']
    
    # Create unique key for this dual camera pair
    dual_key = f"{cam_id_1}_{cam_id_2}"
    
    # Initialize dual camera if not already active
    if dual_key not in active_dual_cameras:
        active_dual_cameras[dual_key] = OptimizedDualVideoCamera(
            rtsp_url_1, rtsp_url_2, cam_id_1, cam_id_2
        )

    return render_template('dual_stream.html', cam_id_1=cam_id_1, cam_id_2=cam_id_2)


@dual_stream_bp.route('/dual_video_feed/<cam_id_1>/<cam_id_2>')
def dual_video_feed(cam_id_1, cam_id_2):
    """
    Provides a real-time dual video feed showing two cameras side by side.
    
    Args:
        cam_id_1: ID of the left camera
        cam_id_2: ID of the right camera
    """
    if not session.get('logged_in'):
        return "Unauthorized", 401

    username = session['username']
    user_cameras_config = get_user_cameras(username)
    
    # Verify authorization
    if cam_id_1 not in user_cameras_config or cam_id_2 not in user_cameras_config:
        return "Unauthorized", 401

    dual_key = f"{cam_id_1}_{cam_id_2}"
    
    # Initialize dual camera if needed
    if dual_key not in active_dual_cameras:
        rtsp_url_1 = user_cameras_config[cam_id_1]['rtsp_url']
        rtsp_url_2 = user_cameras_config[cam_id_2]['rtsp_url']
        active_dual_cameras[dual_key] = OptimizedDualVideoCamera(
            rtsp_url_1, rtsp_url_2, cam_id_1, cam_id_2
        )

    return Response(active_dual_cameras[dual_key].generate(),
                    mimetype='multipart/x-mixed-replace; boundary=frame')


@dual_stream_bp.route('/get_stats/<cam_id>')
def get_stats(cam_id):
    """
    Retrieves statistical data for a given camera ID (for dual stream view).
    
    Args:
        cam_id: Camera ID
    
    Returns:
        JSON with detection stats from data/stats_{cam_id}.json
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


@dual_stream_bp.route('/save_zones/<cam_id>', methods=['GET', 'POST'])
def save_zones(cam_id):
    """
    Manages the saving and loading of zone configurations for a specific camera (dual stream).
    
    Args:
        cam_id: Camera ID
    
    For POST: Saves zone data to data/zones_{cam_id}.json
    For GET: Returns zone data from data/zones_{cam_id}.json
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
