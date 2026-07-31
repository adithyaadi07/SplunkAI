"""
test_connection.py - Test Azure OpenAI connection through Bosch proxy

Run this script to verify the connection works before testing in Splunk.
"""
import json
import subprocess
import tempfile
import os

# Load config from local/chatbot_config.conf
def load_config():
    config = {}
    config_path = os.path.join(os.path.dirname(__file__), 'local', 'chatbot_config.conf')
    
    if not os.path.exists(config_path):
        print(f"ERROR: Config file not found: {config_path}")
        return None
    
    current_section = None
    with open(config_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if line.startswith('[') and line.endswith(']'):
                current_section = line[1:-1]
            elif '=' in line and current_section == 'azure_openai':
                key, _, value = line.partition('=')
                config[key.strip()] = value.strip()
    
    return config

def test_curl_connection(config):
    """Test using curl.exe with NTLM proxy auth"""
    print("=" * 60)
    print("Testing Azure OpenAI connection via curl + NTLM proxy")
    print("=" * 60)
    
    url = (
        f"{config.get('azure_endpoint', '').rstrip('/')}/openai/deployments/"
        f"{config.get('azure_deployment', '')}/chat/completions"
        f"?api-version={config.get('api_version', '2024-08-01-preview')}"
    )
    
    print(f"URL: {url}")
    print(f"Proxy: {config.get('proxy_host')}:{config.get('proxy_port')}")
    print(f"User: {config.get('proxy_user')}")
    print(f"Password: {'*' * len(config.get('proxy_password', ''))}")
    
    body = {
        'messages': [
            {'role': 'user', 'content': 'Say "Connection test successful!" in exactly those words.'}
        ],
        'max_tokens': 50,
        'temperature': 0.1,
    }
    
    # Write body to temp file
    with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False, encoding='utf-8') as f:
        json.dump(body, f)
        body_file = f.name
    
    try:
        proxy_url = f"http://{config.get('proxy_host')}:{config.get('proxy_port')}"
        proxy_auth = f"{config.get('proxy_user')}:{config.get('proxy_password')}"
        
        cmd = [
            'curl.exe',
            '-s',  # Silent
            '-k',  # Skip SSL verification
            '-X', 'POST',
            '-H', f"genaiplatform-farm-subscription-key: {config.get('api_key')}",
            '-H', 'Content-Type: application/json',
            '-d', f'@{body_file}',
            '--max-time', '60',
            '-x', proxy_url,
            '-U', proxy_auth,
            '--proxy-ntlm',
            url
        ]
        
        print("\nExecuting curl...")
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        
        if result.returncode != 0:
            print(f"CURL FAILED with code {result.returncode}")
            print(f"stderr: {result.stderr}")
            return False
        
        print("\nResponse received:")
        print("-" * 40)
        
        try:
            response = json.loads(result.stdout)
            if 'error' in response:
                print(f"API ERROR: {json.dumps(response['error'], indent=2)}")
                return False
            
            content = response['choices'][0]['message']['content']
            print(f"SUCCESS: {content}")
            return True
        except (json.JSONDecodeError, KeyError, IndexError) as e:
            print(f"Failed to parse response: {e}")
            print(f"Raw response: {result.stdout[:500]}")
            return False
    finally:
        try:
            os.unlink(body_file)
        except:
            pass

if __name__ == '__main__':
    print("Azure OpenAI Connection Test")
    print("=" * 60)
    
    config = load_config()
    if not config:
        print("Failed to load configuration")
        exit(1)
    
    print("\nConfiguration loaded:")
    print(f"  Endpoint: {config.get('azure_endpoint')}")
    print(f"  Deployment: {config.get('azure_deployment')}")
    print(f"  Proxy Host: {config.get('proxy_host')}")
    print(f"  Proxy User: {config.get('proxy_user')}")
    print()
    
    success = test_curl_connection(config)
    
    print("\n" + "=" * 60)
    if success:
        print("TEST PASSED!")
        print("\nNext steps:")
        print("1. Restart Splunk: splunk restart")
        print("2. Access the chatbot at: http://localhost:8000/en-US/app/splunk_chatbot/chatbot")
    else:
        print("TEST FAILED!")
        print("\nTroubleshooting:")
        print("1. Verify proxy credentials in local/chatbot_config.conf")
        print("2. Ensure you're connected to Bosch network")
        print("3. Check if curl.exe is available in PATH")
