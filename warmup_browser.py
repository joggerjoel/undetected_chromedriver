#!/usr/bin/env python3
"""
Browser warmup script with NetNut proxy integration.
"""

import os
import json
import time
import random
import string
import zipfile
import shutil
import argparse
import requests
import subprocess
from datetime import datetime
from typing import Optional, Dict, Any, List, Tuple

import undetected_chromedriver as uc
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# Constants
LATEST_PROXY_FILE = "latest_proxy.json"
PROXY_TEST_TIMEOUT = 10
BROWSER_TIMEOUT = 600  # 10 minutes in seconds
TRUSTED_SITES = [
    'https://iphey.com'
]

# Ensure the chrome_profiles directory exists
os.makedirs('chrome_profiles', exist_ok=True)

class NetNutProxyConfig:
    """Class to hold NetNut proxy configuration."""
    
    def __init__(self, config: Dict[str, Any]):
        """Initialize with proxy configuration."""
        self.host = config.get('host', '')
        self.port = config.get('port', '')
        self.username = config.get('username', '')
        self.password = config.get('password', '')
        self.country = config.get('country', 'us')
        self.ip_address = config.get('ip_address', '')
        self.session_id = config.get('session_id', '')
        self.proxy_url = f"http://{self.host}:{self.port}" if self.host and self.port else ""
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            'host': self.host,
            'port': self.port,
            'username': self.username,
            'password': self.password,
            'country': self.country,
            'ip_address': self.ip_address,
            'session_id': self.session_id
        }

def create_proxy_auth_extension(proxy_host: str, proxy_port: int, proxy_username: str, proxy_password: str) -> str:
    """
    Create a Chrome extension for proxy authentication.
    
    Args:
        proxy_host: Proxy hostname
        proxy_port: Proxy port
        proxy_username: Username for proxy authentication
        proxy_password: Password for proxy authentication
        
    Returns:
        Path to the generated extension zip file
        
    Raises:
        RuntimeError: If there's an error creating the extension
    """
    import tempfile
    import shutil
    import zipfile
    
    # Create a temporary directory for the extension
    temp_dir = tempfile.mkdtemp(prefix='proxy_auth_')
    ext_zip = os.path.join(os.getcwd(), 'proxy_auth_extension.zip')
    
    try:
        # Create manifest.json
        manifest = {
            'version': '1.0.0',
            'manifest_version': 2,
            'name': 'Proxy Auth',
            'description': 'Proxy authentication extension',
            'permissions': ['proxy', 'webRequest', 'webRequestBlocking', '<all_urls>'],
            'background': {
                'scripts': ['background.js'],
                'persistent': True
            }
        }
        
        # Create background.js using string formatting instead of f-strings to avoid nesting issues
        background_js = """
        const config = {
            mode: "fixed_servers",
            rules: {
                singleProxy: {
                    scheme: "http",
                    host: "%s",
                    port: %d
                },
                bypassList: ["localhost", "127.0.0.1", "::1", "<local>"]
            }
        };

        function setProxyConfig() {
            chrome.proxy.settings.set(
                {value: config, scope: 'regular'},
                () => {
                    if (chrome.runtime.lastError) {
                        console.error('Proxy error:', chrome.runtime.lastError);
                    }
                }
            );
        }

        chrome.webRequest.onAuthRequired.addListener(
            (details) => ({
                authCredentials: {
                    username: "%s",
                    password: "%s"
                }
            }),
            {urls: ["<all_urls>"]},
            ['blocking']
        );

        setProxyConfig();
        """ % (proxy_host, proxy_port, proxy_username, proxy_password)
        
        # Write files
        with open(os.path.join(temp_dir, 'manifest.json'), 'w') as f:
            json.dump(manifest, f, indent=2)
            
        with open(os.path.join(temp_dir, 'background.js'), 'w') as f:
            f.write(background_js)
        
        # Create zip file
        with zipfile.ZipFile(ext_zip, 'w', zipfile.ZIP_DEFLATED) as zf:
            for root, _, files in os.walk(temp_dir):
                for file in files:
                    file_path = os.path.join(root, file)
                    arcname = os.path.relpath(file_path, temp_dir)
                    zf.write(file_path, arcname)
        
        print(f"Created proxy auth extension at: {ext_zip}")
        return ext_zip
        
    except Exception as e:
        raise RuntimeError(f"Failed to create proxy auth extension: {str(e)}")
        
    finally:
        try:
            shutil.rmtree(temp_dir, ignore_errors=True)
        except Exception as e:
            print(f"Warning: Failed to clean up temporary directory: {str(e)}")

async def load_proxy_config(profile_dir: str) -> Optional['NetNutProxyConfig']:
    """
    Load proxy configuration from the latest proxy file.
    
    Args:
        profile_dir: Directory containing proxy configuration
        
    Returns:
        NetNutProxyConfig if config exists, else None
    """
    latest_proxy_path = os.path.join(profile_dir, LATEST_PROXY_FILE)
    if os.path.exists(latest_proxy_path):
        try:
            import aiofiles
            import aiofiles.os
            
            # Use aiofiles for async file I/O
            async with aiofiles.open(latest_proxy_path, 'r') as f:
                content = await f.read()
                config = json.loads(content)
                return NetNutProxyConfig(config)
        except Exception as e:
            print(f"⚠️  Error loading proxy config: {e}")
            import traceback
            traceback.print_exc()
    return None

async def update_proxy_ip(profile_dir: str, ip_address: str) -> bool:
    """
    Update the IP address in all proxy configuration files.
    
    Args:
        profile_dir: Directory containing the proxy configuration
        ip_address: New IP address to set
        
    Returns:
        bool: True if update was successful in all files, False otherwise
    """
    if not ip_address or len(ip_address.split('.')) != 4:
        print(f"❌ Invalid IP address: {ip_address}")
        return False
    
    try:
        import aiofiles
        import aiofiles.os
        
        # Ensure the profile directory exists
        if not await aiofiles.os.path.isdir(profile_dir):
            print(f"❌ Profile directory does not exist: {profile_dir}")
            return False
        
        # Update latest_proxy.json
        latest_proxy_path = os.path.join(profile_dir, LATEST_PROXY_FILE)
        if not await aiofiles.os.path.exists(latest_proxy_path):
            print(f"❌ Latest proxy file not found at {latest_proxy_path}")
            return False
        
        # Load the current config
        async with aiofiles.open(latest_proxy_path, 'r') as f:
            content = await f.read()
            config = json.loads(content)
        
        # Skip if IP is already up to date
        if config.get('ip_address') == ip_address:
            print(f"ℹ️  IP address is already up to date: {ip_address}")
            return True
        
        # Update the IP address and timestamp
        old_ip = config.get('ip_address', 'not set')
        config['ip_address'] = ip_address
        config['last_updated'] = datetime.utcnow().isoformat() + 'Z'
        
        # Save the updated config
        async with aiofiles.open(latest_proxy_path, 'w') as f:
            await f.write(json.dumps(config, indent=2))
        
        print(f"✅ Updated IP address from {old_ip} to {ip_address} in {latest_proxy_path}")
        
        # Find and update the most recent timestamped proxy file
        proxy_files = [
            f for f in await aiofiles.os.listdir(profile_dir)
            if f.endswith('_proxy.json') and f != LATEST_PROXY_FILE
        ]
        
        if proxy_files:
            # Get file stats for all proxy files
            file_stats = []
            for filename in proxy_files:
                file_path = os.path.join(profile_dir, filename)
                stat = await aiofiles.os.stat(file_path)
                file_stats.append((filename, stat.st_mtime))
            
            # Sort by modification time to get the most recent
            file_stats.sort(key=lambda x: x[1], reverse=True)
            
            # Update the most recent timestamped file
            latest_timestamped = file_stats[0][0]
            latest_timestamped_path = os.path.join(profile_dir, latest_timestamped)
            
            async with aiofiles.open(latest_timestamped_path, 'r') as f:
                content = await f.read()
                timestamped_config = json.loads(content)
            
            timestamped_config['ip_address'] = ip_address
            timestamped_config['last_updated'] = datetime.utcnow().isoformat() + 'Z'
            
            async with aiofiles.open(latest_timestamped_path, 'w') as f:
                await f.write(json.dumps(timestamped_config, indent=2))
            
            print(f"✅ Updated IP address in timestamped file: {latest_timestamped}")
        else:
            print("⚠️  No timestamped proxy files found to update")
        
        return True
        
    except Exception as e:
        print(f"❌ Error updating proxy IP: {e}")
        import traceback
        traceback.print_exc()
        return False

async def save_proxy_config(profile_dir: str, proxy_config: NetNutProxyConfig) -> str:
    """
    Save proxy configuration to a timestamped file and update latest_proxy.json.
    
    Args:
        profile_dir: Directory to save the configuration
        proxy_config: Proxy configuration to save
        
    Returns:
        Path to the saved proxy configuration file
    """
    try:
        import aiofiles
        import aiofiles.os
        
        # Create profile directory if it doesn't exist
        await aiofiles.os.makedirs(profile_dir, exist_ok=True)
        
        # Generate timestamp for the filename
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        
        # Create the config dictionary
        config_dict = proxy_config.to_dict()
        
        # Add/update timestamps
        if 'created_at' not in config_dict or not config_dict['created_at']:
            config_dict['created_at'] = datetime.utcnow().isoformat() + 'Z'
        config_dict['last_updated'] = datetime.utcnow().isoformat() + 'Z'
        
        # Save to timestamped file
        timestamped_filename = f"{timestamp}_proxy.json"
        timestamped_path = os.path.join(profile_dir, timestamped_filename)
        
        # Ensure the directory exists
        await aiofiles.os.makedirs(os.path.dirname(timestamped_path), exist_ok=True)
        
        # Save the timestamped config file
        async with aiofiles.open(timestamped_path, 'w') as f:
            await f.write(json.dumps(config_dict, indent=2))
        print(f"✅ Saved proxy configuration to {timestamped_path}")
        
        # Update latest_proxy.json
        latest_path = os.path.join(profile_dir, LATEST_PROXY_FILE)
        async with aiofiles.open(latest_path, 'w') as f:
            await f.write(json.dumps(config_dict, indent=2))
        print(f"✅ Updated {LATEST_PROXY_FILE} with latest proxy settings")
        
        # Verify files were created
        if not await aiofiles.os.path.exists(timestamped_path) or not await aiofiles.os.path.exists(latest_path):
            raise FileNotFoundError("Failed to create one or more proxy config files")
            
        print(f"✅ Verified proxy config files exist at:\n  {timestamped_path}\n  {latest_path}")
        
        return timestamped_path
        
    except Exception as e:
        print(f"❌ Error saving proxy configuration: {e}")
        import traceback
        traceback.print_exc()
        raise  # Re-raise the exception to be handled by the caller
        raise

def verify_proxy_connection(driver: webdriver.Chrome, expected_ip: str = None, profile_dir: str = None) -> Tuple[bool, str]:
    """
    Verify that the proxy connection is working by checking the IP address.
    
    Args:
        driver: Selenium WebDriver instance
        expected_ip: Expected IP address (optional)
        profile_dir: Directory containing the proxy configuration (optional)
        
    Returns:
        Tuple[bool, str]: (True if proxy is working as expected, current IP address)
    """
    print("\n🔍 Verifying proxy connection...")
    
    try:
        # Try multiple endpoints if the first one fails
        test_endpoints = [
            ('https://api.ipify.org?format=json', 'ip'),
            ('https://ipinfo.io/json', 'ip'),
            ('http://ip-api.com/json', 'query')
        ]
        
        current_ip = None
        response_data = None
        
        for endpoint, ip_field in test_endpoints:
            try:
                print(f"  Testing connection to {endpoint}...")
                driver.get(endpoint)
                
                # Wait for the page to load
                WebDriverWait(driver, 10).until(
                    EC.presence_of_element_located((By.TAG_NAME, 'body'))
                )
                
                # Get the page source
                page_source = driver.page_source
                
                # Try to parse as JSON first
                try:
                    # Different endpoints might have different structures
                    if '<html' in page_source.lower():
                        # If we got an HTML page, try to find JSON in pre tag
                        try:
                            pre_text = driver.find_element(By.TAG_NAME, 'pre').text
                            response_data = json.loads(pre_text)
                        except:
                            # If we can't parse as JSON, try to find IP in the page source
                            import re
                            ip_match = re.search(r'\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b', page_source)
                            if ip_match:
                                current_ip = ip_match.group(0)
                                print(f"  Found IP in page source: {current_ip}")
                                break
                            else:
                                print(f"  Could not find IP in page source")
                                print(f"  Page title: {driver.title}")
                                print(f"  Page URL: {driver.current_url}")
                                print(f"  Response (first 200 chars): {page_source[:200]}...")
                                continue
                    else:
                        # Try to parse the entire response as JSON
                        response_data = json.loads(page_source)
                    
                    # Try to get the IP from the response data
                    if response_data:
                        current_ip = response_data.get(ip_field) or response_data.get('ip') or response_data.get('query')
                        
                        if current_ip:
                            print(f"  Successfully got IP: {current_ip}")
                            # Print location info if available
                            if 'country' in response_data:
                                country = response_data.get('country', 'N/A')
                                city = response_data.get('city', 'N/A')
                                print(f"  Location: {country}, {city}")
                            if 'org' in response_data:
                                print(f"  ISP: {response_data.get('org', 'N/A')}")
                            elif 'as' in response_data:
                                print(f"  AS: {response_data.get('as', 'N/A')}")
                            break
                        
                except (json.JSONDecodeError, Exception) as e:
                    # Fallback to getting the raw text if JSON parsing fails
                    current_ip = driver.find_element(By.TAG_NAME, 'body').text.strip()
                    if current_ip and len(current_ip.split('.')) == 4:
                        print(f"  Got IP from raw response: {current_ip}")
                        break
            
            except Exception as e:
                print(f"  ❌ Error with {endpoint}: {str(e)}")
                continue
        
        if not current_ip or len(current_ip.split('.')) != 4:
            print("❌ Could not determine current IP address")
            # Debug: Print page source for the last failed attempt
            try:
                print("\n=== Debug: Page Source ===")
                print(driver.page_source[:500] + "...")
                print("==========================\n")
            except:
                print("  Could not retrieve page source for debugging")
            return False, ""
        
        # Update the proxy config file with the current IP if profile_dir is provided
        if profile_dir:
            # Load the current proxy config
            proxy_config = load_proxy_config(profile_dir)
            if proxy_config:
                # Update the IP in the config
                if proxy_config.ip_address != current_ip:
                    print(f"  Updating proxy IP from {proxy_config.ip_address} to {current_ip}")
                    proxy_config.ip_address = current_ip
                    # Save the updated config
                    save_proxy_config(profile_dir, proxy_config)
                    print(f"✅ Updated proxy config with new IP: {current_ip}")
                else:
                    print(f"  Proxy IP is up to date: {current_ip}")
            else:
                print("⚠️  Could not load proxy config to update IP")
        
        # Verify against expected IP if provided
        if expected_ip:
            print(f"  Expected IP: {expected_ip}")
            if current_ip == expected_ip:
                print("✅ Proxy IP matches expected IP")
                return True, current_ip
            else:
                print(f"❌ Proxy IP does not match expected IP")
                return False, current_ip
        
        # If no expected IP, just verify we got a valid IP
        print("✅ Proxy connection verified")
        return True, current_ip
            
    except Exception as e:
        print(f"❌ Error verifying proxy connection: {e}")
        import traceback
        traceback.print_exc()
        print(f"Page title: {driver.title}")
        print(f"Page URL: {driver.current_url}")
        print(f"Page source (first 500 chars): {driver.page_source[:500]}")
        return False, ""

def run_node_script(script_path, *args):
    """Run a Node.js script and return its output."""
    try:
        # Get the project root directory (one level up from the script directory)
        script_dir = os.path.dirname(os.path.abspath(__file__))
        project_root = os.path.dirname(script_dir)
        
        # Set up the environment with the .env file path
        env = os.environ.copy()
        env['NODE_ENV'] = 'production'  # Ensure we're in production mode
        
        # Build the command
        cmd = ['node', script_path] + list(args)
        
        # Run the command with the project root as the working directory
        result = subprocess.run(
            cmd,
            cwd=project_root,  # Run from project root to find .env file
            capture_output=True,
            text=True,
            check=True,
            env=env
        )
        
        # Parse and return the JSON output
        return json.loads(result.stdout.strip())
        
    except subprocess.CalledProcessError as e:
        print(f"Error running Node.js script: {e}")
        print(f"STDERR: {e.stderr}")
        return None
    except json.JSONDecodeError as e:
        print(f"Error parsing JSON from Node.js script: {e}")
        print(f"Script output: {result.stdout if 'result' in locals() else 'No output'}")
        return None
    except Exception as e:
        print(f"Unexpected error running Node.js script: {e}")
        return None

async def setup_proxy(profile_dir, requested_location='us'):
    """
    Set up proxy configuration for the browser using NetNut residential proxy.
    
    Args:
        profile_dir (str): Path to the Chrome profile directory (should be inside chrome_profiles/)
        requested_location (str): Desired proxy location (e.g., 'us')
        
    Returns:
        NetNutProxyConfig: Proxy configuration object or None if setup fails
    """
    print("\n=== Setting up proxy ===")
    print(f"Profile Directory: {profile_dir}")
    print(f"Requested Location: {requested_location}")
    
    # Ensure the profile directory exists
    import aiofiles.os
    await aiofiles.os.makedirs(profile_dir, exist_ok=True)
    print(f"✅ Ensured profile directory exists: {profile_dir}")
    
    # Try to load existing proxy config from latest_proxy.json
    latest_proxy_path = os.path.join(profile_dir, LATEST_PROXY_FILE)
    print(f"Looking for proxy config at: {latest_proxy_path}")
    
    if await aiofiles.os.path.exists(latest_proxy_path):
        print(f"✅ Found existing proxy configuration at {latest_proxy_path}")
        try:
            # Use the async load_proxy_config function
            proxy_config = await load_proxy_config(profile_dir)
            if proxy_config:
                print(f"✅ Successfully loaded proxy config for {proxy_config.host}:{proxy_config.port}")
                # Update the IP address in the config if it's missing
                if not proxy_config.ip_address:
                    print("ℹ️  No IP address in config, will update after verification")
                return proxy_config
            print("⚠️  Failed to load proxy config")
        except json.JSONDecodeError as e:
            print(f"❌ Error decoding JSON from {latest_proxy_path}: {e}")
            async with aiofiles.open(latest_proxy_path, 'r') as f:
                content = await f.read()
                print(f"File content: {content}")
        except Exception as e:
            print(f"❌ Unexpected error loading proxy config from {latest_proxy_path}: {e}")
            import traceback
            traceback.print_exc()
    else:
        print(f"ℹ️  No existing proxy config found at {latest_proxy_path}")
    
    # If we get here, we need to create a new proxy configuration
    print("ℹ️  No valid proxy configuration found, creating new one...")
    

async def main():
    """Main function to launch browser with proxy configuration."""
    parser = argparse.ArgumentParser(description='Browser warmup script with NetNut proxy')
    parser.add_argument('--user-data-dir', type=str, default='profile_1',
                      help='Chrome user data directory name (inside chrome_profiles/)')
    parser.add_argument('--proxy-country', type=str, default='us',
                      help='Country code for proxy (e.g., us, uk, ca)')
    parser.add_argument('--headless', action='store_true',
                      help='Run in headless mode')
    args = parser.parse_args()
    
    # Set up paths
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    profile_dir = os.path.join(base_dir, 'chrome_profiles', args.user_data_dir)
    
    print("\n=== Starting browser warmup ===")
    print(f"Profile directory: {profile_dir}")
    
    # Set up proxy
    proxy_config = await setup_proxy(profile_dir, args.proxy_country)
    
    # Print proxy details
    print("\n=== Active Proxy Details ===")
    print(f"Proxy URL: {proxy_config.proxy_url}")
    print(f"Host: {proxy_config.host}")
    print(f"Port: {proxy_config.port}")
    print(f"Country: {proxy_config.country}")
    if proxy_config.session_id:
        print(f"Session ID: {proxy_config.session_id}")
    if proxy_config.ip_address:
        print(f"IP Address: {proxy_config.ip_address}")
    
    # Set up Chrome options
    options = uc.ChromeOptions()
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-dev-shm-usage')
    options.add_argument('--disable-gpu')
    options.add_argument('--disable-blink-features=AutomationControlled')
    options.add_argument('--user-agent=Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36')
    options.add_argument(f'--user-data-dir={profile_dir}')
    
    # Check if we're using a proxy or direct connection
    if proxy_config.host and proxy_config.port:
        print("\n🚀 Launching browser with proxy...")
        
        # Ensure the proxy URL is properly formatted
        proxy_url = f"http://{proxy_config.host}:{proxy_config.port}"
        print(f"  Using proxy: {proxy_url}")
        
        # Set up proxy settings
        proxy_url = f'http://{proxy_config.host}:{proxy_config.port}'
        options.add_argument(f'--proxy-server={proxy_url}')
        
        # Additional proxy settings
        options.add_argument('--proxy-bypass-list=<-loopback>')
        
        # Set up authentication for the proxy if credentials are provided
        if hasattr(proxy_config, 'username') and hasattr(proxy_config, 'password') and proxy_config.username and proxy_config.password:
            try:
                # Create and add proxy auth extension
                proxy_auth_extension = create_proxy_auth_extension(
                    proxy_config.host,
                    int(proxy_config.port),
                    proxy_config.username,
                    proxy_config.password
                )
                options.add_extension(proxy_auth_extension)
                print(f"  ✓ Added proxy authentication extension for {proxy_config.username}@gw.netnut.net")
                print(f"  Debug - Proxy details - Host: {proxy_config.host}, Port: {proxy_config.port}, Username: {proxy_config.username}, Password: {proxy_config.password}")
                
                # Set the proxy server without credentials (auth is handled by the extension)
                options.add_argument(f'--proxy-server=http://{proxy_config.host}:{proxy_config.port}')
                
            except Exception as e:
                print(f"  ⚠️  Failed to add proxy auth extension: {str(e)}")
                raise  # Re-raise to fail fast if we can't set up authentication
    else:
        print("\n🚀 Launching browser with direct connection (no proxy)...")
      
    # Initialize the Chrome driver
    driver = None
    try:
        print("\n🕒 Starting browser...")
        
        # Add additional options to help with stability
        options.add_argument('--disable-dev-shm-usage')
        options.add_argument('--no-first-run')
        options.add_argument('--no-default-browser-check')
        options.add_argument('--disable-popup-blocking')
        
        # Set longer timeouts for better reliability with proxies
        driver = uc.Chrome(options=options)
        driver.set_page_load_timeout(60)  # 60 seconds page load timeout for proxy verification
        driver.implicitly_wait(30)  # 30 seconds implicit wait for element finding
        
        print("  ✓ Browser launched successfully")
        
        # Verify connection
        if proxy_config.host and proxy_config.port:
            print(f"\n🔍 Verifying proxy connection...")
            
            # First, check if the browser window is still open
            try:
                # This will raise an exception if the window is closed
                _ = driver.current_url
                
                if proxy_config.ip_address:
                    verify_proxy_connection(driver, proxy_config.ip_address)
                
                # Test with a simple page load first
                try:
                    test_url = 'https://api.ipify.org?format=json'
                    print(f"  Testing connection to {test_url}...")
                    
                    driver.get(test_url)
                    
                    # Wait for the page to load with a timeout
                    try:
                        WebDriverWait(driver, 15).until(
                            lambda d: d.execute_script('return document.readyState') == 'complete'
                        )
                        
                        # Get the page source for debugging
                        page_source = driver.page_source.strip()
                        print(f"  Page title: {driver.title}")
                        print(f"  Page URL: {driver.current_url}")
                        print(f"  Response (first 200 chars): {page_source[:200]}...")
                        
                        # Get the full page source for debugging
                        full_page_source = driver.page_source
                        print("\n=== Debug: Full Page Source ===")
                        print(full_page_source[:500])  # Print first 500 chars
                        print("==============================\n")
                        
                        # Check if we got an error page
                        if "This site can't be reached" in full_page_source or "ERR_PROXY" in full_page_source:
                            print("⚠️  Proxy connection error detected in page source")
                            print("  Please check your proxy credentials and network connection")
                        elif "<html" in full_page_source.lower():
                            print("⚠️  Received HTML response instead of JSON")
                            print("  The proxy may be requiring authentication or returning an error page")
                            
                            # Try to extract title and body text
                            try:
                                title = driver.title
                                body_text = driver.find_element("tag name", "body").text[:200]
                                print(f"  Page Title: {title}")
                                print(f"  Body Text: {body_text}...")
                            except:
                                pass
                        else:
                            # Try to parse as JSON
                            try:
                                ip_data = driver.execute_script('return JSON.parse(document.body.innerText)')
                                if 'ip' in ip_data:
                                    print(f"✅ Connected through proxy. Your IP: {ip_data['ip']}")
                                    return  # Success!
                                print(f"⚠️  Unexpected JSON response: {ip_data}")
                            except Exception as json_err:
                                print(f"⚠️  Could not parse JSON response: {json_err}")
                                print("  Page source may be an error page or require authentication")
                            
                    except Exception as wait_err:
                        print(f"⚠️  Page load timeout or error: {wait_err}")
                        
                except Exception as nav_err:
                    print(f"⚠️  Navigation error: {nav_err}")
                    
            except Exception as e:
                print(f"⚠️  Browser window is not available: {e}")
                print("  The browser may have closed unexpectedly.")
                return
                
            print("⚠️  Could not verify proxy connection. See above for details.")
            
        else:
            # For direct connections
            try:
                print("\n🔍 Testing direct connection...")
                driver.get('https://api.ipify.org?format=json')
                WebDriverWait(driver, 15).until(
                    lambda d: d.execute_script('return document.readyState') == 'complete'
                )
                ip_data = driver.execute_script('return JSON.parse(document.body.innerText)')
                if 'ip' in ip_data:
                    print(f"✅ Connected directly. Your IP: {ip_data['ip']}")
                else:
                    print(f"⚠️  Unexpected response format: {ip_data}")
            except Exception as e:
                print(f"⚠️  Could not verify internet connection: {e}")
        
        # Keep browser open for 10 minutes
        print("\n🕒 Browser will remain open for 10 minutes...")
        print("   Close the browser window or press Ctrl+C to exit earlier")
        
        try:
            # Wait for 10 minutes or until user interrupts
            for remaining in range(BROWSER_TIMEOUT, 0, -1):
                if remaining % 60 == 0:
                    print(f"  {remaining//60} minutes remaining...")
                time.sleep(1)
        except KeyboardInterrupt:
            print("\n👋 Received keyboard interrupt. Closing browser...")
        
    except Exception as e:
        print(f"\n❌ Error launching browser: {e}")
        print("Trying to launch without proxy...")
        
        # Remove proxy settings and try again
        options.arguments = [arg for arg in options.arguments 
                          if not arg.startswith('--proxy-server')]
        try:
            driver = uc.Chrome(options=options)
            print("  ✓ Browser launched without proxy")
            
            # Keep browser open for 5 minutes if launched without proxy
            print("\n🕒 Browser will remain open for 5 minutes...")
            time.sleep(300)
            
        except Exception as e2:
            print(f"\n❌ Failed to launch browser: {e2}")
    
    finally:
        if driver:
            try:
                driver.quit()
                print("✅ Browser closed successfully")
            except Exception as e:
                print(f"⚠️  Error closing browser: {e}")

def run_main():
    """Run the async main function."""
    import asyncio
    asyncio.run(main())

if __name__ == "__main__":
    run_main()
