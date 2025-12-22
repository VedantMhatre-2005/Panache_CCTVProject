from flask import Blueprint, render_template, Response, redirect, url_for, session, jsonify, request
from services.multi_detect import OptimizedMultiVideoCamera
from services.camera_state import active_multi_cameras
from utils.user_camera_utils import get_user_cameras
import json
import os

multi_stream_bp = Blueprint('multi_stream', __name__)


@multi_stream_bp.route('/multi_stream/<camera_ids>')
def multi_stream_page(camera_ids):
    """
    Renders the multi-camera stream page showing multiple cameras in a grid.

    Args:
        camera_ids: Comma-separated list of camera IDs
    """
    if not session.get('logged_in'):
        return redirect(url_for('auth.login'))

    username = session['username']
    user_cameras_config = get_user_cameras(username)

    cam_ids = camera_ids.split(',')
    num_cameras = len(cam_ids)

    # Verify all cameras are authorized for this user
    for cam_id in cam_ids:
        if cam_id not in user_cameras_config:
            return "Unauthorized", 401

    rtsp_urls = [user_cameras_config[cam_id]['rtsp_url'] for cam_id in cam_ids]

    # Create unique key for this multi camera setup
    multi_key = '_'.join(cam_ids)

    # Initialize multi camera if not already active
    if multi_key not in active_multi_cameras:
        active_multi_cameras[multi_key] = OptimizedMultiVideoCamera(
            rtsp_urls, cam_ids
        )

    return render_template('multi_stream.html', cam_ids=cam_ids, num_cameras=num_cameras)


@multi_stream_bp.route('/multi_video_feed/<camera_ids>')
def multi_video_feed(camera_ids):
    """
    Provides a real-time multi video feed showing multiple cameras in a grid.

    Args:
        camera_ids: Comma-separated list of camera IDs
    """
    if not session.get('logged_in'):
        return "Unauthorized", 401

    username = session['username']
    user_cameras_config = get_user_cameras(username)

    cam_ids = camera_ids.split(',')

    # Verify authorization
    for cam_id in cam_ids:
        if cam_id not in user_cameras_config:
            return "Unauthorized", 401

    multi_key = '_'.join(cam_ids)

    # Initialize multi camera if needed
    if multi_key not in active_multi_cameras:
        rtsp_urls = [user_cameras_config[cam_id]['rtsp_url'] for cam_id in cam_ids]
        active_multi_cameras[multi_key] = OptimizedMultiVideoCamera(
            rtsp_urls, cam_ids
        )

    return Response(active_multi_cameras[multi_key].generate(),
                    mimetype='multipart/x-mixed-replace; boundary=frame')


@multi_stream_bp.route('/get_multi_stats/<camera_ids>')
def get_multi_stats(camera_ids):
    """
    Retrieves statistical data for multiple cameras.

    Args:
        camera_ids: Comma-separated list of camera IDs

    Returns:
        JSON with detection stats for all cameras
    """
    if not session.get('logged_in'):
        return "Unauthorized", 401

    username = session['username']
    user_cameras_config = get_user_cameras(username)

    cam_ids = camera_ids.split(',')
    stats = {}

    for cam_id in cam_ids:
        if cam_id not in user_cameras_config:
            return "Unauthorized", 401

        try:
            with open(f'data/stats_{cam_id}.json') as f:
                stats[cam_id] = json.load(f)
        except FileNotFoundError:
            stats[cam_id] = {}

    return jsonify(stats)


@multi_stream_bp.route('/save_multi_zones/<cam_id>', methods=['GET', 'POST'])
def save_multi_zones(cam_id):
    """
    Manages the saving and loading of zone configurations for a specific camera in multi-stream view.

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