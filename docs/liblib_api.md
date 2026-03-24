# Liblib AI API Documentation for AI Coding

## Table of Contents
1. [Overview](#1-overview)
2. [Authentication](#2-authentication)
3. [API Endpoints](#3-api-endpoints)
4. [Code Examples](#4-code-examples)
5. [Error Handling](#5-error-handling)
6. [Best Practices](#6-best-practices)

---

## 1. Overview

### Base URL
```
https://openapi.liblibai.cloud
```

### Available Services
| Service | Description | Use Case |
|---------|-------------|----------|
| **LiblibAI Workflow** | Community & personal workflows | Complex multi-step generation |
| **F.1 Kontext** | Text-to-image + advanced editing | High-quality realistic images |
| **Smart Algorithm IMG 1** | Style consistency | Consistent character/style generation |
| **LibDream** | Chinese prompt optimization | Chinese text, posters, designs |
| **Star-3 Alpha** | Photo-realistic with LoRA | Natural language to realistic images |
| **LiblibAI Custom Model** | Full LoRA/ControlNet support | Custom styles and precise control |
| **Kling Video** | Video generation (v2.5/v2.6) | AI video creation |
| **Seedream 4.5** | Latest image model | High-quality image generation |

### Trial Plan
- 500 trial credits upon login
- 7-day free test period
- Purchase credits at: https://www.liblib.art/apis

---

## 2. Authentication

### 2.1 API Keys
After registering and logging into Liblib, you'll receive:
- **AccessKey**: API access credential (20-30 characters)
  - Example: `KIQMFXjHaobx7wqo9XvYKA`
- **SecretKey**: API secret key for signing (30+ characters)
  - Example: `KppKsn7ezZxhi6lIDjbo7YyVYzanSu2d`

### 2.2 Required Query Parameters
Every API request must include these query parameters:

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `AccessKey` | String | Yes | Your AccessKey |
| `Signature` | String | Yes | HMAC-SHA1 signature (base64, no trailing '=') |
| `Timestamp` | String | Yes | Millisecond timestamp (valid 5 minutes) |
| `SignatureNonce` | String | Yes | Random UUID string |

### 2.3 Signature Generation Formula
```
content = URI + "&" + Timestamp + "&" + SignatureNonce
signature = base64_urlsafe(hmac_sha1(SecretKey, content)).rstrip('=')
```

### 2.4 Python Signature Implementation
```python
import hmac
import base64
import time
import uuid
from hashlib import sha1

def generate_signature(uri: str, secret_key: str) -> tuple[str, str, str]:
    """
    Generate API signature for Liblib AI
    
    Args:
        uri: API endpoint URI (e.g., "/api/generate/webui/text2img")
        secret_key: Your SecretKey
    
    Returns:
        tuple: (signature, timestamp, signature_nonce)
    """
    # Current millisecond timestamp
    timestamp = str(int(time.time() * 1000))
    
    # Random UUID (remove hyphens)
    signature_nonce = str(uuid.uuid4()).replace('-', '')
    
    # Concatenate content
    content = '&'.join((uri, timestamp, signature_nonce))
    
    # Generate HMAC-SHA1 signature
    digest = hmac.new(secret_key.encode(), content.encode(), sha1).digest()
    
    # Base64 encode and remove trailing '='
    signature = base64.urlsafe_b64encode(digest).rstrip(b'=').decode()
    
    return signature, timestamp, signature_nonce
```

### 2.5 JavaScript Signature Implementation
```javascript
const crypto = require('crypto');

function generateSignature(uri, secretKey) {
    // Current millisecond timestamp
    const timestamp = Date.now().toString();
    
    // Random UUID (remove hyphens)
    const signatureNonce = crypto.randomUUID().replace(/-/g, '');
    
    // Concatenate content
    const content = `${uri}&${timestamp}&${signatureNonce}`;
    
    // Generate HMAC-SHA1 signature
    const hmac = crypto.createHmac('sha1', secretKey);
    hmac.update(content);
    const signature = hmac.digest('base64')
        .replace(/\+/g, '-')
        .replace(/\//g, '_')
        .replace(/=+$/, '');
    
    return { signature, timestamp, signatureNonce };
}
```

---

## 3. API Endpoints

### 3.1 Text-to-Image Generation

**Endpoint:** `POST /api/generate/webui/text2img`

**Full URL:**
```
https://openapi.liblibai.cloud/api/generate/webui/text2img?AccessKey={AccessKey}&Signature={Signature}&Timestamp={Timestamp}&SignatureNonce={SignatureNonce}
```

**Request Headers:**
```
Content-Type: application/json
```

**Request Body:**
```json
{
    "templateUuid": "e10adc3949ba59abbe56e057f20f883e",
    "generateParams": {
        "checkPointId": "ba34a22f1c044472a42b6051aac2afb3",
        "prompt": "A beautiful sunset over the ocean, cinematic lighting, 4k",
        "negativePrompt": "ugly, blurry, low quality, distorted",
        "sampler": 15,
        "steps": 20,
        "cfgScale": 7,
        "width": 768,
        "height": 1024,
        "imgCount": 1,
        "randnSource": 0,
        "seed": -1,
        "restoreFaces": 0,
        "hiResFixInfo": {
            "hiresSteps": 20,
            "hiresDenoisingStrength": 0.75,
            "upscaler": 10,
            "resizedWidth": 1024,
            "resizedHeight": 1536
        }
    }
}
```

**Request Parameters:**

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `templateUuid` | String | Yes | Template UUID for generation |
| `generateParams` | Object | Yes | Generation parameters |
| `generateParams.checkPointId` | String | Yes | Model checkpoint ID |
| `generateParams.prompt` | String | Yes | Positive prompt text |
| `generateParams.negativePrompt` | String | No | Negative prompt text |
| `generateParams.sampler` | Integer | No | Sampler method (default: 15) |
| `generateParams.steps` | Integer | No | Generation steps (default: 20) |
| `generateParams.cfgScale` | Float | No | CFG scale (default: 7) |
| `generateParams.width` | Integer | No | Image width (default: 768) |
| `generateParams.height` | Integer | No | Image height (default: 1024) |
| `generateParams.imgCount` | Integer | No | Number of images (default: 1) |
| `generateParams.seed` | Integer | No | Random seed (-1 for random) |
| `generateParams.restoreFaces` | Integer | No | Face restoration (0=off, 1=on) |
| `generateParams.hiResFixInfo` | Object | No | High-resolution fix settings |

**Response:**
```json
{
    "code": 0,
    "msg": "",
    "data": {
        "generateUuid": "8dcbfa2997444899b71357ccb7db378b"
    }
}
```

---

### 3.2 Query Generation Status

**Endpoint:** `POST /api/generate/webui/status`

**Full URL:**
```
https://openapi.liblibai.cloud/api/generate/webui/status?AccessKey={AccessKey}&Signature={Signature}&Timestamp={Timestamp}&SignatureNonce={SignatureNonce}
```

**Request Headers:**
```
Content-Type: application/json
```

**Request Body:**
```json
{
    "generateUuid": "8dcbfa2997444899b71357ccb7db378b"
}
```

**Response (Success - Completed):**
```json
{
    "code": 0,
    "msg": "",
    "data": {
        "generateUuid": "8dcbfa2997444899b71357ccb7db378b",
        "generateStatus": 5,
        "images": [
            {
                "imageUrl": "https://liblibai-output.obs.cn-north-4.myhuaweicloud.com/xxx.png",
                "seed": 2228967414
            }
        ],
        "pointsCost": 10,
        "accountBalance": 490
    }
}
```

**Generate Status Codes:**

| Status | Description |
|--------|-------------|
| 1 | Pending |
| 2 | Processing |
| 3 | Failed |
| 4 | Cancelled |
| 5 | Completed |

---

### 3.3 File Upload

**Endpoint:** `POST /api/file/upload`

**Content-Type:** `multipart/form-data`

**Request:**
- Query parameters: AccessKey, Signature, Timestamp, SignatureNonce
- Body: File data

**Response:**
```json
{
    "code": 0,
    "msg": "",
    "data": {
        "fileUrl": "https://liblibai-input.obs.cn-north-4.myhuaweicloud.com/xxx.png",
        "fileId": "abc123"
    }
}
```

---

### 3.4 Workflow API

**Endpoint:** `POST /api/generate/workflow/run`

**Request Body:**
```json
{
    "workflowUuid": "your-workflow-uuid",
    "params": {
        "prompt": "your prompt here",
        "customParam1": "value1"
    }
}
```

**Status Query:** `POST /api/generate/workflow/status`

---

### 3.5 Model-Specific Endpoints

#### F.1 Kontext
```
POST /api/generate/f1/kontext
```

#### LibDream (Chinese Optimized)
```
POST /api/generate/libdream/text2img
```

#### Star-3 Alpha
```
POST /api/generate/star3/text2img
```

#### Smart Algorithm IMG 1
```
POST /api/generate/img1/text2img
```

#### Kling Video Generation
```
POST /api/generate/kling/video
POST /api/generate/kling/status
```

#### Seedream 4.5
```
POST /api/generate/seedream/text2img
```

---

### 3.6 Model List Query

**Endpoint:** `GET /api/models`

**Response:**
```json
{
    "code": 0,
    "data": {
        "models": [
            {
                "modelId": "xxx",
                "modelName": "Model Name",
                "modelType": "checkpoint/lora/controlnet",
                "previewUrl": "https://..."
            }
        ]
    }
}
```

---

## 4. Code Examples

### 4.1 Complete Python Client

```python
import requests
import json
import hmac
import base64
import time
import uuid
from hashlib import sha1
from typing import Optional, Dict, Any

class LiblibAIClient:
    """Liblib AI API Client"""
    
    BASE_URL = "https://openapi.liblibai.cloud"
    
    def __init__(self, access_key: str, secret_key: str):
        """
        Initialize the client
        
        Args:
            access_key: Your AccessKey
            secret_key: Your SecretKey
        """
        self.access_key = access_key
        self.secret_key = secret_key
    
    def _generate_signature(self, uri: str) -> tuple[str, str, str]:
        """Generate API signature"""
        timestamp = str(int(time.time() * 1000))
        signature_nonce = str(uuid.uuid4()).replace('-', '')
        content = '&'.join((uri, timestamp, signature_nonce))
        digest = hmac.new(self.secret_key.encode(), content.encode(), sha1).digest()
        signature = base64.urlsafe_b64encode(digest).rstrip(b'=').decode()
        return signature, timestamp, signature_nonce
    
    def _build_url(self, uri: str) -> str:
        """Build full URL with authentication params"""
        signature, timestamp, nonce = self._generate_signature(uri)
        params = {
            "AccessKey": self.access_key,
            "Signature": signature,
            "Timestamp": timestamp,
            "SignatureNonce": nonce
        }
        query_string = "&".join(f"{k}={v}" for k, v in params.items())
        return f"{self.BASE_URL}{uri}?{query_string}"
    
    def text_to_image(
        self,
        prompt: str,
        negative_prompt: str = "",
        width: int = 768,
        height: int = 1024,
        steps: int = 20,
        cfg_scale: float = 7.0,
        seed: int = -1,
        img_count: int = 1,
        checkpoint_id: str = None,
        template_uuid: str = "e10adc3949ba59abbe56e057f20f883e"
    ) -> Dict[str, Any]:
        """
        Generate image from text
        
        Args:
            prompt: Positive prompt
            negative_prompt: Negative prompt
            width: Image width
            height: Image height
            steps: Generation steps
            cfg_scale: CFG scale
            seed: Random seed (-1 for random)
            img_count: Number of images
            checkpoint_id: Model checkpoint ID
            template_uuid: Template UUID
        
        Returns:
            API response with generateUuid
        """
        uri = "/api/generate/webui/text2img"
        url = self._build_url(uri)
        
        payload = {
            "templateUuid": template_uuid,
            "generateParams": {
                "prompt": prompt,
                "negativePrompt": negative_prompt,
                "width": width,
                "height": height,
                "steps": steps,
                "cfgScale": cfg_scale,
                "seed": seed,
                "imgCount": img_count,
                "sampler": 15,
                "restoreFaces": 0,
                "randnSource": 0
            }
        }
        
        if checkpoint_id:
            payload["generateParams"]["checkPointId"] = checkpoint_id
        
        response = requests.post(url, headers={"Content-Type": "application/json"}, json=payload)
        return response.json()
    
    def get_status(self, generate_uuid: str) -> Dict[str, Any]:
        """
        Query generation status
        
        Args:
            generate_uuid: Task UUID from text_to_image
        
        Returns:
            Status response with images if completed
        """
        uri = "/api/generate/webui/status"
        url = self._build_url(uri)
        
        payload = {"generateUuid": generate_uuid}
        response = requests.post(url, headers={"Content-Type": "application/json"}, json=payload)
        return response.json()
    
    def wait_for_result(
        self, 
        generate_uuid: str, 
        timeout: int = 300, 
        interval: int = 5
    ) -> Optional[Dict[str, Any]]:
        """
        Wait for generation to complete
        
        Args:
            generate_uuid: Task UUID
            timeout: Maximum wait time in seconds
            interval: Polling interval in seconds
        
        Returns:
            Final result or None if timeout
        """
        start_time = time.time()
        
        while time.time() - start_time < timeout:
            result = self.get_status(generate_uuid)
            
            if result.get("code") != 0:
                raise Exception(f"API Error: {result.get('msg')}")
            
            status = result["data"]["generateStatus"]
            
            if status == 5:  # Completed
                return result
            elif status == 3:  # Failed
                raise Exception("Generation failed")
            elif status == 4:  # Cancelled
                raise Exception("Generation cancelled")
            
            time.sleep(interval)
        
        return None
    
    def generate_image(
        self,
        prompt: str,
        negative_prompt: str = "",
        **kwargs
    ) -> Optional[str]:
        """
        Generate image and return URL (convenience method)
        
        Args:
            prompt: Text prompt
            negative_prompt: Negative prompt
            **kwargs: Additional generation params
        
        Returns:
            Image URL or None
        """
        # Start generation
        result = self.text_to_image(prompt, negative_prompt, **kwargs)
        
        if result.get("code") != 0:
            raise Exception(f"Failed to start generation: {result.get('msg')}")
        
        generate_uuid = result["data"]["generateUuid"]
        
        # Wait for completion
        final_result = self.wait_for_result(generate_uuid)
        
        if final_result and final_result["data"]["images"]:
            return final_result["data"]["images"][0]["imageUrl"]
        
        return None


# Usage Example
if __name__ == "__main__":
    # Initialize client
    client = LiblibAIClient(
        access_key="YOUR_ACCESS_KEY",
        secret_key="YOUR_SECRET_KEY"
    )
    
    # Generate image
    try:
        image_url = client.generate_image(
            prompt="A beautiful sunset over the ocean, cinematic lighting, 4k, detailed",
            negative_prompt="ugly, blurry, low quality",
            width=768,
            height=1024
        )
        print(f"Generated image URL: {image_url}")
    except Exception as e:
        print(f"Error: {e}")
```

### 4.2 JavaScript/Node.js Client

```javascript
const crypto = require('crypto');
const axios = require('axios');

class LiblibAIClient {
    constructor(accessKey, secretKey) {
        this.accessKey = accessKey;
        this.secretKey = secretKey;
        this.baseUrl = 'https://openapi.liblibai.cloud';
    }

    generateSignature(uri) {
        const timestamp = Date.now().toString();
        const signatureNonce = crypto.randomUUID().replace(/-/g, '');
        const content = `${uri}&${timestamp}&${signatureNonce}`;
        
        const hmac = crypto.createHmac('sha1', this.secretKey);
        hmac.update(content);
        const signature = hmac.digest('base64')
            .replace(/\+/g, '-')
            .replace(/\//g, '_')
            .replace(/=+$/, '');
        
        return { signature, timestamp, signatureNonce };
    }

    buildUrl(uri) {
        const { signature, timestamp, signatureNonce } = this.generateSignature(uri);
        const params = new URLSearchParams({
            AccessKey: this.accessKey,
            Signature: signature,
            Timestamp: timestamp,
            SignatureNonce: signatureNonce
        });
        return `${this.baseUrl}${uri}?${params.toString()}`;
    }

    async textToImage(options) {
        const {
            prompt,
            negativePrompt = '',
            width = 768,
            height = 1024,
            steps = 20,
            cfgScale = 7.0,
            seed = -1,
            imgCount = 1,
            checkpointId = null,
            templateUuid = 'e10adc3949ba59abbe56e057f20f883e'
        } = options;

        const url = this.buildUrl('/api/generate/webui/text2img');
        
        const payload = {
            templateUuid,
            generateParams: {
                prompt,
                negativePrompt,
                width,
                height,
                steps,
                cfgScale,
                seed,
                imgCount,
                sampler: 15,
                restoreFaces: 0,
                randnSource: 0
            }
        };

        if (checkpointId) {
            payload.generateParams.checkPointId = checkpointId;
        }

        const response = await axios.post(url, payload, {
            headers: { 'Content-Type': 'application/json' }
        });
        
        return response.data;
    }

    async getStatus(generateUuid) {
        const url = this.buildUrl('/api/generate/webui/status');
        const response = await axios.post(url, 
            { generateUuid },
            { headers: { 'Content-Type': 'application/json' } }
        );
        return response.data;
    }

    async waitForResult(generateUuid, timeout = 300000, interval = 5000) {
        const startTime = Date.now();
        
        while (Date.now() - startTime < timeout) {
            const result = await this.getStatus(generateUuid);
            
            if (result.code !== 0) {
                throw new Error(`API Error: ${result.msg}`);
            }
            
            const status = result.data.generateStatus;
            
            if (status === 5) return result; // Completed
            if (status === 3) throw new Error('Generation failed');
            if (status === 4) throw new Error('Generation cancelled');
            
            await new Promise(resolve => setTimeout(resolve, interval));
        }
        
        return null;
    }

    async generateImage(prompt, negativePrompt = '', options = {}) {
        const startResult = await this.textToImage({ prompt, negativePrompt, ...options });
        
        if (startResult.code !== 0) {
            throw new Error(`Failed to start generation: ${startResult.msg}`);
        }
        
        const generateUuid = startResult.data.generateUuid;
        const finalResult = await this.waitForResult(generateUuid);
        
        if (finalResult?.data?.images?.length > 0) {
            return finalResult.data.images[0].imageUrl;
        }
        
        return null;
    }
}

// Usage Example
(async () => {
    const client = new LiblibAIClient('YOUR_ACCESS_KEY', 'YOUR_SECRET_KEY');
    
    try {
        const imageUrl = await client.generateImage(
            'A beautiful sunset over the ocean, cinematic lighting, 4k',
            'ugly, blurry, low quality'
        );
        console.log('Generated image URL:', imageUrl);
    } catch (error) {
        console.error('Error:', error.message);
    }
})();
```

---

## 5. Error Handling

### Error Response Format
```json
{
    "code": 40001,
    "msg": "Invalid signature",
    "data": null
}
```

### Common Error Codes

| Code | Description | Solution |
|------|-------------|----------|
| 40001 | Invalid signature | Check signature generation |
| 40002 | Expired timestamp | Regenerate with current timestamp |
| 40003 | Invalid AccessKey | Verify your AccessKey |
| 40004 | Insufficient balance | Purchase more credits |
| 40005 | Invalid parameters | Check request body format |
| 50001 | Server error | Retry later |
| 50002 | Generation failed | Try different parameters |

### Error Handling Example
```python
def safe_generate(client, prompt, max_retries=3):
    """Generate with error handling and retries"""
    for attempt in range(max_retries):
        try:
            result = client.text_to_image(prompt)
            
            if result["code"] == 0:
                return client.wait_for_result(result["data"]["generateUuid"])
            elif result["code"] == 40004:
                raise Exception("Insufficient balance - please purchase credits")
            elif result["code"] in [50001, 50002]:
                print(f"Server error, retrying... ({attempt + 1}/{max_retries})")
                time.sleep(2 ** attempt)  # Exponential backoff
                continue
            else:
                raise Exception(f"API Error {result['code']}: {result['msg']}")
                
        except requests.exceptions.RequestException as e:
            print(f"Network error: {e}, retrying... ({attempt + 1}/{max_retries})")
            time.sleep(2 ** attempt)
    
    raise Exception("Max retries exceeded")
```

---

## 6. Best Practices

### 6.1 Authentication
- Store keys securely (environment variables, not in code)
- Regenerate signatures for each request (timestamp changes)
- Keep SecretKey confidential

### 6.2 Rate Limiting
- Implement exponential backoff for retries
- Don't poll status endpoint more than once per 3-5 seconds
- Batch requests when possible

### 6.3 Cost Optimization
- Use appropriate image sizes (smaller = cheaper)
- Set reasonable step counts (15-25 is usually sufficient)
- Cache results for identical prompts/seeds
- Monitor `pointsCost` and `accountBalance` in responses

### 6.4 Quality Tips
- Use descriptive, detailed prompts
- Include negative prompts to avoid unwanted elements
- Experiment with different samplers
- Use consistent seeds for reproducible results
- Enable hi-res fix for detailed images

### 6.5 Async Processing
```python
import asyncio
from concurrent.futures import ThreadPoolExecutor

async def generate_multiple_images(client, prompts):
    """Generate multiple images concurrently"""
    with ThreadPoolExecutor(max_workers=5) as executor:
        loop = asyncio.get_event_loop()
        tasks = [
            loop.run_in_executor(executor, client.generate_image, prompt)
            for prompt in prompts
        ]
        return await asyncio.gather(*tasks)
```

---

## 7. Quick Reference

### Minimal Working Example
```python
import requests
import hmac
import base64
import time
import uuid
from hashlib import sha1

ACCESS_KEY = "your_access_key"
SECRET_KEY = "your_secret_key"
BASE_URL = "https://openapi.liblibai.cloud"

def generate_image(prompt):
    # 1. Generate signature
    uri = "/api/generate/webui/text2img"
    timestamp = str(int(time.time() * 1000))
    nonce = str(uuid.uuid4()).replace('-', '')
    content = f"{uri}&{timestamp}&{nonce}"
    signature = base64.urlsafe_b64encode(
        hmac.new(SECRET_KEY.encode(), content.encode(), sha1).digest()
    ).rstrip(b'=').decode()
    
    # 2. Submit generation task
    url = f"{BASE_URL}{uri}?AccessKey={ACCESS_KEY}&Signature={signature}&Timestamp={timestamp}&SignatureNonce={nonce}"
    response = requests.post(url, json={
        "templateUuid": "e10adc3949ba59abbe56e057f20f883e",
        "generateParams": {"prompt": prompt, "width": 768, "height": 1024}
    })
    task_id = response.json()["data"]["generateUuid"]
    
    # 3. Poll for result
    time.sleep(20)
    uri = "/api/generate/webui/status"
    timestamp = str(int(time.time() * 1000))
    nonce = str(uuid.uuid4()).replace('-', '')
    content = f"{uri}&{timestamp}&{nonce}"
    signature = base64.urlsafe_b64encode(
        hmac.new(SECRET_KEY.encode(), content.encode(), sha1).digest()
    ).rstrip(b'=').decode()
    
    url = f"{BASE_URL}{uri}?AccessKey={ACCESS_KEY}&Signature={signature}&Timestamp={timestamp}&SignatureNonce={nonce}"
    response = requests.post(url, json={"generateUuid": task_id})
    return response.json()["data"]["images"][0]["imageUrl"]

# Usage
print(generate_image("A beautiful sunset"))
```

---

## 8. Support

- **Official Documentation:** https://liblibai.feishu.cn/wiki/UAMVw67NcifQHukf8fpccgS5n6d
- **API Purchase:** https://www.liblib.art/apis
- **Business Contact:** 17521599324

---

*Document Version: 1.0 | Last Updated: March 2026*