from flask import Flask
from routes.auth_routes import auth_bp
from routes.camera_routes import camera_bp
from routes.stream_routes import stream_bp
from routes.dual_stream_routes import dual_stream_bp
from routes.multi_stream_routes import multi_stream_bp
import os
from dotenv import load_dotenv

# Load performance configuration
config_path = os.path.join(os.path.dirname(__file__), 'performance_config.env')
if os.path.exists(config_path):
    load_dotenv(config_path)
    print("✓ Loaded performance configuration from performance_config.env")
else:
    print("⚠ Performance config file not found, using default settings")

app = Flask(__name__)
app.secret_key = 'SECRET@123'

app.register_blueprint(auth_bp)
app.register_blueprint(camera_bp)
app.register_blueprint(stream_bp)
app.register_blueprint(dual_stream_bp)
app.register_blueprint(multi_stream_bp)

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000, threaded=True)