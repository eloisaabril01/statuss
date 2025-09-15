from flask import Flask, render_template, jsonify, send_from_directory
import requests
import threading
import time
from datetime import datetime, timedelta
import json
import os
import pytz
import urllib3

# Suppress SSL warnings for better service detection
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

app = Flask(__name__)

# Configure Indian Standard Time
IST = pytz.timezone('Asia/Kolkata')

# Store status data
status_data = {
    'services': [
        {
            'name': 'panel.tindohost.cloud',
            'url': 'https://panel.tindohost.cloud',
            'status': 'unknown',
            'uptime': 0,
            'response_time': 0,
            'last_checked': None,
            'history': []
        },
        {
            'name': 'tindohost.cloud',
            'url': 'https://tindohost.cloud',
            'status': 'unknown',
            'uptime': 0,
            'response_time': 0,
            'last_checked': None,
            'history': []
        }
    ],
    'last_updated': None,
    'all_services_online': True
}

def check_service_status(service):
    """Check the status of a single service"""
    try:
        start_time = time.time()
        # Use shorter timeout and disable SSL verification for better detection
        response = requests.get(
            service['url'],
            timeout=5,  # Reduced timeout for faster detection
            allow_redirects=True,
            verify=False,  # Allow sites with SSL issues
            headers={'User-Agent': 'TindoHost-StatusMonitor/1.0'}
        )
        response_time = round((time.time() - start_time) * 1000, 2)

        if response.status_code == 200:
            service['status'] = 'online'
            service['response_time'] = response_time
        elif 200 <= response.status_code < 400:
            service['status'] = 'online'  # Treat redirects as online
            service['response_time'] = response_time
        else:
            service['status'] = 'degraded'
            service['response_time'] = response_time

    except requests.exceptions.ConnectionError:
        service['status'] = 'offline'
        service['response_time'] = 0
        print(f"Connection error for {service['name']}: Cannot connect to server")
    except requests.exceptions.Timeout:
        service['status'] = 'offline'
        service['response_time'] = 0
        print(f"Timeout error for {service['name']}: Server took too long to respond")
    except requests.exceptions.RequestException as e:
        service['status'] = 'offline'
        service['response_time'] = 0
        print(f"Request error for {service['name']}: {str(e)}")
    except Exception as e:
        service['status'] = 'offline'
        service['response_time'] = 0
        print(f"Unexpected error for {service['name']}: {str(e)}")

    service['last_checked'] = datetime.now(IST)

    # Add to history (keep last 90 days worth of 5-minute intervals)
    service['history'].append({
        'timestamp': service['last_checked'],
        'status': service['status']
    })

    # Keep only last 25920 entries (90 days * 24 hours * 60 minutes / 5 minutes)
    if len(service['history']) > 25920:
        service['history'] = service['history'][-25920:]

def update_all_services():
    """Update status for all services"""
    print(f"Checking service status at {datetime.now(IST)}")

    for service in status_data['services']:
        check_service_status(service)

    # Calculate uptime percentages
    for service in status_data['services']:
        if service['history']:
            online_count = sum(1 for entry in service['history'] if entry['status'] == 'online')
            service['uptime'] = round((online_count / len(service['history'])) * 100, 2)

    # Check if all services are online
    status_data['all_services_online'] = all(
        service['status'] == 'online' for service in status_data['services']
    )

    status_data['last_updated'] = datetime.now(IST)

def status_checker_daemon():
    """Background daemon to check services every 10 seconds"""
    while True:
        update_all_services()
        time.sleep(10)  # 10 seconds for real-time monitoring

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/static/<filename>')
def static_files(filename):
    return send_from_directory('static', filename)

@app.route('/api/status')
def get_status():
    """API endpoint to get current status"""
    # Prepare services data with proper datetime formatting
    services_data = []
    for service in status_data['services']:
        service_copy = service.copy()
        if service_copy['last_checked']:
            service_copy['last_checked'] = service_copy['last_checked'].isoformat()
        services_data.append(service_copy)

    return jsonify({
        'services': services_data,
        'last_updated': status_data['last_updated'].isoformat() if status_data['last_updated'] else None,
        'all_services_online': status_data['all_services_online']
    })

@app.route('/api/history/<service_name>')
def get_service_history(service_name):
    """Get history for a specific service"""
    for service in status_data['services']:
        if service['name'] == service_name:
            # Return last 288 entries (24 hours worth of 5-minute intervals)
            recent_history = service['history'][-288:] if service['history'] else []
            return jsonify({
                'service': service_name,
                'history': [
                    {
                        'timestamp': entry['timestamp'].isoformat(),
                        'status': entry['status']
                    } for entry in recent_history
                ]
            })
    return jsonify({'error': 'Service not found'}), 404

if __name__ == '__main__':
    # Start the status checker daemon in a separate thread
    daemon_thread = threading.Thread(target=status_checker_daemon, daemon=True)
    daemon_thread.start()

    # Initial status check
    update_all_services()

    app.run(host='0.0.0.0', port=19127, debug=True)