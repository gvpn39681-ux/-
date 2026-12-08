# language: Python 3, file: zefoy_inspector.py, target: Cross-platform (Windows 11, Termux / Linux)
import base64
import json
import os
import re
import sys
import time
import random
from string import ascii_letters, digits
from urllib.parse import unquote, urlparse

try:
    import requests
    from colorama import Fore, init
    from prettytable import PrettyTable
except ImportError:
    print("Missing required packages. Install them with: pip install requests colorama prettytable")
    sys.exit(1)

init(autoreset=True)


class ZefoyClient:
    def __init__(self, timeout: int = 12, ocr_api_key: str | None = None):
        self.base_url = "https://zefoy.com/"
        self.timeout = timeout
        self.ocr_api_key = ocr_api_key or os.getenv("OCR_SPACE_API_KEY", "helloworld")
        self.headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
            )
        }
        self.session = requests.Session()
        self.session.headers.update(self.headers)
        self.session_file = "session.dat"
        self.captcha_field = None
        self.hidden_fields: dict[str, str] = {}
        self.services: dict[str, str] = {}
        self.service_endpoints: dict[str, str] = {}
        self.service_enabled: dict[str, bool] = {}
        self.video_key: str | None = None
        self.target_url: str = ""
        self.video_payload: list[str] = []

    def set_console_title(self, title: str) -> None:
        if os.name == "nt":
            try:
                import ctypes
                ctypes.windll.kernel32.SetConsoleTitleA(title.encode("utf-8", errors="ignore"))
            except Exception:
                pass

    def load_saved_session(self) -> bool:
        if not os.path.exists(self.session_file):
            return False
        try:
            with open(self.session_file, "r", encoding="utf-8") as fh:
                phpsessid = fh.read().strip()
            if not phpsessid:
                return False
            self.session.cookies.set("PHPSESSID", phpsessid, domain="zefoy.com")
            return True
        except OSError:
            return False

    def save_session(self) -> None:
        phpsessid = self.session.cookies.get("PHPSESSID")
        if phpsessid:
            try:
                with open(self.session_file, "w", encoding="utf-8") as fh:
                    fh.write(phpsessid)
            except OSError:
                pass

    def fetch_captcha(self) -> bool:
        self.load_saved_session()
        try:
            resp = self.session.get(self.base_url, timeout=self.timeout)
            resp.raise_for_status()
        except requests.RequestException as exc:
            print(f"{Fore.RED}[!] Network error while loading page: {exc}")
            return False

        html = resp.text
        if "Enter Video URL" in html:
            self.video_key = self._extract_video_key(html)
            self.save_session()
            return True

        self.hidden_fields = {
            name: val for name, val in re.findall(r'<input type="hidden" name="(.*?)" value="(.*?)">', html)
        }
        field_match = re.search(r'type="text" name="([^"]+)"', html)
        img_match = re.search(r'<img src="([^"]+)"', html)
        if not field_match or not img_match:
            print(f"{Fore.YELLOW}[!] Captcha form elements not found; site markup may have changed.")
            return False

        self.captcha_field = field_match.group(1)
        captcha_url = img_match.group(1).lstrip("/")
        try:
            img_resp = self.session.get(f"{self.base_url}{captcha_url}", timeout=self.timeout)
            img_resp.raise_for_status()
            with open("captcha.png", "wb") as img_file:
                img_file.write(img_resp.content)
        except requests.RequestException as exc:
            print(f"{Fore.RED}[!] Failed to download captcha image: {exc}")
            return False

        return False

    def solve_captcha_ocr(self, image_path: str = "captcha.png") -> str:
        try:
            with open(image_path, "rb") as fh:
                resp = requests.post(
                    "https://api.ocr.space/parse/image",
                    headers={"apikey": self.ocr_api_key},
                    files={"task": fh},
                    timeout=self.timeout + 8,
                )
            resp.raise_for_status()
            data = resp.json()
            results = data.get("ParsedResults") or []
            if results:
                return results[0].get("ParsedText", "").replace("\r", "").replace("\n", "").strip()
        except Exception as exc:
            print(f"{Fore.YELLOW}[!] OCR request failed: {exc}")
        return ""

    def submit_captcha(self, reset_session: bool = False) -> bool:
        if reset_session:
            self.session = requests.Session()
            self.session.headers.update(self.headers)
            if os.path.exists(self.session_file):
                try:
                    os.remove(self.session_file)
                except OSError:
                    pass

        if self.fetch_captcha():
            return True

        solved = self.solve_captcha_ocr("captcha.png")
        if not solved:
            solved = input(f"{Fore.CYAN}[?] Enter captcha text manually: ").strip()

        if not self.captcha_field or not solved:
            return False

        payload = dict(self.hidden_fields)
        payload[self.captcha_field] = solved

        try:
            resp = self.session.post(self.base_url, data=payload, timeout=self.timeout)
            resp.raise_for_status()
        except requests.RequestException as exc:
            print(f"{Fore.RED}[!] Failed to submit captcha: {exc}")
            return False

        if "Enter Video URL" in resp.text:
            self.video_key = self._extract_video_key(resp.text)
            self.save_session()
            return True

        print(f"{Fore.RED}[!] Captcha verification did not unlock session.")
        return False

    def _extract_video_key(self, html: str) -> str | None:
        match = re.search(r'name="([^"]+)"[^>]*placeholder="Enter Video URL"|placeholder="Enter Video URL"[^>]*name="([^"]+)"', html)
        if match:
            return match.group(1) or match.group(2)
        parts = html.split('" placeholder="Enter Video URL"')
        if len(parts) > 1:
            return parts[0].split('name="')[-1]
        return None

    def refresh_services(self) -> bool:
        try:
            resp = self.session.get(self.base_url, timeout=self.timeout)
            resp.raise_for_status()
        except requests.RequestException as exc:
            print(f"{Fore.RED}[!] Unable to fetch service statuses: {exc}")
            return False

        html = resp.text
        self.services.clear()
        self.service_endpoints.clear()
        self.service_enabled.clear()

        for block in re.findall(r'<h5 class="card-title">.+?</h5>\n.+?\n.+?', html):
            try:
                name = block.split('<h5 class="card-title">')[1].split("<")[0].strip()
                updated = block.split('d-sm-inline-block">')[1].split("</small>")[0].strip()
                self.services[name] = updated
            except IndexError:
                continue

        for block in re.findall(r'<h5 class="card-title mb-3">.+?</h5>\n<form action=".+?">', html):
            try:
                name = block.split('title mb-3">')[1].split("<")[0].strip()
                action = block.split('<form action="')[1].split('">')[0].strip()
                self.service_endpoints[name] = action
            except IndexError:
                continue

        for block in re.findall(r'<h5 class="card-title">.+?</h5>\n.+?<button .+?', html):
            try:
                name = block.split('<h5 class="card-title">')[1].split("<")[0].strip()
                self.service_enabled[name] = "disabled class" not in block
            except IndexError:
                continue

        return len(self.services) > 0

    def print_services_table(self) -> list[str]:
        table = PrettyTable(field_names=["#", "Service", "Updated", "State"], border=True)
        names = list(self.services.keys())
        for idx, name in enumerate(names, start=1):
            updated = self.services.get(name, "N/A")
            enabled = self.service_enabled.get(name, True)
            state = f"{Fore.GREEN}Ready" if enabled else f"{Fore.RED}Disabled"
            table.add_row([idx, name, updated, state])
        print(table)
        return names

    def decode_response(self, raw_text: str) -> str:
        reversed_text = raw_text.encode("utf-8", errors="ignore")[::-1]
        decoded = base64.b64decode(unquote(reversed_text.decode("utf-8", errors="ignore")))
        return decoded.decode("utf-8", errors="ignore")

    def resolve_target(self, service_name: str, video_url: str) -> bool:
        if not self.video_key or service_name not in self.service_endpoints:
            print(f"{Fore.RED}[!] Missing video key or service endpoint.")
            return False

        boundary = "----WebKitFormBoundary" + "".join(random.choices(ascii_letters + digits, k=16))
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{self.video_key}"\r\n\r\n'
            f"{video_url}\r\n"
            f"--{boundary}--\r\n"
        )
        headers = {
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Origin": self.base_url.rstrip("/"),
            "Referer": self.base_url,
        }

        try:
            resp = self.session.post(
                f"{self.base_url}{self.service_endpoints[service_name].lstrip('/')}",
                headers=headers,
                data=body,
                timeout=self.timeout,
            )
            resp.raise_for_status()
            decoded = self.decode_response(resp.text)
        except Exception as exc:
            print(f"{Fore.YELLOW}[!] Target lookup failed or returned non-encoded data: {exc}")
            return False

        if "Session expired. Please re-login" in decoded:
            print(f"{Fore.YELLOW}[!] Session expired; re-authenticating...")
            return self.submit_captcha(reset_session=True)

        if "service is currently not working" in decoded.lower():
            print(f"{Fore.YELLOW}[!] Selected service is currently unavailable.")
            return False

        if 'onsubmit="showHideElements' in decoded:
            try:
                field_name = decoded.split('" name="')[1].split('"')[0]
                field_val = decoded.split('value="')[1].split('"')[0]
                self.video_payload = [field_name, field_val]
                return True
            except IndexError:
                print(f"{Fore.RED}[!] Failed to parse form token from decoded payload.")
                return False

        timer_match = re.search(r"ltm=(\d*);", decoded)
        if "Checking Timer..." in decoded and timer_match:
            wait_sec = int(timer_match.group(1))
            if wait_sec >= 1000:
                print(f"{Fore.RED}[!] Rate/IP cooldown reached ({wait_sec}s).")
                return False
            for remaining in range(wait_sec, 0, -1):
                sys.stdout.write(f"\r{Fore.CYAN}[*] Cooldown: {remaining}s remaining... ")
                sys.stdout.flush()
                time.sleep(1)
            print()
            return self.resolve_target(service_name, video_url)

        print(f"{Fore.WHITE}[i] Server response: {decoded[:200]}")
        return False

    def execute_once(self, service_name: str, video_url: str) -> None:
        if not self.resolve_target(service_name, video_url) or len(self.video_payload) < 2:
            return

        boundary = "----WebKitFormBoundary" + "".join(random.choices(ascii_letters + digits, k=16))
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{self.video_payload[0]}"\r\n\r\n'
            f"{self.video_payload[1]}\r\n"
            f"--{boundary}--\r\n"
        )
        headers = {
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Origin": self.base_url.rstrip("/"),
            "Referer": self.base_url,
        }

        try:
            resp = self.session.post(
                f"{self.base_url}{self.service_endpoints[service_name].lstrip('/')}",
                headers=headers,
                data=body,
                timeout=self.timeout,
            )
            resp.raise_for_status()
            decoded = self.decode_response(resp.text)
            print(f"{Fore.GREEN}[+] Response: {decoded[:240]}")
        except Exception as exc:
            print(f"{Fore.RED}[!] Execution error: {exc}")

    def fetch_public_stats(self, video_url: str) -> dict:
        parsed = urlparse(video_url.strip())
        video_id = parsed.path.rstrip("/").split("/")[-1]
        if not video_id.isdigit():
            return {}
        try:
            resp = requests.get(
                f"https://tiktok.livecounts.io/video/stats/{video_id}",
                headers={"Origin": "https://livecounts.io"},
                timeout=self.timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}


def main() -> None:
    client = ZefoyClient(timeout=12)
    client.set_console_title("Zefoy Session & Service Inspector")

    if not client.submit_captcha():
        print(f"{Fore.RED}[!] Could not initialize session. Check network or captcha.")
        sys.exit(1)

    if not client.refresh_services():
        print(f"{Fore.RED}[!] No services returned from endpoint.")
        sys.exit(1)

    names = client.print_services_table()
    video_url = input(f"{Fore.CYAN}[?] Target video URL: ").strip()
    if not video_url:
        print(f"{Fore.RED}[!] Video URL is required.")
        sys.exit(1)

    choice = input(f"{Fore.CYAN}[?] Select service number (1-{len(names)}
