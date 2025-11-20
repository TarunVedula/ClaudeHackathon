"""
Process NYC CCTV cameras and generate descriptions using Anthropic Claude Vision API.
This script continuously fetches images from cameras, analyzes them with Claude,
generates text descriptions, and updates Supabase.
"""

import json
import requests
import time
import os
import base64
from typing import List, Optional
from anthropic import Anthropic
from supabase import create_client, Client
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Initialize clients
anthropic = Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

# Supabase client
# Try both with and without NEXT_PUBLIC_ prefix for compatibility
supabase_url = os.getenv("SUPABASE_URL") or os.getenv("NEXT_PUBLIC_SUPABASE_URL")
supabase_key = os.getenv("SUPABASE_KEY") or os.getenv("NEXT_PUBLIC_SUPABASE_ANON_KEY")
supabase: Client = create_client(supabase_url, supabase_key)


def load_camera_ids(json_file: str) -> List[dict]:
    """Extract camera IDs and locations from the JSON file."""
    try:
        with open(json_file, 'r') as f:
            data = json.load(f)

        # Validate and extract camera data
        if not isinstance(data, list):
            raise ValueError("JSON data must be a list of camera objects.")
        
        cameras = []
        for camera in data:
            if 'id' in camera and 'lat' in camera and 'lng' in camera:
                cameras.append({
                    'id': camera['id'],
                    'latitude': camera['lat'],
                    'longitude': camera['lng']
                })
        
        return cameras

    except (json.JSONDecodeError, FileNotFoundError, ValueError) as e:
        print(f"Error loading camera IDs: {str(e)}")
        return []


def fetch_camera_image(camera_id: str) -> Optional[bytes]:
    """Fetch the image from the given camera ID."""
    base_url = "https://webcams.nyctmc.org/api/cameras/{}/image"
    url = base_url.format(camera_id)

    try:
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            return response.content
        else:
            print(f"Failed to fetch image from camera {camera_id}: Status {response.status_code}")
            return None
    except Exception as e:
        print(f"Error fetching image from camera {camera_id}: {str(e)}")
        return None


def analyze_image_with_claude(image_bytes: bytes) -> Optional[str]:
    """Use Anthropic Claude Vision API to analyze the image and generate a description."""
    try:
        # Convert image to base64
        base64_image = base64.b64encode(image_bytes).decode('utf-8')
        
        # Determine image format (assuming JPEG for NYC cameras)
        image_media_type = "image/jpeg"
        
        # Use Claude 3 Haiku if Sonnet is not available (works with basic API access)
        message = anthropic.messages.create(
            model="claude-3-haiku-20240307",
            max_tokens=1024,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": image_media_type,
                                "data": base64_image,
                            },
                        },
                        {
                            "type": "text",
                            "text": "Describe this CCTV camera scene in detail. Focus on: visible activities, traffic conditions, weather, time of day, notable objects, people, vehicles, and overall scene characteristics. Be specific and comprehensive."
                        }
                    ]
                }
            ]
        )

        if message.content[0].type == 'text':
            description = message.content[0].text
            print(f"Claude description: {description[:200]}...")
            return description
        else:
            print("Error: Claude returned non-text response")
            return None

    except Exception as e:
        print(f"Error analyzing image with Claude: {str(e)}")
        return None


def update_supabase(camera_id: str, latitude: float, longitude: float, description: str):
    """Update Supabase with camera data and Claude-generated description."""
    try:
        from datetime import datetime
        
        # Convert location to PostGIS geography point
        location_point = f"POINT({longitude} {latitude})"
        
        data_payload = {
            "camera_id": camera_id,
            "latitude": latitude,
            "longitude": longitude,
            "location": location_point,
            "description": description,
            "last_updated": datetime.utcnow().isoformat()
        }

        # Upsert the data
        result = supabase.table("cameras").upsert(
            data_payload,
            on_conflict="camera_id"
        ).execute()

        if result.data:
            print(f"Successfully updated camera {camera_id} in Supabase")
            return True
        else:
            print(f"Failed to update camera {camera_id} in Supabase")
            return False

    except Exception as e:
        print(f"Error updating Supabase for camera {camera_id}: {str(e)}")
        return False


def process_camera(camera: dict):
    """
    Fetch the image from the given camera, analyze it with Claude,
    generate a description, and update Supabase.
    """
    camera_id = camera['id']
    print(f"Processing camera {camera_id}...")

    # Fetch the image
    image_bytes = fetch_camera_image(camera_id)
    if not image_bytes:
        print(f"Skipping camera {camera_id} - failed to fetch image")
        return

    # Analyze image with Claude
    print(f"Analyzing image with Claude for camera {camera_id}...")
    description = analyze_image_with_claude(image_bytes)
    if not description:
        print(f"Skipping camera {camera_id} - failed to get description from Claude")
        return

    # Update Supabase with description
    update_supabase(
        camera_id,
        camera['latitude'],
        camera['longitude'],
        description
    )

    print(f"Completed processing camera {camera_id}\n")


def fetch_camera_images(cameras: List[dict], interval: float = 5.0):
    """
    Fetch images from cameras in a loop, processing one camera every interval seconds.
    
    Args:
        cameras: List of camera dictionaries with id, latitude, longitude
        interval: Time in seconds to wait between processing each camera
    """
    if not cameras:
        print("No cameras available to process. Exiting.")
        return
    
    most_recent_index = 0
    camera_count = len(cameras)

    print(f"Starting camera processing loop with {camera_count} cameras...")
    print(f"Processing interval: {interval} seconds between cameras\n")

    while True:
        # Get the next camera to process
        camera = cameras[most_recent_index]
        
        # Process the camera
        process_camera(camera)

        # Update the most recent index
        most_recent_index = (most_recent_index + 1) % camera_count

        # Wait for the specified interval before processing the next camera
        print(f"Waiting {interval} seconds before processing next camera...\n")
        time.sleep(interval)


def main():
    """Main function to start processing cameras."""
    # Load camera data from JSON file
    json_file_path = os.path.join(os.path.dirname(__file__), '..', 'resources', 'cameras.json')
    
    if not os.path.exists(json_file_path):
        print(f"Error: cameras.json not found at {json_file_path}")
        print("Please ensure cameras.json is in the resources directory")
        return

    cameras = load_camera_ids(json_file_path)
    print(f"Loaded {len(cameras)} cameras from JSON file")

    if not cameras:
        print("No cameras to process. Exiting.")
        return

    # Check for required environment variables
    # Accept both SUPABASE_URL/SUPABASE_KEY and NEXT_PUBLIC_ prefixed versions
    if not os.getenv("ANTHROPIC_API_KEY"):
        print("Error: Missing required environment variable: ANTHROPIC_API_KEY")
        return
    
    if not supabase_url:
        print("Error: Missing required environment variable: SUPABASE_URL or NEXT_PUBLIC_SUPABASE_URL")
        return
    
    if not supabase_key:
        print("Error: Missing required environment variable: SUPABASE_KEY or NEXT_PUBLIC_SUPABASE_ANON_KEY")
        print("Note: For Python script, you typically need SUPABASE_KEY (service role key), not the anon key")
        return

    # Start the loop to fetch and process camera images
    # Using a longer interval (5 seconds) to avoid rate limiting
    fetch_camera_images(cameras, interval=5.0)


if __name__ == "__main__":
    main()

