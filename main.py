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
            draw.text((x, y), text, fill='#1a1a1a', font=font)
        elif style == 'stencil':
            # Orange stencil on equipment
            draw.text((x, y), text, fill='#ff6f00', font=font)
    
    return image

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/analyze', methods=['POST'])
def analyze_article():
    """Analyze article and generate 5 scene prompts"""
    data = request.json
    article_text = data.get('text', '')
    
    if not article_text or len(article_text) < 50:
        return jsonify({'error': 'Article text too short'}), 400
    
    scenes = analyze_content(article_text)
    return jsonify({'scenes': scenes})

def analyze_content(text):
    """Extract themes and generate realistic prompts"""
    text_lower = text.lower()
    
    # Detect themes
    themes = []
    theme_keywords = {
        'fleet': ['fleet', 'truck', 'vehicle', 'van', 'driver', 'transport'],
        'gps': ['gps', 'tracking', 'theft', 'satellite', 'location', 'monitor'],
        'warehouse': ['warehouse', 'inventory', 'storage', 'pallet', 'forklift', 'shelf'],
        'supply_chain': ['supply chain', 'logistics', 'distribution', 'shipping', 'cargo'],
        'jit': ['just-in-time', 'jit', 'lean', 'efficiency', 'streamline'],
        'otif': ['otif', 'on-time', 'in-full', 'delivery performance'],
        'dwell_time': ['dwell time', 'yard', 'loading dock', 'waiting time']
    }
    
    for theme, keywords in theme_keywords.items():
        if any(kw in text_lower for kw in keywords):
            themes.append(theme)
    
    # Default if no themes detected
    if not themes:
        themes = ['logistics', 'warehouse']
    
    print(f"Detected themes: {themes}")
    
    # Generate 5 diverse scenes
    scenes = [
        {
            'id': 1,
            'title': 'Hero Shot',
            'description': build_prompt('hero', themes),
            'type': 'wide',
            'suggested_dimensions': '1920x1080'
        },
        {
            'id': 2,
            'title': 'Technology Focus',
            'description': build_prompt('tech', themes),
            'type': 'detail',
            'suggested_dimensions': '1200x800'
        },
        {
            'id': 3,
            'title': 'Operations',
            'description': build_prompt('action', themes),
            'type': 'medium',
            'suggested_dimensions': '1600x900'
        },
        {
            'id': 4,
            'title': 'Visibility Tools',
            'description': build_prompt('data', themes),
            'type': 'screen',
            'suggested_dimensions': '1200x800'
        },
        {
            'id': 5,
            'title': 'Asset Detail',
            'description': build_prompt('equipment', themes),
            'type': 'close',
            'suggested_dimensions': '1200x1200'
        }
    ]
    
    return scenes

def build_prompt(scene_type, themes):
    """Build realistic photography prompt"""
    
    camera = "photographed with Canon EOS R5, 24-70mm f/2.8 lens, f/8 aperture, ISO 400, sharp focus throughout, commercial logistics photography"
    
    colors = "color palette: deep navy blue warehouse structures and sky, safety orange high-visibility vests on workers, clean white vehicles, natural realistic tones, subtle blue shadow tint"
    
    # Scene-specific content
    if scene_type == 'hero':
        content = "modern distribution center exterior at dawn, blue hour lighting, fleet of white delivery trucks and vans at loading docks, worker in orange high-visibility vest checking tablet, deep blue corrugated metal warehouse architecture, wide establishing shot"
        
    elif scene_type == 'tech':
        if 'gps' in themes:
            content = "close-up of logistics worker hands holding rugged tablet device displaying GPS fleet tracking map with satellite view, truck dashboard visible in background, shallow depth of field, sharp screen detail visible, professional technology photography"
        else:
            content = "warehouse worker scanning barcode with handheld device, close-up of hands and technology, modern logistics equipment, shallow depth of field"
            
    elif scene_type == 'action':
        if 'warehouse' in themes:
            content = "warehouse interior documentary photography, forklift operator in orange safety vest moving pallet inventory, tall industrial shelving, concrete floor, dynamic action angle with motion blur on background"
        else:
            content = "delivery driver in orange vest loading packages into white van, action shot, early morning light, professional logistics photography"
            
    elif scene_type == 'data':
        content = "logistics control room, multiple monitors displaying fleet tracking dashboard with GPS satellite maps and analytics, operator at workstation, screen glow on face, realistic monitor bezels, professional office environment"
        
    else:  # equipment
        if 'gps' in themes:
            content = "macro product photography of GPS tracking device mounted on white truck trailer, security hardware detail, anti-theft equipment, industrial texture, extreme sharp detail"
        else:
            content = "close-up of shipping container seal, logistics security equipment, industrial detail macro, sharp texture focus"
    
    # Add theme context
    theme_context = ""
    if 'fleet' in themes:
        theme_context += ", professional fleet management setting"
    if 'theft' in themes or 'gps' in themes:
        theme_context += ", security and monitoring emphasis"
    
    prompt = f"{content}{theme_context}, {colors}, {camera}, photorealistic, 8k quality, shot for commercial logistics brochure, no visible text, no watermark, no logo"
    
    return {
        'positive': prompt,
        'negative': "digital art, illustration, 3d render, painting, sketch, blurry, low quality, oversaturated, cartoon, anime, watermark, text, logo, signature, artificial, computer generated, deformed, ugly, duplicate, cropped, out of frame",
        'raw': prompt
    }

def generate_single_image(args):
    """Worker function for parallel generation"""
    scene, api_type, api_key, include_text, text_elements = args
    
    scene_id = scene['id']
    prompt = scene.get('edited_prompt', scene['description']['positive'])
    
    # Parse dimensions
    dim_str = scene.get('dimensions', scene.get('suggested_dimensions', '1024x1024'))
    try:
        width, height = map(int, dim_str.split('x'))
    except:
        width, height = 1024, 1024
    
    # NanoBAN supports up to 2048x2048 on paid tier
    width = min(width, 1920)
    height = min(height, 1080)
    
    seed = int(datetime.now().timestamp() * 1000 + scene_id) % 100000000
    
    print(f"[Scene {scene_id}] Starting {width}x{height}...")
    
    generator = ImageGenerator(api_type, api_key)
    image_data = generator.generate(prompt, width, height, seed)
    
    if image_data:
        try:
            image = Image.open(BytesIO(image_data))
            image = apply_brand_color_grading(image)
            
            if include_text:
                scene_text = [t for t in text_elements if t.get('scene_id') == scene_id]
                image = add_realistic_text(image, scene_text)
            
            filename = f"gpx_scene_{scene_id}_{int(datetime.now().timestamp())}.png"
            filepath = os.path.join(UPLOAD_FOLDER, filename)
            image.save(filepath, 'PNG', quality=95)
            
            print(f"[Scene {scene_id}] Success: {filename}")
            
            return {
                'scene_id': scene_id,
                'url': f'/static/generated/{filename}',
                'filename': filename,
                'prompt_used': prompt,
                'seed': seed,
                'dimensions': f"{width}x{height}",
                'success': True
            }
        except Exception as e:
            print(f"[Scene {scene_id}] Processing error: {str(e)}")
            return {
                'scene_id': scene_id,
                'error': f'Processing failed: {str(e)}',
                'prompt_used': prompt,
                'success': False
            }
    else:
        print(f"[Scene {scene_id}] Generation failed")
        return {
            'scene_id': scene_id,
            'error': 'Image generation failed - check API key and console',
            'prompt_used': prompt,
            'success': False
        }

@app.route('/api/generate', methods=['POST'])
def generate_images():
    """Generate all 5 images - parallel with NanoBAN"""
    data = request.json
    
    api_type = data.get('api_type', 'nanoban')
    api_key = data.get('api_key', '').strip()
    
    # Validate
    if not api_key:
        return jsonify({'error': 'API key required'}), 400
    
    if not api_key.startswith('nb_') and api_type == 'nanoban':
        print(f"Warning: NanoBAN key should start with 'nb_', got: {api_key[:10]}...")
    
    scenes = data.get('scenes', [])
    if not scenes or len(scenes) == 0:
        return jsonify({'error': 'No scenes to generate'}), 400
    
    include_text = data.get('include_text', False)
    text_elements = data.get('text_elements', [])
    
    print(f"\n{'='*50}")
    print(f"Generating {len(scenes)} images via {api_type}")
    print(f"API Key: {api_key[:15]}...")
    print(f"{'='*50}\n")
    
    # Prepare arguments for parallel execution
    args_list = [(scene, api_type, api_key, include_text, text_elements) for scene in scenes]
    
    # Use ThreadPoolExecutor for parallel generation (NanoBAN is fast!)
    results = []
    
    if api_type == 'nanoban' and len(scenes) > 1:
        # Parallel for NanoBAN paid tier
        print("Using parallel generation...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            futures = [executor.submit(generate_single_image, args) for args in args_list]
            for future in concurrent.futures.as_completed(futures):
                results.append(future.result())
    else:
        # Sequential for Replicate (free tier limits)
        print("Using sequential generation...")
        for args in args_list:
            results.append(generate_single_image(args))
            time.sleep(1)  # Small delay between
    
    # Sort by scene_id
    results.sort(key=lambda x: x['scene_id'])
    
    success_count = sum(1 for r in results if r.get('success'))
    print(f"\nComplete: {success_count}/{len(results)} succeeded")
    
    return jsonify({'results': results})

@app.route('/api/regenerate', methods=['POST'])
def regenerate_single():
    """Regenerate one image with optional prompt edit"""
    data = request.json
    
    api_type = data.get('api_type', 'nanoban')
    api_key = data.get('api_key', '').strip()
    scene = data.get('scene', {})
    new_prompt = data.get('new_prompt')
    
    if not api_key:
        return jsonify({'error': 'API key required'}), 400
    
    # Use edited prompt if provided, else original
    if new_prompt:
        scene['edited_prompt'] = new_prompt
    
    result = generate_single_image((
        scene, 
        api_type, 
        api_key, 
        False,  # No text on regenerate
        []
    ))
    
    if result.get('success'):
        return jsonify({
            'url': result['url'],
            'filename': result['filename'],
            'prompt_used': result['prompt_used'],
            'seed': result['seed']
        })
    
    return jsonify({'error': result.get('error', 'Regeneration failed')}), 500

@app.route('/api/custom', methods=['POST'])
def custom_scene():
    """Generate custom single image"""
    data = request.json
    
    api_type = data.get('api_type', 'nanoban')
    api_key = data.get('api_key', '').strip()
    description = data.get('description', '').strip()
    width = data.get('width', 1024)
    height = data.get('height', 768)
    
    if not api_key:
        return jsonify({'error': 'API key required'}), 400
    
    if not description:
        return jsonify({'error': 'Description required'}), 400
    
    # Enhance user description
    enhanced = f"{description}, commercial logistics photography, natural lighting, photorealistic, Canon EOS R5, sharp focus, deep blue and orange safety color palette, no text, no watermark, 8k quality"
    
    scene = {
        'id': 0,
        'description': {'positive': enhanced},
        'suggested_dimensions': f"{width}x{height}",
        'dimensions': f"{width}x{height}"
    }
    
    result = generate_single_image((scene, api_type, api_key, False, []))
    
    if result.get('success'):
        return jsonify({
            'url': result['url'],
            'filename': result['filename'],
            'prompt_used': enhanced
        })
    
    return jsonify({'error': result.get('error', 'Generation failed')}), 500

@app.route('/download/<filename>')
def download_file(filename):
    """Download single image"""
    filepath = os.path.join(UPLOAD_FOLDER, filename)
    if not os.path.exists(filepath):
        return jsonify({'error': 'File not found'}), 404
    return send_file(filepath, as_attachment=True)

@app.route('/download-all', methods=['POST'])
def download_all():
    """Download all as ZIP"""
    import zipfile
    
    data = request.json
    filenames = data.get('filenames', [])
    
    if not filenames:
        return jsonify({'error': 'No files selected'}), 400
    
    zip_path = os.path.join(UPLOAD_FOLDER, f'gpx_batch_{int(datetime.now().timestamp())}.zip')
    
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
        for fname in filenames:
            fpath = os.path.join(UPLOAD_FOLDER, fname)
            if os.path.exists(fpath):
                zipf.write(fpath, fname)
    
    return send_file(zip_path, as_attachment=True, download_name='gpx_images.zip')

@app.route('/api/test', methods=['GET'])
def test_api():
    """Test endpoint"""
    return jsonify({
        'status': 'ok',
        'mode': 'nanoban_paid_optimized',
        'max_workers': MAX_WORKERS,
        'features': ['parallel_generation', '1920x1080_support', 'fast_processing']
    })

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8080, debug=True)
