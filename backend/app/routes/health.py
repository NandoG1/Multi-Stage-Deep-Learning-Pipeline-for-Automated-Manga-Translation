from flask import Blueprint, jsonify
from datetime import datetime
from zoneinfo import ZoneInfo

health_bp = Blueprint('health', __name__)

@health_bp.route('/health', methods=['GET'])
def health_check():
    wib_tz = ZoneInfo("Asia/Jakarta")
    now_wib = datetime.now(wib_tz)

    return jsonify({
        "status": "healthy",
        "timestamp": f"{now_wib.isoformat()} WIB"
    }), 200