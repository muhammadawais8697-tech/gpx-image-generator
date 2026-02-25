from flask import Flask, render_template, request, jsonify, send_file
from flask_cors import CORS
import os
import json
import base64
import requests
from datetime import datetime
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageFilter
import textwrap

app = Flask(__name__)
CORS(app)

# Configuration
UPLOAD_FOLDER = 'static/generated'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# Brand Color Profile
BRAND_PROFILE = {
    "primary_blue": ["#0d47a1", "#1565c0", "#1a237e"],
    "safety_orange": ["#ff6f00", "#e65100", "#bf360c"],
    "clean_white": ["#ffffff", "#f5f5f5"],
    "grading": {
        "shadow_tint": "#0d47a1",
        "midtone_warmth": "#ff6f00",
        "saturation": -5
    }
}

class ImageGenerator:
    def __init__(self, api_type, api_key):
        self.api_type = api_type  # 'nanoban' or 'sdxl'
        self.api_key = api_key
    
    def generate(self, prompt, width, height, seed=None):
        """Route to appropriate API"""
        if self.api_type == 'nanoban':
            return self._generate_nanoban(prompt, width, height, seed)
        else:
            return self._generate_sdxl(prompt, width, height, seed)
    
    def _generate_nanoban(self, prompt, width, height, seed):
        # NanoBAN API endpoint (placeholder - update with actual endpoint)
        url = "https://api.nanoban.ai/v1/generate"
        payload = {
            "prompt": prompt,
            "width": width,
            "height": height,
            "seed": seed,
            "negative_prompt": "digital art, illustration, 3d render, painting, sketch, blurry, low quality, oversaturated, cartoon, anime, watermark, text, logo, signature, artificial, computer generated",
            "cfg_scale": 7.5,
            "steps": 45
        }
        headers = {"Authorization": f"Bearer {self.api_key}"}
        
        try:
            response = requests.post(url, json=payload, headers=headers, timeout=120)
            if response.status_code == 200:
                return base64.b64decode(response.json()['image'])
            else:
                return None
        except:
            return None
    
    def _generate_sdxl(self, prompt, width, height, seed):
        # Using Replicate API for SDXL Realistic Vision
        url = "https://api.replicate.com/v1/predictions"
        headers = {
            "Authorization": f"Token {self.api_key}",
            "Content-Type": "application/json"
        }
        
        payload = {
            "version": "stability-ai/stable-diffusion-xl-base-1.0",
            "input": {
                "prompt": prompt,
                "width": width,
                "height": height,
                "seed": seed,
                "negative_prompt": "digital art, illustration, 3d render, painting, sketch, blurry, low quality, oversaturated, cartoon, anime, watermark, text, logo, signature, artificial, computer generated",
                "num_inference_steps": 50,
                "guidance_scale": 7.5,
                "scheduler": "K_EULER"
            }
        }
        
        try:
            # Start prediction
            response = requests.post(url, json=payload, headers=headers)
            prediction = response.json()
            
            # Poll for result
            get_url = prediction['urls']['get']
            while True:
                result = requests.get(get_url, headers=headers).json()
                if result['status'] == 'succeeded':
                    img_url = result['output'][0]
                    return requests.get(img_url).content
                elif result['status'] == 'failed':
                    return None
                import time
                time.sleep(1)
        except:
            return None

def apply_brand_color_grading(image):
    """Apply subtle brand color grading"""
    # Convert to RGB if necessary
    if image.mode != 'RGB':
        image = image.convert('RGB')
    
    # Slight desaturation for realism
    enhancer = ImageEnhance.Color(image)
    image = enhancer.enhance(0.95)
    
    # Enhance contrast slightly
    enhancer = ImageEnhance.Contrast(image)
    image = enhancer.enhance(1.05)
    
    # Split into channels for color grading
    r, g, b = image.split()
    
    # Subtle blue in shadows via curves approximation
    # Boost blue slightly in darker areas
    b = b.point(lambda i: i * 1.02 if i < 100 else i)
    r = r.point(lambda i: i * 0.98 if i < 100 else i)
    
    # Subtle warmth in midtones
    r = r.point(lambda i: i * 1.01 if 80 < i < 180 else i)
    g = r.point(lambda i: i * 1.005 if 80 < i < 180 else i)
    
    image = Image.merge('RGB', (r, g, b))
    
    # Slight clarity/sharpen
    image = image.filter(ImageFilter.UnsharpMask(radius=2, percent=150, threshold=3))
    
    return image

def add_realistic_text(image, text_elements):
    """Add text only if specified - looks like real signage"""
    if not text_elements:
        return image
    
    draw = ImageDraw.Draw(image)
    
    try:
        font = ImageFont.truetype("assets/Helvetica-Bold.ttf", 40)
    except:
        font = ImageFont.load_default()
    
    for elem in text_elements:
        text = elem['text']
        position = elem.get('position', 'bottom-right')
        style = elem.get('style', 'sign')
        
        # Calculate text size
        bbox = draw.textbbox((0, 0), text, font=font)
        text_width = bbox[2] - bbox[0]
        text_height = bbox[3] - bbox[1]
        
        # Position logic
        w, h = image.size
        if position == 'bottom-right':
            x, y = w - text_width - 40, h - text_height - 40
        elif position == 'bottom-left':
            x, y = 40, h - text_height - 40
        elif position == 'top-right':
            x, y = w - text_width - 40, 40
        else:
            x, y = 40, 40
        
        # Draw realistic sign background
        padding = 20
        if style == 'sign':
            draw.rectangle(
                [x-padding, y-padding, x+text_width+padding, y+text_height+padding],
                fill='#f5f5f5',
                outline='#333333',
                width=3
            )
            draw.text((x, y), text, fill='#1a1a1a', font=font)
        elif style == 'stencil':
            draw.text((x, y), text, fill='#ff6f00', font=font)  # Orange stencil on crate
    
    return image

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/analyze', methods=['POST'])
def analyze_article():
    """Analyze article and generate 5 scene descriptions"""
    data = request.json
    article_text = data.get('text', '')
    
    # Simple keyword-based analysis (replace with GPT-4 API call)
    scenes = analyze_content(article_text)
    
    return jsonify({'scenes': scenes})

def analyze_content(text):
    """Extract 5 visual scenes from article"""
    text_lower = text.lower()
    
    # Keyword mapping for logistics themes
    themes = {
        'fleet': ['fleet management', 'truck', 'vehicle', 'delivery van', 'driver'],
        'gps': ['gps tracking', 'theft prevention', 'satellite', 'location', 'monitoring'],
        'warehouse': ['warehouse', 'inventory', 'storage', 'pallet', 'forklift'],
        'supply_chain': ['supply chain', 'logistics', 'distribution', 'shipping'],
        'jit': ['just-in-time', 'jit', 'lean inventory', 'on-demand delivery'],
        'otif': ['otif', 'on-time in-full', 'delivery performance'],
        'dwell_time': ['dwell time', 'yard management', 'loading dock']
    }
    
    detected_themes = []
    for theme, keywords in themes.items():
        if any(kw in text_lower for kw in keywords):
            detected_themes.append(theme)
    
    # Generate 5 diverse scenes based on detected themes
    scenes = []
    
    # Scene 1: Hero/Establishing
    scenes.append({
        'id': 1,
        'title': 'Hero Shot',
        'description': generate_scene_prompt('hero', detected_themes),
        'type': 'wide',
        'suggested_dimensions': '1920x1080'
    })
    
    # Scene 2: Technology/Detail
    scenes.append({
        'id': 2,
        'title': 'Technology Focus',
        'description': generate_scene_prompt('tech', detected_themes),
        'type': 'detail',
        'suggested_dimensions': '1200x800'
    })
    
    # Scene 3: Action/Process
    scenes.append({
        'id': 3,
        'title': 'Operations',
        'description': generate_scene_prompt('action', detected_themes),
        'type': 'medium',
        'suggested_dimensions': '1600x900'
    })
    
    # Scene 4: Data/Interface
    scenes.append({
        'id': 4,
        'title': 'Visibility Tools',
        'description': generate_scene_prompt('data', detected_themes),
        'type': 'screen',
        'suggested_dimensions': '1200x800'
    })
    
    # Scene 5: Equipment/Asset
    scenes.append({
        'id': 5,
        'title': 'Asset Detail',
        'description': generate_scene_prompt('equipment', detected_themes),
        'type': 'close',
        'suggested_dimensions': '1200x1200'
    })
    
    return scenes

def generate_scene_prompt(scene_type, themes):
    """Build realistic photography prompt"""
    
    base_negative = "digital art, illustration, 3d render, painting, sketch, blurry, low quality, oversaturated, cartoon, anime, watermark, text, logo, signature, artificial, computer generated, surreal, fantasy"
    
    base_camera = "photographed with Canon EOS R5, 24-70mm f/2.8 lens, f/8 aperture, ISO 400, sharp focus throughout, commercial logistics photography style, natural lighting"
    
    # Color guidance (subtle)
    color_guide = "color palette: deep navy blue warehouse structures, safety orange worker vests, clean white vehicles, natural realistic tones, subtle blue shadow tint"
    
    if scene_type == 'hero':
        setting = "modern distribution center exterior at dawn, blue hour lighting"
        elements = "fleet of white delivery trucks and vans at loading docks, worker in orange high-visibility vest, deep blue corrugated metal warehouse architecture"
        composition = "wide establishing shot, depth of field, professional commercial photography"
        
    elif scene_type == 'tech':
        setting = "close-up of logistics technology in use"
        elements = "handheld tablet displaying GPS map, worker hands holding device, truck dashboard visible in background, modern interface design on screen"
        composition = "shallow depth of field, macro detail, sharp screen text visible"
        
    elif scene_type == 'action':
        setting = "warehouse interior, active operations"
        elements = "forklift moving pallets, worker in orange vest operating equipment, stacked inventory on shelves, industrial concrete floor"
        composition = "dynamic angle, motion blur on background, sharp subject, documentary style"
        
    elif scene_type == 'data':
        setting = "control room or vehicle interior"
        elements = "multiple screens showing fleet tracking maps, GPS satellite view on monitor, modern logistics software interface, professional office lighting"
        composition = "over-shoulder shot, screen glow on face, realistic monitor bezels and reflections"
        
    else:  # equipment
        setting = "detailed equipment shot"
        elements = "GPS tracking device mounted on truck, security seal on shipping container, anti-theft lock mechanism, industrial detail macro"
        composition = "extreme detail, texture focus, product photography style"
    
    prompt = f"{setting}, {elements}, {color_guide}, {base_camera}, photorealistic, 8k quality, shot for commercial logistics brochure"
    
    return {
        'positive': prompt,
        'negative': base_negative,
        'raw': prompt
    }

@app.route('/api/generate', methods=['POST'])
def generate_images():
    """Generate images based on edited prompts"""
    data = request.json
    
    api_type = data.get('api_type', 'sdxl')
    api_key = data.get('api_key', '')
    scenes = data.get('scenes', [])
    include_text = data.get('include_text', False)
    text_elements = data.get('text_elements', [])
    dimensions = data.get('dimensions', {})
    
    if not api_key:
        return jsonify({'error': 'API key required'}), 400
    
    generator = ImageGenerator(api_type, api_key)
    results = []
    
    for scene in scenes:
        scene_id = scene['id']
        prompt = scene.get('edited_prompt', scene['description']['positive'])
        
        # Parse dimensions
        dim_key = f"scene_{scene_id}"
        width, height = 1024, 768  # default
        
        if dim_key in dimensions:
            w_h = dimensions[dim_key].split('x')
            width, height = int(w_h[0]), int(w_h[1])
        else:
            # Use suggested
            sug = scene.get('suggested_dimensions', '1024x768')
            w_h = sug.split('x')
            width, height = int(w_h[0]), int(w_h[1])
        
        # Generate
        seed = scene.get('seed') or int(datetime.now().timestamp()) % 1000000
        
        image_data = generator.generate(prompt, width, height, seed)
        
        if image_data:
            # Process image
            image = Image.open(BytesIO(image_data))
            
            # Apply brand color grading
            image = apply_brand_color_grading(image)
            
            # Add text if requested
            if include_text and text_elements:
                scene_text = [t for t in text_elements if t.get('scene_id') == scene_id]
                image = add_realistic_text(image, scene_text)
            
            # Save
            filename = f"gpx_scene_{scene_id}_{int(datetime.now().timestamp())}.png"
            filepath = os.path.join(UPLOAD_FOLDER, filename)
            image.save(filepath, 'PNG', quality=95)
            
            results.append({
                'scene_id': scene_id,
                'url': f'/static/generated/{filename}',
                'filename': filename,
                'prompt_used': prompt,
                'seed': seed,
                'dimensions': f"{width}x{height}"
            })
        else:
            results.append({
                'scene_id': scene_id,
                'error': 'Generation failed',
                'prompt_used': prompt
            })
    
    return jsonify({'results': results})

@app.route('/api/regenerate', methods=['POST'])
def regenerate_single():
    """Regenerate single image with optional prompt edit"""
    data = request.json
    
    api_type = data.get('api_type', 'sdxl')
    api_key = data.get('api_key', '')
    scene = data.get('scene', {})
    new_prompt = data.get('new_prompt', scene.get('edited_prompt', scene['description']['positive']))
    new_seed = data.get('seed')  # None for random
    
    width, height = 1024, 768
    if 'dimensions' in scene:
        w_h = scene['dimensions'].split('x')
        width, height = int(w_h[0]), int(w_h[1])
    
    generator = ImageGenerator(api_type, api_key)
    
    seed = new_seed or int(datetime.now().timestamp()) % 1000000
    
    image_data = generator.generate(new_prompt, width, height, seed)
    
    if image_data:
        image = Image.open(BytesIO(image_data))
        image = apply_brand_color_grading(image)
        
        filename = f"gpx_regen_{scene['id']}_{int(datetime.now().timestamp())}.png"
        filepath = os.path.join(UPLOAD_FOLDER, filename)
        image.save(filepath, 'PNG', quality=95)
        
        return jsonify({
            'url': f'/static/generated/{filename}',
            'filename': filename,
            'prompt_used': new_prompt,
            'seed': seed
        })
    
    return jsonify({'error': 'Regeneration failed'}), 500

@app.route('/api/custom', methods=['POST'])
def custom_scene():
    """Generate custom scene without article analysis"""
    data = request.json
    
    api_type = data.get('api_type', 'sdxl')
    api_key = data.get('api_key', '')
    user_description = data.get('description', '')
    width = data.get('width', 1024)
    height = data.get('height', 768)
    
    # Enhance user description with brand colors and realism
    enhanced_prompt = f"{user_description}, commercial logistics photography, natural lighting, photorealistic, Canon EOS R5, sharp focus, deep blue and orange safety color palette, no text, no watermark, 8k quality"
    
    generator = ImageGenerator(api_type, api_key)
    seed = int(datetime.now().timestamp()) % 1000000
    
    image_data = generator.generate(enhanced_prompt, width, height, seed)
    
    if image_data:
        image = Image.open(BytesIO(image_data))
        image = apply_brand_color_grading(image)
        
        filename = f"gpx_custom_{int(datetime.now().timestamp())}.png"
        filepath = os.path.join(UPLOAD_FOLDER, filename)
        image.save(filepath, 'PNG', quality=95)
        
        return jsonify({
            'url': f'/static/generated/{filename}',
            'filename': filename,
            'prompt_used': enhanced_prompt
        })
    
    return jsonify({'error': 'Generation failed'}), 500

@app.route('/download/<filename>')
def download_file(filename):
    return send_file(os.path.join(UPLOAD_FOLDER, filename), as_attachment=True)

@app.route('/download-all', methods=['POST'])
def download_all():
    """Create ZIP of selected images"""
    import zipfile
    
    data = request.json
    filenames = data.get('filenames', [])
    
    zip_path = os.path.join(UPLOAD_FOLDER, 'gpx_batch.zip')
    
    with zipfile.ZipFile(zip_path, 'w') as zipf:
        for fname in filenames:
            fpath = os.path.join(UPLOAD_FOLDER, fname)
            if os.path.exists(fpath):
                zipf.write(fpath, fname)
    
    return send_file(zip_path, as_attachment=True, download_name='gpx_images.zip')

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8080, debug=True)
