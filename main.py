from flask import Flask, render_template, request, jsonify, send_file
from flask_cors import CORS
import os
import json
import base64
import requests
from datetime import datetime
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageFilter
import time
import concurrent.futures

app = Flask(__name__)
CORS(app)

# Configuration
UPLOAD_FOLDER = 'static/generated'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# NanoBAN is fast - we can do parallel generation
MAX_WORKERS = 3  # Generate 3 images simultaneously

class ImageGenerator:
    def __init__(self, api_type, api_key):
        self.api_type = api_type
        self.api_key = api_key
    
    def generate(self, prompt, width, height, seed=None):
        if self.api_type == 'nanoban':
            return self._generate_nanoban(prompt, width, height, seed)
        else:
            return self._generate_sdxl(prompt, width, height, seed)
    
    def _generate_nanoban(self, prompt, width, height, seed):
        """NanoBAN paid API - fast generation"""
        url = "https://api.nanoban.ai/v1/generate"
        
        payload = {
            "prompt": prompt,
            "width": width,
            "height": height,
            "seed": seed,
            "negative_prompt": "digital art, illustration, 3d render, painting, sketch, blurry, low quality, oversaturated, cartoon, anime, watermark, text, logo, signature, artificial, computer generated, deformed, ugly, duplicate",
            "cfg_scale": 7.5,
            "steps": 40,  # Good quality for paid tier
            "sampler": "DPM++ 2M Karras"
        }
        
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        try:
            print(f"NanoBAN request: {width}x{height}, seed={seed}")
            print(f"Prompt: {prompt[:80]}...")
            
            response = requests.post(url, json=payload, headers=headers, timeout=60)
            
            print(f"NanoBAN response: {response.status_code}")
            
            if response.status_code == 200:
                result = response.json()
                if 'image' in result:
                    image_data = base64.b64decode(result['image'])
                    print(f"Success: {len(image_data)} bytes")
                    return image_data
                else:
                    print(f"No image in response: {result.keys()}")
                    return None
            else:
                print(f"Error {response.status_code}: {response.text[:200]}")
                return None
                
        except requests.exceptions.Timeout:
            print("NanoBAN timeout")
            return None
        except Exception as e:
            print(f"NanoBAN exception: {str(e)}")
            return None
    
    def _generate_sdxl(self, prompt, width, height, seed):
        """Fallback to Replicate if needed"""
        url = "https://api.replicate.com/v1/predictions"
        headers = {
            "Authorization": f"Token {self.api_key}",
            "Content-Type": "application/json"
        }
        
        payload = {
            "version": "stability-ai/stable-diffusion-xl-base-1.0",
            "input": {
                "prompt": prompt,
                "width": min(width, 1024),
                "height": min(height, 1024),
                "seed": seed,
                "negative_prompt": "digital art, illustration, 3d render, painting, sketch, blurry, low quality, oversaturated, cartoon, anime, watermark, text, logo, signature",
                "num_inference_steps": 30,
                "guidance_scale": 7.5
            }
        }
        
        try:
            response = requests.post(url, json=payload, headers=headers, timeout=30)
            
            if response.status_code != 201:
                return None
            
            prediction = response.json()
            get_url = prediction['urls']['get']
            
            for attempt in range(60):
                time.sleep(2)
                result = requests.get(get_url, headers=headers, timeout=10).json()
                status = result.get('status')
                
                if status == 'succeeded':
                    output = result.get('output')
                    if isinstance(output, list):
                        img_url = output[0]
                    else:
                        img_url = output
                    return requests.get(img_url, timeout=30).content
                elif status == 'failed':
                    return None
            
            return None
            
        except:
            return None

def apply_brand_color_grading(image):
    """Apply GPX brand colors subtly"""
    if image.mode != 'RGB':
        image = image.convert('RGB')
    
    # Slight desaturation for realism
    enhancer = ImageEnhance.Color(image)
    image = enhancer.enhance(0.92)
    
    # Enhance contrast slightly
    enhancer = ImageEnhance.Contrast(image)
    image = enhancer.enhance(1.08)
    
    # Split channels for color grading
    r, g, b = image.split()
    
    # Blue in shadows (subtle)
    b = b.point(lambda i: min(255, int(i * 1.03)) if i < 80 else i)
    r = r.point(lambda i: int(i * 0.97) if i < 80 else i)
    
    # Warmth in midtones (orange safety vests pop)
    r = r.point(lambda i: min(255, int(i * 1.02)) if 60 < i < 180 else i)
    
    image = Image.merge('RGB', (r, g, b))
    
    # Subtle sharpening
    image = image.filter(ImageFilter.UnsharpMask(radius=2, percent=120, threshold=3))
    
    return image

def add_realistic_text(image, text_elements):
    """Add text overlays if enabled"""
    if not text_elements:
        return image
    
    draw = ImageDraw.Draw(image)
    
    try:
        font = ImageFont.truetype("assets/Helvetica-Bold.ttf", 48)
    except:
        font = ImageFont.load_default()
    
    for elem in text_elements:
        text = elem.get('text', '')
        position = elem.get('position', 'bottom-right')
        style = elem.get('style', 'sign')
        
        bbox = draw.textbbox((0, 0), text, font=font)
        text_width = bbox[2] - bbox[0]
        text_height = bbox[3] - bbox[1]
        
        w, h = image.size
        
        if position == 'bottom-right':
            x, y = w - text_width - 50, h - text_height - 50
        elif position == 'bottom-left':
            x, y = 50, h - text_height - 50
        elif position == 'top-right':
            x, y = w - text_width - 50, 50
        else:
            x, y = 50, 50
        
        padding = 25
        if style == 'sign':
            # White sign with black border
            draw.rectangle(
                [x-padding, y-padding, x+text_width+padding, y+text_height+padding],
                fill='#f5f5f5',
                outline='#1a1a1a',
                width=4
            )
            draw.text((x, y), text, fill='#1a
